"""USB restart fix: found by shape, checked by running the code (nyxitool/usbfix.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from nyxitool import features as F, fw, lite, usbfix                # noqa: E402

UPDATER, WARRIOR = os.environ.get("NYXI_UPDATER"), os.environ.get("NYXI_WARRIOR_UPDATER")


class Nothing(unittest.TestCase):
    def test_unknown_code(self):
        self.assertIsNone(usbfix.find(bytes(0x4000)))
        self.assertEqual(usbfix.to_stock(bytes(0x4000)), bytes(0x4000))
        with self.assertRaises(fw.FirmwareError):
            usbfix.apply(bytes(0x4000))


@unittest.skipUnless(UPDATER and WARRIOR, "set NYXI_UPDATER and NYXI_WARRIOR_UPDATER")
class Firmware(unittest.TestCase):
    def test_chaos(self):
        code = fw.code_of(fw.load(UPDATER))
        self.assertEqual(usbfix.find(code)[:2], (F.USB_KEEP_SITE[0], bytes.fromhex(F.USB_KEEP_SITE[1])))
        cfg = F.default_config()
        for on in (False, True):
            cfg["usb_keep"] = on
            new = F.apply(code, cfg, log=lambda *a: None)[0]
            self.assertEqual(F.read_settings(new)[0]["usb_keep"], on)
            self.assertEqual(F.to_stock(new), (code, True))

    def test_warrior(self):
        code = fw.code_of(fw.load(WARRIOR))
        cfg = lite.default_config()
        for on in (False, True):
            cfg["usb_keep"] = on
            new = lite.apply(code, cfg, log=lambda *a: None)[0]
            self.assertEqual(lite.read_settings(new)["usb_keep"], on)
            self.assertEqual(lite.to_stock(new), (code, True))

    def test_changed_code_is_refused(self):
        code = bytearray(fw.code_of(fw.load(UPDATER)))
        o = usbfix.find(code)[0] - usbfix.BASE
        code[o - 2] ^= 4                    # another limit: same shape, other behaviour
        self.assertIsNone(usbfix.find(bytes(code)))

    def test_old_settings_file_keeps_stock_sticks(self):
        import json
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"target": "chaos", "version": "1.12"}, f)
        self.assertEqual(F.load_config(f.name)["stick_shape"], "stock")
        os.unlink(f.name)


if __name__ == "__main__":
    unittest.main()
