"""Fault-injection tests for the USB helpers: no controller needed."""
import errno
import importlib.util
import io
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stdout
from unittest import mock

HELPERS = os.path.join(os.path.dirname(__file__), "..", "nyxitool", "helpers")


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HELPERS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(sys.platform.startswith("linux"), "helpers are Linux-only")
class RecoveryLoader(unittest.TestCase):
    """bt_flash: retries, sector rewrite, stable reads, write order, safe saves."""

    def setUp(self):
        self.BT = load("bt_flash")
        self.BT.time.sleep = lambda s: None

    def fake_dev(self, fail_plan):
        """A Dev whose _cmd works on a 64 KB fake flash; fail_plan(op, n) may raise or corrupt."""
        BT = self.BT
        flash = bytearray(b"\xff" * 0x10000)
        calls = []

        class D(BT.Dev):
            def __init__(self):
                self.node = "/dev/null"

            def _cmd(self, op, arg1, arg2, arg3, recv, send, timeout_ms):
                calls.append(op)
                hook = fail_plan(op, calls.count(op))
                if isinstance(hook, Exception):
                    raise hook
                if op == 0x03:
                    flash[arg1:arg1 + 0x1000] = b"\xff" * 0x1000
                elif op == 0x02:
                    for i, b in enumerate(send if hook != "drop" else send[:100]):
                        flash[arg1 + i] &= b
                elif op == 0x01:
                    return bytes(flash[arg1:arg1 + arg3]) if hook != "noise" else bytes(arg3)
        return D(), flash, calls

    def test_read_retried_after_usb_hiccup(self):
        BT = self.BT
        dev, flash, calls = self.fake_dev(lambda op, n: BT.Failed("timed out") if op == 1 and n == 1 else None)
        flash[0:4] = b"abcd"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(dev.cmd(0x01, arg1=0, arg3=4, recv=4), b"abcd")
        self.assertEqual(calls, [1, 1])

    def test_unplug_is_not_retried(self):
        BT = self.BT
        dev, _, calls = self.fake_dev(lambda op, n: BT.Gone("gone"))
        with self.assertRaises(BT.Gone):
            dev.cmd(0x01, arg1=0, arg3=4, recv=4)
        self.assertEqual(calls, [1])

    def test_setup_commands_not_retried(self):
        BT = self.BT
        dev, _, calls = self.fake_dev(lambda op, n: BT.Failed("x"))
        with self.assertRaises(BT.Failed):
            dev.cmd(0x58, arg1=0)
        self.assertEqual(calls, [0x58])

    def test_sector_rewritten_when_verify_fails(self):
        dev, flash, calls = self.fake_dev(lambda op, n: "drop" if op == 2 and n == 1 else None)
        data = bytes(range(256)) * 16
        with redirect_stdout(io.StringIO()):
            self.assertTrue(self.BT.write_sector(dev, 0x2000, data))
        self.assertEqual(bytes(flash[0x2000:0x3000]), data)
        self.assertEqual(calls.count(3), 2)                       # erased and written again

    def test_sector_gives_up(self):
        dev, _, _ = self.fake_dev(lambda op, n: "drop" if op == 2 else None)
        with redirect_stdout(io.StringIO()):
            self.assertFalse(self.BT.write_sector(dev, 0x2000, bytes(0x1000)))

    def test_read_stable(self):
        dev, flash, _ = self.fake_dev(lambda op, n: "noise" if op == 1 and n == 1 else None)
        flash[:0x1000] = b"\x5a" * 0x1000
        with redirect_stdout(io.StringIO()):
            self.assertEqual(self.BT.read_stable(dev, 0, 0x1000), b"\x5a" * 0x1000)
        dev, _, _ = self.fake_dev(lambda op, n: "noise" if op == 1 and n % 2 else None)
        with redirect_stdout(io.StringIO()), self.assertRaises(self.BT.Failed):
            self.BT.read_stable(dev, 0, 0x1000)

    def test_startup_slots_written_last(self):
        self.assertEqual(self.BT.write_order([0x1000, 0x80000, 0, 0x3000]), [0x3000, 0x80000, 0, 0x1000])

    def test_save_file_keeps_old_copy_on_failure(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "backup.bin")
            Path(p).write_bytes(b"old")
            with mock.patch.object(self.BT.os, "fsync", side_effect=OSError(errno.ENOSPC, "disk full")):
                with self.assertRaises(OSError):
                    self.BT.save_file(p, b"new")
            self.assertEqual(Path(p).read_bytes(), b"old")
            self.BT.save_file(p, b"new")
            self.assertEqual(Path(p).read_bytes(), b"new")
            self.assertEqual(os.listdir(d), ["backup.bin"])

    def test_crc_matches_reference(self):
        def slow(data, c=0xFFFF):
            for b in data:
                c ^= b << 8
                for _ in range(8):
                    c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
            return c
        data = os.urandom(3000)
        self.assertEqual(self.BT.crc16(data), slow(data))
        self.assertEqual(self.BT.crc16(data, 7), slow(data, 7))


