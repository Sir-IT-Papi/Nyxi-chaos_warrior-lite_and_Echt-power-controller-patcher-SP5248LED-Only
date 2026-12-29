"""Chaos firmware other than ECHTPower 1.05: conversion of NYXI 1.00, and untested versions."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from nyxitool import convert, features as F, fw, trial             # noqa: E402

UPDATER, OLD = os.environ.get("NYXI_UPDATER"), os.environ.get("NYXI_CHAOS_100")


@unittest.skipUnless(UPDATER and OLD, "set NYXI_UPDATER and NYXI_CHAOS_100")
class Versions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.new = fw.code_of(fw.load(UPDATER))
        with open(OLD, "rb") as f:
            cls.old = f.read()

    def changed(self, *offsets):
        c = bytearray(self.old)
        for o in offsets:
            c[o] ^= 0x10
        return bytes(c)

    def test_exact(self):
        self.assertEqual(convert.chaos_100_to_105(self.old), self.new)
        self.assertEqual(F.to_stock(self.old), (self.new, False))
        self.assertIsNone(convert.chaos_100_to_105(self.new))

    def test_other_version_number_only(self):
        c = bytearray(self.old)
        c[0x3B1C:0x3B1E] = b"\x01\x02"
        self.assertEqual(F.to_stock(bytes(c)), (self.new, False))

    def test_any_other_difference_is_not_taken_for_105(self):
        for o in (0x91A, 0x119C8, 0x20000, 0x4E000):
            with self.assertRaises(fw.FirmwareError):
                F.to_stock(self.changed(o))

    def test_untested(self):
        self.assertEqual(trial.examine(self.new)[1:], ([], 1))
        base, missing, _ = trial.examine(self.changed(0x91A))
        self.assertIn("xbox_rumble_fix", missing)
        self.assertNotIn("palette", missing)
        cfg = trial.without(F.default_config(), missing)
        code = F.apply(base, cfg, lambda *a: None)[0]
        self.assertEqual(code[0x91A], self.old[0x91A] ^ 0x10)           # the changed place is left alone
        base, missing, _ = trial.examine(self.changed(0x12DB6))
        self.assertIn("preset_leds", missing)
        self.assertNotIn("xbox_rumble_fix", missing)
        self.assertIsNone(trial.examine(bytes(len(self.old))))


if __name__ == "__main__":
    unittest.main()
