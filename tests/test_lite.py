"""NYXI Warrior Lite. Tests that need firmware run when NYXI_WARRIOR_UPDATER names NYXI's 1.71 updater and
NYXI_WARRIOR_169 a 1.69 backup or its extracted code."""
import contextlib
import hashlib
import importlib.util
import io
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
from nyxitool import fw, link, lite, locate, startup                              # noqa: E402

UPDATER = os.environ.get("NYXI_WARRIOR_UPDATER")
OLD = os.environ.get("NYXI_WARRIOR_169")
ALL_ON = dict(dead_zone="4", full_tilt="95", back_buttons=["zr", "none"], switch_positions=True, turbo_off=True,
              idle_minutes=30, brightness=30, ps4=True, reconnect="both", sync_alone="xbox",
              mode_buttons=dict(generic="l", xbox="x", xbox2="up", switch=None), version="2.05", names=dict(
                  on=dict(switch=True, ps4=True), generic="My pad", ps4="Sofa pad"), lights=dict(
                  generic=lite.light("breathe", ["ff0000"], 2), xbox=lite.light("fade", ["8000ff", "00ff00", "123456"], 5),
                  xbox2=lite.light("rainbow"), switch=lite.light("static", ["ffa000"])))


def helper(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "nyxitool", "helpers", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class LiteRecovery(unittest.TestCase):
    def test_helper_and_app_agree(self):
        rm = helper("recovery_mode")
        for n in ("MODEL_LITE", "LITE_T_82", "LITE_T_INFO", "LITE_HDR100", "LITE_MAC_AT", "LITE_EPIC", "STUB_PLAIN",
                  "STARTUP_PLAIN"):
            self.assertEqual(getattr(rm, n), getattr(startup, n), n)
        self.assertEqual(hashlib.sha256(startup.STARTUP_PLAIN).hexdigest(), startup.STARTUP_PLAIN_SHA)
        self.assertEqual(hashlib.sha256(startup.STARTUP_LITE).hexdigest(), startup.STARTUP_LITE_SHA)

    def test_lite_never_gets_the_chaos_routines(self):
        """They read PB5 as Turbo; on the Lite that pin says whether it is charging."""
        rm = helper("recovery_mode")
        f = rm.family(fw.MODEL_LITE)
        self.assertEqual((f["stub"], f["startup"]), (rm.STUB_PLAIN, rm.STARTUP_PLAIN))
        self.assertEqual(startup.layout(fw.MODEL_LITE)[3], startup.STARTUP_LITE)
        self.assertEqual(rm.family(fw.MODEL_CHAOS)["stub"], rm.STUB)
        slot = rm.complete_trigger(fw.MODEL_LITE, 169)[-0x1000:]
        self.assertTrue(rm.rom_accepts(slot) and startup.is_stub(slot))
        self.assertEqual(slot[0x400:], rm.make_slot(rm.STUB_PLAIN)[0x400:])


class LiteSettings(unittest.TestCase):
    def test_settings_from_2_1(self):
        c = lite.normalize({"target": "lite", "colors": {"xbox": "#8000ff", "switch": None}})
        self.assertEqual(c["lights"]["xbox"], lite.light("static", ["8000ff"]))
        self.assertIsNone(c["lights"]["switch"])

    def test_bad_settings(self):
        for bad in (dict(dead_zone="3"), dict(back_buttons=["nope", "stock"]), dict(brightness=90),
                    dict(lights=dict(xbox=lite.light("disco"))), dict(lights=dict(xbox=lite.light("static", []))),
                    dict(lights=dict(xbox=lite.light("static", ["ff"]))), dict(lights=dict(xbox=lite.light(speed=6))),
                    dict(version="1.7a"), dict(version="0.50"), dict(names=dict(on=dict(switch=True), switch="")), dict(names=dict(generic="")), dict(names=dict(xbox="x" * 32)), dict(mode_buttons=dict(xbox="a")),
                    dict(mode_buttons=dict(xbox="minus")), dict(reconnect="turbo"), dict(stick_shape="star"),
                    dict(mode_buttons=dict.fromkeys(lite.MODE_SLOTS), sync_alone=None)):
            with self.assertRaises(fw.FirmwareError):
                lite.check(bad)

    def test_names_saved_by_2_3_0(self):
        n = lite.normalize(dict(names=dict(enabled=True, generic="A", xbox="B")))["names"]
        self.assertEqual((n["on"], n["generic"], n["xbox"]), (dict(generic=True, xbox=True, xbox2=True, switch=False, ps4=False), "A", "B"))
        off = lite.normalize(dict(names=dict(enabled=False)))
        self.assertNotIn("names", lite.wanted(off))
        self.assertEqual(lite.name_block(off), bytes(128))
        self.assertEqual(lite.name_block(dict(off, ps4=True))[64:84], b"Wireless Controller\0")

    def test_ps4_needs_pairings(self):
        with self.assertRaises(fw.FirmwareError):
            lite.apply(bytes(0x60000), dict(ps4=True, keep_pairings=False), build=lite.KNOWN["Warrior Lite 1.71"])

    def test_strobe_is_at_most_3_a_second(self):
        self.assertGreaterEqual(min(lite.ROUND["strobe"]), 1 / 3)
        self.assertGreaterEqual(65536 / int.from_bytes(lite.light_block({"lights": {
            "generic": lite.light("strobe", speed=5)}})[2:4], "little") / 200, 1 / 3)

    def test_added_code_fits_its_gaps(self):
        """Everything on at once (Home + mode too), in the free space of every known version, without overlaps."""
        roots = [r for v in lite.ROOTS.values() for r in v] + ["latch_hook", "release_hook"]
        for b in lite.KNOWN.values():
            pieces, _ = link.link(dict.fromkeys(roots), b.gaps + b.extra, lite.TABLES, {"a": bytes(107), "b": bytes(356)})
            space = b.gaps + b.extra
            taken = sorted([(a, a + len(c)) for a, c in pieces] + [(a, a + n) for a, n in lite.TABLES.values()])
            self.assertTrue(all(x[1] <= y[0] for x, y in zip(taken, taken[1:])))
            for a, c in pieces:
                self.assertTrue(any(x <= a and a + len(c) <= x + n for x, n in space), hex(a))


class LiteFirmwareTests:
    def test_known(self):
        self.assertEqual(fw.identify(self.code), self.name)
        self.assertEqual([m for ok, m in fw.verify(self.src) if not ok], [])

    def test_stock_bytes_and_free_space(self):
        for a, h in list(lite.KNOWN[self.name].sites.values()) + [
                (a, "00" * n) for a, n in lite.KNOWN[self.name].gaps + list(lite.TABLES.values()) + lite.OLD_SPACE]:
            b = bytes.fromhex(h)
            self.assertEqual(self.code[a - lite.BASE:a - lite.BASE + len(b)], b, hex(a))

    def test_everything_off_changes_nothing(self):
        self.assertEqual(lite.apply(self.code, lite.without(ALL_ON, lite.NEEDS)), (self.code, []))

    def test_round_trip(self):
        for cfg in ({}, ALL_ON, dict(ps4=True), dict(ALL_ON, stick_shape="stock"), dict(stick_shape="gate", dead_zone="4", full_tilt="98"), dict(keep_pairings=False, dead_zone="0"),
                    dict(idle_minutes=0, names=dict(enabled=False), reconnect="off", sync_alone=None)):
            new, _ = lite.apply(self.code, cfg)
            self.assertEqual(lite.to_stock(new), (self.code, True))
            # the version number is in the package, not in the code
            self.assertEqual(dict(lite.read_settings(new), version=0), dict(lite.normalize(cfg), version=0))
            with self.assertRaises(fw.FirmwareError):
                lite.apply(new, cfg)

    def test_search_finds_the_known_places(self):
        """Treated as an unknown version, the search must give exactly the tested table."""
        c = bytearray(self.code)
        c[0x30000] ^= 1
        b, k = lite.find_build(bytes(c)), lite.KNOWN[self.name]
        self.assertEqual((b.sites, b.funcs, b.tilt, b.gaps, b.missing, b.tested),
                         (k.sites, k.funcs, k.tilt, k.gaps, (), False))

    def test_search_leaves_out_what_changed(self):
        k = lite.KNOWN[self.name]
        for place, option in (("rumble1", "xbox_rumble_fix"), ("cap", "keep_pairings"), ("color", "lights"),
                              ("sticks", "sticks"), ("turbo", "turbo_off")):
            c = bytearray(self.code)
            o = k.sites[place][0] - lite.BASE
            c[o:o + 2] = b"\x01\x00"
            b = lite.find_build(bytes(c))
            self.assertIn(option, b.missing)
            with self.assertRaises(fw.FirmwareError):
                lite.apply(bytes(c), ALL_ON)
            # an unknown version has less proven free space: everything fits there without PS4 mode, and PS4 mode without the rest
            new, _ = lite.apply(bytes(c), lite.without(ALL_ON, set(b.missing) | {"ps4"}))
            self.assertTrue(lite.has_our_code(new))
            new, _ = lite.apply(bytes(c), lite.without(ALL_ON, set(b.missing) | {"lights", "back_buttons"} | ({"ps4"} if "keep_pairings" in b.missing else set())))
            self.assertTrue(lite.has_our_code(new))
        c = bytearray(self.code)                                 # free space is not free
        c[lite.TABLES["VEC"][0] - lite.BASE + 5] = 1
        self.assertIn("keep_pairings", lite.find_build(bytes(c)).missing)
        for a in lite.VARIABLES:                                 # a variable that moved
            f = locate.Finder(self.code)
            sig, _ = lite.VARIABLES[a]
            o, c = f.find([sig]), bytearray(self.code)
            if c[o] & 0x7F == 0x23:
                c[o] ^= 0x80
            else:
                c[o + 2] ^= 0x20
            self.assertTrue(lite.find_build(bytes(c)).missing, hex(a))

    def test_build_passes_both_checkers(self):
        new, _ = lite.apply(self.code, ALL_ON)
        gu = helper("gamepad_updater")
        for own in (False, True):
            pkg = fw.rebuild(self.src, new, fw.MODEL_LITE, self.src.version, own_startup=own, stamp=7)
            self.assertEqual([m for ok, m in fw.verify(pkg) if not ok], [])
            self.assertEqual(fw.code_of(pkg), new)
            with contextlib.redirect_stdout(io.StringIO()):
                bad = gu.verify_package(gu.Package(bytes(pkg.data), pkg.model_id, pkg.version, "test"))
            self.assertEqual(bad, [])


    def test_recovery_option_is_read_back(self):
        for own in (False, True):
            pkg = fw.rebuild(self.src, self.code, fw.MODEL_LITE, self.src.version, own_startup=own, stamp=7)
            boot = fw.regions(pkg.data)[3]
            self.assertEqual(startup.lite_recovery(pkg.data[boot + 0x400:boot + 0x1000]), own)


@unittest.skipUnless(UPDATER, "set NYXI_WARRIOR_UPDATER")
class Lite171(LiteFirmwareTests, unittest.TestCase):
    name = "Warrior Lite 1.71"

    @classmethod
    def setUpClass(cls):
        cls.src = fw.load(UPDATER)
        cls.code = fw.code_of(cls.src)


@unittest.skipUnless(OLD and UPDATER, "set NYXI_WARRIOR_169 and NYXI_WARRIOR_UPDATER")
class Lite169(LiteFirmwareTests, unittest.TestCase):
    name = "Warrior Lite 1.69"

    @classmethod
    def setUpClass(cls):
        with open(OLD, "rb") as f:
            raw = f.read()
        if len(raw) != fw.FLASH_SIZE:
            raise unittest.SkipTest("needs the 1.69 backup")
        cls.src, _ = fw.package_from_backup(raw)
        cls.code = fw.code_of(cls.src)


if __name__ == "__main__":
    unittest.main()