@unittest.skipUnless(sys.platform.startswith("linux"), "helpers are Linux-only")
class Updater(unittest.TestCase):
    """gamepad_updater: a cut-off at the very end is the normal restart; earlier it is a clean stop."""

    def setUp(self):
        self.GU = load("gamepad_updater")
        self.pkg = self.GU.Package(bytes(0x200 * 5), b"", 100, "test")

    def dev(self, fail_at):
        GU = self.GU

        class D:
            n = 0

            def write_block(self, blk):
                D.n += 1
                if D.n == fail_at:
                    raise GU.ScsiError("ioctl failed: No such device or address")

            def status(self):
                return bytes(20)

            def close(self):
                pass
        return D()

    def run_flash(self, fail_at):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(self.GU.os.path, "exists", return_value=True):
            self.GU.flash(self.dev(fail_at), "/dev/sdz", self.pkg, True)
        return out.getvalue()

    def test_last_block_cut_off_is_normal(self):
        self.assertIn("restarted to apply the update", self.run_flash(5))

    def test_middle_block_failure_stops(self):
        with self.assertRaises(SystemExit):
            self.run_flash(3)

    def test_busy_drive_is_freed(self):
        GU = self.GU
        tries = []

        def opener(node, exclusive=False):
            tries.append(exclusive)
            if len(tries) < 2:
                raise OSError(errno.EBUSY, "busy")
            return "dev"
        with mock.patch.object(GU, "Device", side_effect=opener), mock.patch.object(GU, "unmount") as um, \
                mock.patch.object(GU.time, "sleep"), redirect_stdout(io.StringIO()):
            self.assertEqual(GU.open_exclusive("/dev/sdz"), "dev")
        self.assertEqual(tries, [True, True])
        um.assert_called_once_with("/dev/sdz")


class Runner(unittest.TestCase):
    def test_private_helper_folder(self):
        from nyxitool import runner
        d = runner.helper_dir()
        try:
            self.assertEqual(stat.S_IMODE(os.stat(d).st_mode), 0o700)
            self.assertEqual(sorted(os.listdir(d)), sorted(list(runner.HELPERS.values()) + ["winstor.py"]))
        finally:
            import shutil
            shutil.rmtree(d)
        self.assertNotEqual(runner.helper_dir.__doc__, None)


if __name__ == "__main__":
    unittest.main()


FAKE_WINSTOR = '''
"""Test double for winstor.py: one fake controller, either in update mode or in the recovery loader."""
import struct
STATE = {"mode": "update", "flash": bytearray(b"\\xff" * 0x10000), "blocks": [], "gone_after": None,
         "usb": set()}

class ScsiFailed(OSError):
    def __init__(self, msg, gone=False):
        super().__init__(msg)
        self.gone = gone

def is_admin():
    return True

def find(vendor, product, revision=None):
    want = {"update": ("Gamepad", "Updater"), "recovery": ("Generic", "Bootloader")}.get(STATE["mode"])
    return [r"\\\\.\\PhysicalDrive3"] if want and (vendor, product) == want else []

def exists(path):
    return STATE["mode"] is not None

def usb_devices():
    return set(STATE["usb"])

class Disk:
    def __init__(self, path):
        if STATE["mode"] is None:
            raise ScsiFailed("gone", gone=True)
        self.path = path
    def close(self):
        pass
    def scsi(self, cdb, direction, length, data=None, timeout_ms=5000):
        if STATE["mode"] is None:
            raise ScsiFailed("gone", gone=True)
        f = STATE["flash"]
        if STATE["mode"] == "update":
            assert len(cdb) == 10
            if cdb[0] == 0xF1:
                return bytes(range(16)) + struct.pack("<H", 105) + b"\\0\\0"
            if cdb[0] == 0xF2:
                return bytes(20)
            if cdb[0] == 0xF0:
                assert direction == "out" and len(data) == 512
                STATE["blocks"].append(bytes(data))
                if STATE["gone_after"] == len(STATE["blocks"]):
                    STATE["mode"] = None
                return None
        op = cdb[1]
        a1, a2, a3 = struct.unpack(">IBH", bytes(cdb[2:9]))
        if op == 0x01:
            return bytes(f[a1:a1 + a3])
        if op == 0x02:
            f[a1:a1 + len(data)] = data
            return None
        if op == 0x03:
            f[a1:a1 + 0x1000] = b"\\xff" * 0x1000
            return None
        raise AssertionError(hex(op))
'''


