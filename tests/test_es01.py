"""ECHTPower ES01. Tests that need firmware run when NYXI_ES01 names a full 1.17 backup (1 MB)."""
import contextlib
import copy
import importlib.util
import io
import os
import random
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from nyxitool import es01, es01fx, features as F, fw, startup                       # noqa: E402

try:
    from nyxitool import theme
except ImportError:             # Python without Tk
    theme = None

BACKUP = os.environ.get("NYXI_ES01")


def helper(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "nyxitool", "helpers", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class NoFirmware(unittest.TestCase):
    def test_wrong_settings_are_refused(self):
        for k, v in (("stick_shape", "gate"), ("dead_zone", "7"), ("idle_minutes", 7), ("version", "abc")):
            with self.assertRaises(fw.FirmwareError, msg=k):
                es01.check(dict(es01.default_config(), **{k: v}))

    def test_a_mode_has_one_button(self):
        with self.assertRaises(fw.FirmwareError):
            es01.check(dict(es01.default_config(), mode_buttons={"x": "xbox", "y": "xbox", "alone": "switch"}))
        with self.assertRaises(fw.FirmwareError):
            es01.check(dict(es01.default_config(), ps4=True))               # no button for it
        old = es01.normalize({"mode_buttons": {"x": "switch", "y": "xbox", "alone": "generic"}})       # saved by 2.6.0b3
        es01.check(old)
        self.assertIsNone(old["mode_buttons"]["b"])

    def test_preview_covers_every_effect(self):
        for fx in F.FX_EFFECTS:
            li = es01.default_lights()
            li["presets"]["enabled"][0], li["presets"]["effect"][0] = True, fx
            for t in (0, 777, 1 << 31, (1 << 32) - 1):
                frame = es01fx.frame(es01.preset(li, 0), t, 255, False)
                self.assertEqual(len(frame), 18)
                self.assertTrue(all(0 <= x <= 255 for x in frame), (fx, t))

    @unittest.skipUnless(theme, "no Tk")
    def test_themes_are_readable(self):
        for name in theme.THEMES:
            p = theme.palette(name)
            for on in ("bg", "side", "card"):
                for k in ("text", "muted", "accent_text", "good", "bad", "warn"):
                    self.assertGreaterEqual(theme.contrast(p[k], p[on]), 4.5, (name, k, on))
            self.assertGreaterEqual(theme.contrast(p["text"], p["field"]), 4.5, name)
            self.assertGreaterEqual(theme.contrast(p["on_accent"], p["accent"]), 4.5, name)


@unittest.skipUnless(BACKUP, "NYXI_ES01 not set")
class WithFirmware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(BACKUP, "rb") as f:
            cls.pkg, _ = fw.package_from_backup(f.read())
        cls.code = fw.code_of(cls.pkg)

    def test_stock_is_known(self):
        self.assertEqual(fw.identify(self.code), "ES01 1.17")
        self.assertTrue(es01.is_es01(self.pkg))

    def test_settings_come_back_and_undo_is_exact(self):
        rnd = random.Random(1)
        colour = lambda: "%06x" % rnd.randrange(1 << 24)
        for _ in range(25):
            c = es01.default_config()
            c.update(stick_shape="round", dead_zone=rnd.choice(es01.DEAD_ZONES), full_tilt=rnd.choice(es01.FULL_TILT),
                     usb_keep=rnd.random() < .5, idle_minutes=rnd.choice(es01.IDLE_CHOICES))
            ps = c["lights"]["presets"]
            for k in range(8):
                ps["enabled"][k] = rnd.random() < .5
                if ps["enabled"][k]:
                    ps["effect"][k], ps["leds"][k] = rnd.choice(F.FX_EFFECTS), [colour() for _ in range(6)]
            if rnd.random() < .5:
                c["ps4"], c["mode_buttons"]["a"] = True, "ps4"
            before = copy.deepcopy(c)
            new = es01.apply(self.code, c, log=lambda *_: None)[0]
            self.assertEqual(c, before)
            self.assertEqual(len(new), len(self.code))
            back, undone = es01.to_stock(new)
            self.assertTrue(undone)
            self.assertEqual(back, self.code)
            again = es01.apply(back, es01.read_settings(new), log=lambda *_: None)[0]
            self.assertEqual(again, new)

    def test_package(self):
        new = es01.apply(self.code, es01.default_config(), log=lambda *_: None)[0]
        pkg = fw.rebuild(self.pkg, new, fw.MODEL_ES01, 130, own_startup=True, stamp=1)
        self.assertEqual([m for ok, m in fw.verify(pkg) if not ok], [])
        self.assertEqual(fw.code_of(pkg), new)
        # the flashing step has its own checks: 2.6.0b2 refused every ES01 build there
        for own in (False, True):
            b = fw.rebuild(self.pkg, new, fw.MODEL_ES01, 131, own_startup=own, stamp=2)
            gu = helper("gamepad_updater")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(gu.verify_package(gu.Package(bytes(b.data), b.model_id, b.version, "test")), [])
                bad = bytearray(b.data)
                bad[fw.regions(b.data)[3] + 0x45] ^= 1
                self.assertNotEqual(gu.verify_package(gu.Package(bytes(bad), b.model_id, b.version, "test")), [])
        boot = fw.regions(pkg.data)[3]
        self.assertTrue(startup.es01_recovery(pkg.data[boot + 0x400:boot + 0x1000]))


if __name__ == "__main__":
    unittest.main()
