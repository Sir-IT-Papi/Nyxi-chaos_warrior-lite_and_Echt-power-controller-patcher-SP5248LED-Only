"""Options added in 2.7.0: they build, read back and undo exactly. Needs the firmware files (see README)."""
import copy
import importlib.util
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from nyxitool import es01, features, fw, lite  # noqa: E402


def code(var):
    p = os.environ.get(var)
    if not p:
        raise unittest.SkipTest(f"needs {var}")
    raw = open(p, "rb").read()
    pkg = fw.package_from_backup(raw)[0] if len(raw) == fw.FLASH_SIZE else fw.load(p)
    return fw.code_of(pkg)


class V27(unittest.TestCase):
    def test_chaos_home(self):
        stock = code("NYXI_UPDATER")
        for on in (True, False):
            c = features.default_config()
            c.update(mode_switch=True, home_switch=on, ds4=True, profiles=True, low_battery=True, back_buttons=["a", "b", "x", "y"])
            out = features.apply(stock, copy.deepcopy(c), log=lambda *a: None)[0]
            changed = [out[a - features.BASE:a - features.BASE + 4] != bytes.fromhex(h) for a, h in
                       (features.HOME_LATCH, features.HOME_RELEASE, features.HOME_PICK)]
            self.assertEqual(changed, [on] * 3)
            self.assertEqual(features.to_stock(out), (stock, True))

    def test_longest_names_do_not_meet_added_code(self):
        c = features.default_config()
        c.update(mode_switch=True)
        c["names"].update(generic="G" * features.GENERIC_NAME_MAX)
        c["names"]["on"]["generic"] = True
        features.apply(code("NYXI_UPDATER"), c, log=lambda *a: None)

    def test_warrior_low_battery(self):
        stock = code("NYXI_WARRIOR_UPDATER")
        for ps4 in (False, True):
            out, _ = lite.apply(stock, {"low_battery": True, "ps4": ps4})
            got = lite.read_settings(out)
            self.assertTrue(got["low_battery"])
            self.assertFalse(any(got["lights"].values()))
            self.assertEqual(lite.to_stock(out), (stock, True))

    def test_es01_buttons(self):
        stock = code("NYXI_ES01")
        for back in (["zl", "none"], ["stock", "capture"]):
            c = dict(es01.default_config(), back_buttons=back, turbo_off=True)
            out, _ = es01.apply(stock, c)
            got = es01.read_settings(out)
            self.assertEqual((got["back_buttons"], got["turbo_off"]), (back, True))
            self.assertEqual(es01.to_stock(out), (stock, True))
        with self.assertRaises(fw.FirmwareError):
            es01.check(dict(es01.default_config(), back_buttons=["nonsense", "stock"]))

    def test_log_hides_most_of_the_address(self):
        spec = importlib.util.spec_from_file_location("rm", os.path.join(ROOT, "nyxitool", "helpers", "recovery_mode.py"))
        rm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rm)
        self.assertEqual(rm.hidden(bytes.fromhex("112233445566")), "xx:xx:xx:xx:55:66")

    def test_restore_notices_another_controllers_backup(self):
        import contextlib
        import io
        import tempfile
        from unittest import mock
        spec = importlib.util.spec_from_file_location("bt", os.path.join(ROOT, "nyxitool", "helpers", "bt_flash.py"))
        bt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bt)

        def flash(model, mac, at):
            f = bytearray(b"\xff" * 0x2000)
            f[0xC0:0x100] = bytes([0xC4, 0xCF, 0xD7, 0xCE]) + model + bytes(44)
            f[0xFF] = -sum(f[0xC0:0xFF]) % 256
            f[at:at + 6] = mac
            return bytes(f)
        a = flash(fw.MODEL_ES01, b"\x01" * 6, 0x143)
        b = flash(fw.MODEL_ES01, b"\x02" * 6, 0x143)
        w = flash(fw.MODEL_LITE, b"\x01" * 6, 0x143)
        self.assertIsNone(bt.other_controller(a, a))
        self.assertIsNone(bt.other_controller(b"\xff" * 0x2000, a))      # damaged: cannot tell, so allowed
        self.assertIn("same model", bt.other_controller(a, b))
        self.assertIn("model", bt.other_controller(a, w))
        self.assertIsNone(bt.other_controller(flash(fw.MODEL_CHAOS, b"\x03" * 6, 0x14F), flash(fw.MODEL_CHAOS, b"\x03" * 6, 0x14F)))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "b.bin")
            with open(path, "wb") as fh:
                fh.write(b)
            for extra, writes in ([], 0), (["--from-another-controller"], 1):
                wrote = []
                with mock.patch.multiple(bt, find=lambda: "x", connect=lambda n: (None, len(a)), check_boot_area=lambda s: None,
                                         read=lambda dev, o, n: a[o:o + n], write_sector=lambda *k: wrote.append(k) or True), \
                        mock.patch.object(sys, "argv", ["bt", "restore", path] + extra), \
                        mock.patch("builtins.input", lambda *k: "restore"), contextlib.redirect_stdout(io.StringIO()):
                    if writes:
                        bt.main()
                    else:
                        with self.assertRaises(SystemExit) as e:
                            bt.main()
                        self.assertEqual(e.exception.code, bt.OTHER_CONTROLLER)
                self.assertEqual(bool(wrote), bool(writes))

    def test_saved_builds_hold_nothing_personal(self):
        """Address, pairings and settings in a backup scrambled: the build stays the same, byte for byte."""
        import random
        from nyxitool import startup
        path = os.environ.get("NYXI_ES01")
        if not path:
            self.skipTest("needs NYXI_ES01")
        raw = open(path, "rb").read()
        _, (slot, bank, boot) = fw.check_backup(raw)
        end, at = fw._firmware(raw, bank)[0], slot + startup.layout(bytes(boot[0xC4:0xD4]))[2]
        mac, rnd = raw[at:at + 6], random.Random(3)
        other = bytearray(rnd.randbytes(len(raw)))
        for a, b in ((bank, end), (0, 0x2000)):
            other[a:b] = raw[a:b]
        other[at:at + 6] = rnd.randbytes(6)
        out = []
        for flash in (raw, bytes(other)):
            pkg, _ = fw.package_from_backup(flash)
            new, _ = es01.apply(fw.code_of(pkg), dict(es01.default_config(), turbo_off=True))
            out.append(bytes(fw.rebuild(pkg, new, pkg.model_id, 130, own_startup=True, stamp=1).data))
        self.assertEqual(out[0], out[1])
        self.assertNotIn(mac, out[0])
        self.assertNotIn(mac[::-1], out[0])

    def test_saved_exe_is_the_vendor_file_with_the_new_package(self):
        path = os.environ.get("NYXI_UPDATER")
        if not path or not path.endswith(".exe"):
            self.skipTest("needs NYXI_UPDATER (.exe)")
        src = fw.load(path)
        new = features.apply(fw.code_of(src), features.default_config(), log=lambda *a: None)[0]
        b = fw.rebuild(src, new, src.model_id, src.version + 1, own_startup=True, stamp=1)
        f, n = src.fot_offset, len(src.data)
        self.assertEqual(b.container[:f - 0x20], src.container[:f - 0x20])
        self.assertEqual(b.container[f - 0xE:f], src.container[f - 0xE:f])
        self.assertEqual(b.container[f + n:], src.container[f + n:])

    def test_saved_log_hides_the_user_name(self):
        try:
            from nyxitool.gui import App
        except ImportError:
            self.skipTest("needs tkinter")
        self.assertEqual(App.without_home("saved /home/ana/x.bin; /home/anabel/y", "/home/ana"), "saved ~/x.bin; /home/anabel/y")
        self.assertEqual(App.without_home("saved C:\\Users\\Ana\\x.bin, C:/Users/Ana/y", "C:\\Users\\Ana"), "saved ~\\x.bin, ~/y")


if __name__ == "__main__":
    unittest.main()