class WindowsHelpers(unittest.TestCase):
    """The helpers' Windows code paths, against a fake winstor (no Windows or controller needed)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for f in ("gamepad_updater.py", "bt_flash.py", "recovery_mode.py"):
            Path(self.dir, f).write_text(Path(HELPERS, f).read_text())
        Path(self.dir, "winstor.py").write_text(FAKE_WINSTOR)

    def load(self, name):
        with mock.patch.object(sys, "platform", "win32"):
            spec = importlib.util.spec_from_file_location(name, os.path.join(self.dir, name + ".py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        mod.time.sleep = lambda s: None
        return mod

    def test_updater_info_and_blocks(self):
        GU = self.load("gamepad_updater")
        self.assertTrue(GU.WIN)
        st = GU.winstor.STATE
        self.assertEqual(GU.find_devices(), [(r"\\.\PhysicalDrive3", r"\\.\PhysicalDrive3")])
        self.assertFalse(GU.rom_loader_present())
        with redirect_stdout(io.StringIO()):
            dev, model, ver = GU.read_device(r"\\.\PhysicalDrive3", exclusive=True)
        self.assertEqual((model, ver), (bytes(range(16)), 105))
        dev.write_block(b"\x11" * 512)
        self.assertEqual(st["blocks"], [b"\x11" * 512])
        st["mode"] = None                                    # unplugged
        with self.assertRaises(GU.ScsiError):
            dev.write_block(b"\x22" * 512)
        self.assertFalse(GU.node_exists(r"\\.\PhysicalDrive3"))

    def test_updater_sees_reboot_and_recovery_loader(self):
        GU = self.load("gamepad_updater")
        st = GU.winstor.STATE
        st["mode"], st["usb"] = "recovery", {("USB\\VID_045E&PID_028E\\1", "045e", "028e", "")}
        self.assertTrue(GU.rom_loader_present())
        self.assertEqual(GU.usb_devices(), st["usb"])

    def test_recovery_loader_read_write(self):
        BT = self.load("bt_flash")
        st = BT.winstor.STATE
        st["mode"] = "recovery"
        self.assertEqual(BT.find(), r"\\.\PhysicalDrive3")
        dev = BT.Dev(BT.find())
        data = bytes(range(256)) * 16
        with redirect_stdout(io.StringIO()):
            self.assertTrue(BT.write_sector(dev, 0x2000, data))
            self.assertEqual(BT.read_stable(dev, 0x2000, 0x1000), data)
        st["mode"] = None
        with self.assertRaises(BT.Gone):
            dev.cmd(0x01, arg1=0, arg3=16, recv=16)

    def test_recovery_mode_loads_with_windows_helpers(self):
        RM = self.load("recovery_mode")
        RM.GU.winstor.STATE["mode"] = "recovery"
        self.assertEqual(RM.mode_now(), "recovery")

    def test_winstor_structures(self):
        """The real winstor.py: SCSI_PASS_THROUGH_DIRECT has the Windows layout (64-bit: 56 bytes)."""
        import ctypes
        fake = mock.MagicMock()
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(ctypes, "WinDLL", fake, create=True):
            spec = importlib.util.spec_from_file_location("winstor_real", os.path.join(HELPERS, "winstor.py"))
            ws = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ws)
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            self.assertEqual(ctypes.sizeof(ws.SPTD), 56)
            self.assertEqual(ws.SPTD.DataBuffer.offset, 24)
            self.assertEqual(ws.SPTD.Cdb.offset, 36)
            self.assertEqual(ws.SPTDSense.sense.offset, 60)
        else:
            self.assertEqual(ctypes.sizeof(ws.SPTD), 44)


class InProcessRunner(unittest.TestCase):
    """runner._run_here (how Windows runs the helpers): output lines, input, exit codes."""

    def test_lines_input_and_exit(self):
        from nyxitool import runner
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "helpers"))
        Path(d, "helpers", "fake.py").write_text(
            "import sys, os\nprint('one')\nprint('\\r  50%', end='', flush=True)\nprint('\\r 100%')\n"
            "a = input('Type yes: ')\nprint('got', a, sys.argv[1:], bool(os.environ.get('NYXI_LOG_DIR')))\n"
            "sys.exit('stopped here')\n")
        lines = []
        with mock.patch.object(runner, "HERE", d), mock.patch.dict(runner.HELPERS, {"fake": "fake.py"}):
            code = runner._run_here("fake", ["x", "y"], lines.append, "yes\n")
        self.assertEqual(code, 1)
        self.assertEqual(lines[:3], ["one", "  50%", " 100%"])
        self.assertIn("got yes ['x', 'y'] True", "".join(lines))
        self.assertEqual(lines[-1], "stopped here")
        self.assertIsNot(sys.stdout, None)


class SelfRun(unittest.TestCase):
    """The portable program runs the helpers itself (pkexec PROGRAM --run-helper ...)."""

    def test_frozen_command_uses_the_program(self):
        from nyxitool import runner
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("APPIMAGE", None)
            with mock.patch.object(os, "geteuid", lambda: 0):
                cmd = runner.linux_command("recmode", ["status"], "/nonexistent")
        self.assertEqual(cmd, [sys.executable, "--run-helper", "recmode", "status"])

    def test_run_helper_entry(self):
        import subprocess
        r = subprocess.run([sys.executable, "-m", "nyxitool", "--run-helper", "recmode", "selftest"],
                           cwd=os.path.join(HELPERS, "..", ".."), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("matches tested package: True", r.stdout)
