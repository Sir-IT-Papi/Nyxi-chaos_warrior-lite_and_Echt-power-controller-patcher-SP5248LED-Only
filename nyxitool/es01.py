"""ECHTPower ES01 (KeyLinker ID 1025:2008), firmware 1.17: every change the app can make.

Each place is found by its shape (locate.py, fingerprints in SITES), so nothing here depends on fixed addresses, and
each change keeps the size of what it replaces. No vendor code is stored apart from the few bytes each change replaces."""
import copy

from . import es01_code, features, fw, link, lite, locate, usbfix
from .fw import FirmwareError

BASE = 0x10000000
MODEL = fw.MODEL_ES01
MODES = {"generic": 1, "xbox": 2, "switch": 6}
SLOTS = ("generic", "xbox", "switch", "ps4")            # order in asm/es01/modes.h; PS4 replaces Generic's identity
MODE_KEYS = ("a", "b", "x", "y")
PS4_NAME = "Wireless Controller"
NAME_MAX = 31
# dead zone and full tilt in % of the travel; "stock" leaves the controller's own (KeyLinker) values
DEAD_ZONES = ("stock", "8", "4", "2", "0")
FULL_TILT = ("stock", "80", "90", "95")
IDLE_CHOICES = ("stock", 10, 15, 30, 60, 0)          # minutes, 0 = never
DEFAULTS = {
    "target": "es01",
    "version": "1.30",
    "xbox_rumble_fix": True,        # Xbox mode: accept the standard motor-enable bits
    "usb_keep": False,              # wired Xbox mode: no USB restart while nothing reads it (usbfix.py)
    "motion_fast": False,           # motion sensor at 208 Hz instead of 52
    "stick_shape": "round",         # "round" or "stock" (the circle is stretched by a quarter)
    "stick_fit": True,              # start from a smaller range, so that each stick's real travel is learned
    "dead_zone": "4",
    "full_tilt": "80",
    "idle_minutes": "stock",
    "keep_pairings": True,          # every mode keeps its own paired device (asm/es01/modes.c)
    "reconnect": True,              # with it: Home + a mode button goes back to that mode's device
    "ps4": False,                   # with it: a fourth mode, a DualShock 4 for PCs and Android
    "ps4_lightbar": True,           # games colour both rings
    # with sync. a and b, and modes without a button (None), need keep_pairings
    "mode_buttons": {"a": None, "b": "switch", "x": "generic", "y": "xbox", "alone": "switch"},
    "names": {"on": {"generic": False, "xbox": False, "switch": False, "ps4": False},
              "generic": "ECHTPower ES01", "xbox": "ECHTPower ES01 (Xbox)", "switch": "ECHTPower ES01 (Switch)",
              "ps4": "ECHTPower ES01 (PS4)"},
    "turbo_recovery": True,         # our startup routine: Turbo or the light button while plugging in = recovery mode
    "turbo_off": False,             # Turbo + a button no longer sets rapid-fire, and saved ones are not restored
    "back_buttons": ["stock", "stock"],     # "stock" (KeyLinker, macros), "none" or a button (features.BACK_TARGETS)
    "lights": None,                 # filled in by default_config, see default_lights
}

# ---------------------------------------------------------------- stick lights
# The original light: L3 steps through 8 colours in this order (numbers of the firmware's colour table)
STEPS = (2, 1, 5, 3, 9, 4, 0, 6)
STEP_COLORS = ("006400", "ff0000", "b47400", "aaaa00", "ff1621", "00aaaa", "0000ff", "a000a0")
PALETTE = 0x1004E8D0            # 10 colours, bytes red, blue, green
LEDS = 6                        # left ring 3, right ring 3
BLINKS = features.BLINK_SHIFT
BRIGHTNESS = (10, 20, 35, 50, 75, 100)
LIGHTS_SIZE = 120


def default_lights():
    return {"palette": list(STEP_COLORS),
            "presets": {"enabled": [False] * 8, "leds": [[c] * LEDS for c in STEP_COLORS], "effect": ["static"] * 8,
                        "speed": ["medium"] * 8, "smooth": [False] * 8, "count": [2] * 8,
                        "extra": [[["000000"] * 3 for _ in range(LEDS)] for _ in range(8)]},
            "profile": {"enabled": False, "generic": ["0000ff"] * LEDS, "xbox": ["00ff00"] * LEDS, "switch": ["ff0000"] * LEDS,
                        "ps4": ["a000ff"] * LEDS,
                        "pairing_blink": "pulse", "reconnect_blink": "slow", "while_connected": False, "on_usb": False},
            "low_battery": False, "brightness": 100, "color_order": "grb"}


def lights_used(li):
    """Is any of our own light code needed? (changed step colours are only data)"""
    return any(li["presets"]["enabled"]) or li["profile"]["enabled"] or li["low_battery"]


def sent(c, order):
    """Colour 'rrggbb' as the three bytes sent to an LED."""
    b = bytes.fromhex(c)
    return b if order == "rgb" else bytes([b[1], b[0], b[2]])


def unsent(b, order):
    return bytes(b if order == "rgb" else (b[1], b[0], b[2])).hex()


def preset(li, k):
    """Step k in the form the preview (es01fx.py) and the firmware use."""
    p, o = li["presets"], li["color_order"]
    fx = p["effect"][k] if p["enabled"][k] else "static"
    colours = [[sent(p["leds"][k][x], o) for x in range(LEDS)]] \
        + [[sent(p["extra"][k][x][c], o) for x in range(LEDS)] for c in range(3)]
    return {"effect": fx, "count": p["count"][k], "smooth": bool(p["smooth"][k]), "c": colours,
            "period": features.FX_PERIODS[fx][features.FX_SPEEDS.index(p["speed"][k])]}


def _preset_bytes(li, k):
    p = preset(li, k)
    used = p["count"] if p["effect"] == "cycle" else 1      # the other effects never look at colours 2 to 4
    return bytes([features.FX_EFFECTS.index(p["effect"]), p["count"] - 1 | (4 if p["smooth"] else 0)]) \
        + p["period"].to_bytes(2, "little") + b"".join(b"".join(x) for x in p["c"][:used])


def _check_lights(li):
    p, ok = li["presets"], lambda c: len(c) == 6 and all(x in "0123456789abcdefABCDEF" for x in c)
    if not all(len(p[k]) == 8 for k in p) or any(len(x) != LEDS for x in p["leds"] + p["extra"]) or len(li["palette"]) != 8 \
            or not all(ok(c) for c in li["palette"] + sum(p["leds"], []) + sum(sum(p["extra"], []), [])) \
            or any(x not in features.FX_EFFECTS for x in p["effect"]) or any(x not in features.FX_SPEEDS for x in p["speed"]) \
            or any(x not in (1, 2, 3, 4) for x in p["count"]) or li["brightness"] not in BRIGHTNESS \
            or li["color_order"] not in ("grb", "rgb") \
            or any(len(li["profile"][m]) != LEDS or not all(ok(c) for c in li["profile"][m]) for m in SLOTS) \
            or any(li["profile"][b] not in BLINKS for b in ("pairing_blink", "reconnect_blink")):
        raise FirmwareError("the light settings are not complete or have an unknown value")
OPTION_NAMES = {"xbox_rumble_fix": "Xbox-mode rumble fix", "usb_keep": "staying connected on USB",
                "motion_fast": "faster motion sensor", "round": "round sticks", "stick_fit": "fit to each stick's travel", "sticks": "dead zone and full tilt",
                "idle_minutes": "idle power-off", "mode_buttons": "mode buttons", "names": "Bluetooth names",
                "keep_pairings": "one device per mode", "ps4": "PS4 mode", "back_buttons": "back buttons", "turbo_off": "rapid-fire off",
                "lights": "light effects", "palette": "light colours"}
NEEDS = {"xbox_rumble_fix": ("rumble1", "rumble2"), "usb_keep": ("usb",), "motion_fast": ("accel", "gyro"),
         "round": ("gain",), "sticks": ("full_l", "dead_l", "full_r", "dead_r"), "idle_minutes": ("idle",),
         "mode_buttons": ("alone", "with_y", "with_x"), "names": ("name_sw", "name_xb", "name_gen"),
         "lights": ("light",), "palette": ("colours",),
         "stick_fit": ("range",), "back_buttons": ("back",), "turbo_off": ("turbo", "saved1", "saved2"), "keep_pairings": ("swap", "start", "choose", "home", "latch", "release", "mode_read", "mode_save"),
         "ps4": ("addr", "rec_dev", "rec_hid", "report", "out", "get", "name_gen", "light")}
# place: (address in 1.17, stock bytes, first instruction's shape, instructions, index of the place, hash)
SITES = {
    "light": (0x1001591a, "c56703c78759", 0x1078023, 14, 7, "6e9ce62d64140ee6"),
    "rumble1": (0x10000a30, "13f74600", 0xe69063, 14, 7, "92d4a3bbfdfd3b9b"),
    "rumble2": (0x10000a60, "a18a", 0xb60023, 14, 7, "c8ea9b92fd667d2f"),
    "accel": (0x1001994c, "9305c003", 0xef, 14, 7, "953243e5ed201615"),
    "gyro": (0x10019956, "9305c003", 0xef, 14, 7, "1ade9b7832bda91b"),
    "gain": (0x10004bb2, "e977a107", 0x1000067c5, 14, 7, "1949071ae3961433"),
    "full_l": (0x10004bc0, "83c62900", 0xe79023, 14, 7, "2bc8a7bdc3ab64ce"),
    "dead_l": (0x10004bc4, "03c61900", 0xb2703, 14, 7, "e733dfb62bc598f0"),
    "full_r": (0x10004bfa, "83c69900", 0x1000096da, 14, 7, "13e6ad955ce5b5a1"),
    "dead_r": (0x10004bfe, "03c68900", 0x1000006c2, 14, 7, "e4fbb34845e1b1ba"),
    "idle": (0x10016b58, "45670327c72b", 0x1000067c5, 14, 7, "133b778fd0141e6d"),
    "alone": (0x10018a08, "1947", 0x100000785, 14, 7, "f1517fbe76fcdad4"),
    "with_y": (0x10018a26, "0947", 0x100006745, 14, 7, "3ad43485b9868148"),
    "with_x": (0x10018b7a, "0547", 0x100004422, 14, 7, "d8ceed3bb4c3d1e1"),
    "name_sw": (0x10013cdc, "37e50410130585e7", 0xef, 14, 7, "e883b2d864b1e4e5"),
    "name_xb": (0x10013ce6, "37e50410130585e8", 0x100004482, 14, 7, "2bc391e6ff36c426"),
    "name_gen": (0x10013c86, "511126c006c422c21d47", 0x10000a001, 14, 7, "61e525d2e9bdd51a"),
}
# Places for asm/es01/modes.c and ps4.c, and the firmware's own functions they use: known for 1.17 only
MODE_SITES = {
    "swap": (0x10018A5E, "ef40c262"), "start": (0x1003DB64, "ef401062"), "choose": (0x10018A0A, "63eff600"),
    "home": (0x10018C2A, "69db0d47"), "latch": (0x10018AEC, "231df64e"), "release": (0x10018BCE, "6317b502"), "mode_read": (0x10019676, "ef20606c"), "mode_save": (0x100168C0, "ef50404d"),
    "addr": (0x10013CF0, "611122c0"), "rec_dev": (0x10014FF8, "efe00247"), "rec_hid": (0x10014FB6, "efe0224b"),
    "report": (0x10008956, "4564930784389d46"), "out": (0x10000A16, "0947e397e6fa2547"), "get": (0x1000A6F8, "29494a86"),
    "back": (0x10008BB0, "1733fc0fe700a3fc"),
    "turbo": (0x10018230, "418b"), "saved1": (0x100160A6, "ef609302"), "saved2": (0x100160C4, "ef60b300"),
}
FUNCS = {
    "fw_read": 0x1001BD3C, "fw_save": 0x1001BD94, "fw_flush": 0x1001BCF4, "fw_restart": 0x1003D08A, "fw_check": 0x10042984,
    "fw_register": 0x10043468, "at_chosen": 0x10018A2E, "at_no_mode": 0x10018B7E, "at_go_on": 0x10018A3C,
    "at_switch": 0x10018A46, "at_home": 0x10018BF8, "at_not_home": 0x10018BFC, "at_name": 0x10013C90, "at_latched": 0x10018AF0, "at_release": 0x10018BD2,
    "at_send": 0x1000881E, "at_report": 0x1000895E, "at_out_done": 0x100009C6, "at_out": 0x10000A1E,
    "fw_macros": 0x10017D7A, "at_get": 0x1000A6FC, "at_reply": 0x1000A6A8,
}
# Each axis: highest, lowest and centre reading to start from. The firmware only ever widens this, so a stick that travels
# less than the +-0x4000 of the stock table never gets to the edge there. The Warrior Lite starts from +-0x3000.
RANGE_SITE = (0x10003BD4, "00c000400080" * 4)
RANGE_FIT = bytes.fromhex("00b000500080" * 4)
DEVID = 0x1004E60C              # Generic mode's device ID record
OURS, HOME, PS4 = 0x80, 1, 2    # flags in the MODES table
COLOUR_TABLE = bytes.fromhex("00ff00ff0000000064aa00aa00aaaab40074a0a0004682642800ffff2116")
TILT = 327                          # the firmware's unit for both settings: 1 % of 0x7FFF
EDGE = 0x7060                       # where full tilt is with a margin of 0


class Build:
    def __init__(self, name, sites, gap, missing, tested):
        self.name, self.sites, self.gap, self.missing, self.tested = name, sites, gap, tuple(missing), tested


def default_config():
    return dict(copy.deepcopy(DEFAULTS), lights=default_lights())


def normalize(cfg):
    """Settings with every key present; unknown keys are dropped."""
    full = default_config()
    for k, v in dict(cfg).items():
        if k == "names":
            on = v.get("on") or {}
            full["names"]["on"].update({a: bool(b) for a, b in on.items() if a in SLOTS})
            full["names"].update({a: b for a, b in v.items() if a in SLOTS})
        elif k == "mode_buttons":
            full[k].update({a: b for a, b in v.items() if a in full[k] and (b in SLOTS or b is None)})
            if "b" not in v and "switch" in (full[k]["x"], full[k]["y"]):       # saved before 2.6.0b4: X, Y and alone only
                full[k]["b"] = None
        elif k == "lights":
            for a, b in (v or {}).items():
                if isinstance(full[k].get(a), dict):
                    full[k][a].update({x: copy.deepcopy(y) for x, y in b.items() if x in full[k][a]})
                elif a in full[k]:
                    full[k][a] = copy.deepcopy(b)
        elif k in DEFAULTS:
            full[k] = copy.deepcopy(v)
    if not full["keep_pairings"]:
        full["ps4"] = False
    if not full["ps4"]:
        full["mode_buttons"] = {a: None if b == "ps4" else b for a, b in full["mode_buttons"].items()}
        full["names"]["on"]["ps4"] = False
    full["target"] = "es01"
    return full


def version_number(cfg):
    major, minor = features.parse_version(str(cfg["version"]))
    n = major * 100 + minor
    if n < 117:
        raise FirmwareError("the version must be 1.17 or higher, so that the controller can still be backed up later")
    return n


def is_es01(pkg_or_model):
    return bytes(getattr(pkg_or_model, "model_id", pkg_or_model)) == MODEL


# ---------------------------------------------------------------- instructions
def _li(rd, v):
    """addi rd, x0, v (4 bytes)"""
    if not -2048 <= v < 2048:
        raise FirmwareError(f"value {v} out of range")
    return ((v & 0xFFF) << 20 | rd << 7 | 0x13).to_bytes(4, "little")


def _c_li(rd, v):
    return (0x4001 | rd << 7 | (v & 31) << 2 | (v >> 5 & 1) << 12).to_bytes(2, "little")


def _c_lui(rd, v):
    return (0x6001 | rd << 7 | (v & 31) << 2 | (v >> 5 & 1) << 12).to_bytes(2, "little")


def _lui(rd, v):
    return ((v & 0xFFFFF) << 12 | rd << 7 | 0x37).to_bytes(4, "little")


def _addi(rd, rs, v):
    return ((v & 0xFFF) << 20 | rs << 15 | rd << 7 | 0x13).to_bytes(4, "little")


def _address(rd, a):
    return _lui(rd, (a + 0x800) >> 12) + _addi(rd, rd, a & 0xFFF)


GAIN_ROUND = _c_lui(15, 8) + b"\xfd\x17"               # lui a5, 8; addi a5, a5, -1 = 0x7FFF: the edge of the circle stays at 100 %
NOP = b"\x01\0"
C_RET = b"\x82\x80"


def dead_value(p):
    return int(p)


def full_value(p):
    """The margin that puts full tilt at p % (negative above 88 %, which the firmware's own sum allows)."""
    return round((EDGE - int(p) * 0x8000 / 100) / TILT)


def idle_ticks(minutes):
    """5 ms ticks in steps of 4096 (20 s), as one 'lui' can load them; 0 minutes = never."""
    return 0xFFFFFFFF if minutes == 0 else round(int(minutes) * 12000 / 4096) << 12


# ---------------------------------------------------------------- finding, applying, undoing
def find_build(code):
    code = bytes(code)
    known = fw.identify(code) == "ES01 1.17"
    f, sites = locate.Finder(code), {}
    for n, (a, stock, first, count, index, sig) in SITES.items():
        o = f.find([(first, count, index, sig)])
        if o is None or known and BASE + o != a:
            continue
        size = len(stock) // 2
        sites[n] = (BASE + o, code[o:o + size].hex())
    r = usbfix.find(code)
    if r:
        sites["usb"] = (r[0], r[1].hex())
    if known or code.count(COLOUR_TABLE) == 1:
        o = code.find(COLOUR_TABLE)
        sites["colours"] = (BASE + o, COLOUR_TABLE.hex())
    gap = GAPS + SMALL_GAPS if known else link.free_gaps(code)
    if known:
        sites.update(MODE_SITES, range=RANGE_SITE)
    missing = [o for o, ss in NEEDS.items() if any(s not in sites for s in ss)]
    if len(gap) < 8:
        missing = sorted(set(missing) | {"names", "lights"})
    return Build("ES01 1.17" if known else "untested version", sites, gap, missing, known)


def wanted(cfg):
    c, d = normalize(cfg), DEFAULTS
    return [k for k, on in (
        ("xbox_rumble_fix", c["xbox_rumble_fix"]), ("usb_keep", c["usb_keep"]), ("motion_fast", c["motion_fast"]),
        ("round", c["stick_shape"] == "round"), ("stick_fit", c["stick_fit"]),
        ("sticks", str(c["dead_zone"]) != "stock" or str(c["full_tilt"]) != "stock"),
        ("idle_minutes", c["idle_minutes"] != "stock"), ("turbo_off", c["turbo_off"]), ("back_buttons", any(v != "stock" for v in c["back_buttons"])), ("keep_pairings", c["keep_pairings"]), ("ps4", c["ps4"]),
        ("mode_buttons", not c["keep_pairings"] and any(c["mode_buttons"][k] != d["mode_buttons"][k] for k in ("x", "y", "alone"))),
        ("names", any(c["names"]["on"].values())), ("lights", lights_used(c["lights"])),
        ("palette", [x.lower() for x in c["lights"]["palette"]] != list(STEP_COLORS))) if on]


def without(cfg, options):
    """The settings with these options back at stock."""
    c = normalize(cfg)
    for o in options:
        if o == "sticks":
            c["dead_zone"] = c["full_tilt"] = "stock"
        elif o == "round":
            c["stick_shape"] = "stock"
        elif o == "names":
            c["names"]["on"] = dict.fromkeys(SLOTS, False)
        elif o == "palette":
            c["lights"]["palette"] = list(STEP_COLORS)
        elif o == "lights":
            c["lights"] = dict(default_lights(), palette=c["lights"]["palette"], color_order=c["lights"]["color_order"])
        elif o == "idle_minutes":
            c[o] = "stock"
        elif o == "mode_buttons":
            c[o] = dict(DEFAULTS[o])
        elif o == "back_buttons":
            c[o] = ["stock", "stock"]
        else:
            c[o] = False
    return c


def check(cfg):
    """Raise FirmwareError if a setting has a value that can't be built."""
    c = normalize(cfg)
    version_number(c)
    if str(c["dead_zone"]) not in DEAD_ZONES or str(c["full_tilt"]) not in FULL_TILT:
        raise FirmwareError("unknown dead zone or full tilt")
    if c["idle_minutes"] not in IDLE_CHOICES:
        raise FirmwareError("unknown idle time")
    if c["stick_shape"] not in ("round", "stock"):
        raise FirmwareError("unknown stick shape")
    _check_lights(c["lights"])
    mb = c["mode_buttons"]
    if c["keep_pairings"]:
        used = [mb[k] for k in MODE_KEYS if mb[k]]
        if len(set(used)) != len(used):
            raise FirmwareError("every mode needs its own button")
        if not used and not mb["alone"]:
            raise FirmwareError("every mode is off: leave at least one mode button, or a mode for sync alone")
        if c["ps4"] and "ps4" not in mb.values():
            raise FirmwareError("choose a button for PS4 mode")
    elif sorted(str(mb[k]) for k in ("x", "y", "alone")) != sorted(MODES):
        raise FirmwareError("without \"one device per mode\", X, Y and sync alone each need another mode")
    back_block(c)
    for k, on in c["names"]["on"].items():
        n = c["names"][k]
        if on and (not 1 <= len(n) <= NAME_MAX or any(not 32 <= ord(x) < 127 for x in n)):
            raise FirmwareError(f"the {k} name needs 1 to {NAME_MAX} plain letters, digits or signs")


def back_block(c):
    """The BACK table (struct back in asm/es01/modes.h)."""
    names, out = {k: (byte, bit) for k, _, byte, bit in features.BACK_TARGETS}, bytearray(8)
    if len(c["back_buttons"]) != 2:
        raise FirmwareError("the ES01 has two back buttons")
    for k, v in enumerate(c["back_buttons"]):
        if v == "stock":
            continue
        if v != "none" and v not in names:
            raise FirmwareError(f"back button {k + 1}: unknown button '{v}'")
        out[0] |= 1 << k
        if v != "none":
            out[1 + 3 * k + names[v][0]] |= names[v][1]
    return bytes(out)


def apply(code, cfg, log=print, build=None):
    """(changed code, list of (address, size, what))."""
    code = bytes(code)
    check(cfg)
    c, on = normalize(cfg), wanted(cfg)
    b = build or find_build(code)
    bad = [OPTION_NAMES[o] for o in on if o in b.missing]
    if bad:
        raise FirmwareError("not available for this firmware version: " + ", ".join(bad))
    out, changes = bytearray(code), []

    def put(a, old, new, what):
        o = a - BASE
        if bytes(out[o:o + len(new)]) != old or len(old) != len(new):
            raise FirmwareError(f"{what}: firmware at {a:#x} is not as expected")
        out[o:o + len(new)] = new
        changes.append((a, len(new), what))

    def site(n, new, what):
        put(b.sites[n][0], bytes.fromhex(b.sites[n][1]), bytes.fromhex(new) if isinstance(new, str) else new, what)

    if "xbox_rumble_fix" in on:
        site("rumble1", bytes.fromhex("13f76600"), "Xbox-mode rumble: accept the standard motor bits")
        site("rumble2", bytes.fromhex("a58a"), "Xbox-mode rumble: accept the standard motor bits")
    if "usb_keep" in on:
        site("usb", usbfix.find(code)[2], "USB: stay connected when no program reads the controller")
    if "turbo_off" in on:
        site("turbo", "0147", "Turbo + a button no longer sets rapid-fire")       # andi a4,a4,16 -> li a4,0
        for n in ("saved1", "saved2"):
            site(n, "13000000", "saved rapid-fire buttons not restored")
    if "motion_fast" in on:
        site("accel", _li(11, 0x5C), "motion sensor: accelerometer at 208 Hz")
        site("gyro", _li(11, 0x5C), "motion sensor: gyroscope at 208 Hz")
    if "round" in on:
        site("gain", GAIN_ROUND, "round sticks: the edge of the circle is exactly full tilt")
    if "stick_fit" in on:
        site("range", RANGE_FIT, "sticks: learn the real travel of each one")
    if str(c["dead_zone"]) != "stock":
        v = dead_value(c["dead_zone"])
        site("dead_l", _li(12, v), f"left stick: dead zone {v} %")
        site("dead_r", _li(12, v), f"right stick: dead zone {v} %")
    if str(c["full_tilt"]) != "stock":
        v = full_value(c["full_tilt"])
        site("full_l", _li(13, v), f"left stick: full tilt at {c['full_tilt']} %")
        site("full_r", _li(13, v), f"right stick: full tilt at {c['full_tilt']} %")
    if "idle_minutes" in on:
        t = idle_ticks(c["idle_minutes"])
        site("idle", (_li(14, -1) if t == 0xFFFFFFFF else _lui(14, t >> 12)) + NOP, "idle power-off time")
    if "mode_buttons" in on:
        for s, k in (("with_x", "x"), ("with_y", "y"), ("alone", "alone")):
            site(s, _c_li(14, MODES[c["mode_buttons"][k]]), f"sync {'alone' if k == 'alone' else '+ ' + k.upper()}: "
                 + c["mode_buttons"][k])
    names_at, modes_at, lights_at = b.gap[0][0], b.gap[0][0] + 4 * (NAME_MAX + 1), b.gap[1][0]
    if "names" in on or "ps4" in on:
        for i, k in enumerate(SLOTS):
            n = c["names"][k] if c["names"]["on"][k] else PS4_NAME if k == "ps4" and "ps4" in on else ""
            if n:
                a = names_at + i * (NAME_MAX + 1)
                put(a, bytes(NAME_MAX + 1), n.encode().ljust(NAME_MAX + 1, b"\0"), f"Bluetooth name: {k}")
                if k != "ps4" and not (k == "generic" and "ps4" in on):
                    site({"generic": "name_gen", "xbox": "name_xb", "switch": "name_sw"}[k],
                         _address(10, a) + (C_RET if k == "generic" else b""), f"Bluetooth name: {k}")
    li = c["lights"]
    if "palette" in on:
        t = bytearray(COLOUR_TABLE)
        for k, n in enumerate(STEPS):
            g, r, x = sent(li["palette"][k], li["color_order"])
            if li["palette"][k].lower() != STEP_COLORS[k]:
                t[3 * n:3 * n + 3] = bytes([r, x, g])
        site("colours", bytes(t), "lights: colours of the 8 steps")
    roots, data = [], {}
    light_code = "light_hook" if "lights" in on else "bar_hook" if "ps4" in on and c["ps4_lightbar"] else None
    if light_code:
        roots.append(light_code)
        data = {f"preset{k}": _preset_bytes(li, k) for k in range(8) if li["presets"]["enabled"][k]}
    if "keep_pairings" in on:
        roots += ["swap_hook", "start_hook", "choose_hook", "home_hook", "latch_hook", "release_hook", "mode_read", "mode_save"]
    if "ps4" in on:
        roots += ["own_addr", "name_hook", "rec_dev", "report_hook", "out_hook", "get_hook"]
        data["our_devid"] = lite._ps4_devid(code, DEVID)
        data["our_record"] = features.ds4_hid_record().rstrip(b"\0") + b"\0"
    if "back_buttons" in on:
        roots.append("back_hook")
    if roots:
        tables = {"NAMES": (names_at, 4 * (NAME_MAX + 1)), "MODES": (modes_at, 8), "BACK": (modes_at + 8, 8), "LIGHTS": (lights_at, LIGHTS_SIZE)}
        tables.update({n: (lite._run(a) if n.startswith("at_") else a, 0) for n, a in FUNCS.items()})
        try:
            pieces, where = link.link(roots, b.gap, tables, data, es01_code)
        except FirmwareError:
            raise FirmwareError("these options together need more free space than the firmware has. Use fewer custom light "
                                "steps, or fewer colours in \"colour cycle\" steps") from None
        for a, x in pieces:
            put(a, bytes(len(x)), x, "added routines and light steps (asm/es01)")
    if light_code:
        pr = li["profile"]
        number = bytearray(b"\xff" * 10)
        for k, n in enumerate(STEPS):
            number[n] = k
        flags = pr["enabled"] | pr["while_connected"] << 1 | pr["on_usb"] << 2 | li["low_battery"] << 3 \
            | (li["color_order"] == "rgb") << 4 | bool("ps4" in on and c["ps4_lightbar"]) << 5
        blob = b"".join(where.get(f"preset{k}", 0).to_bytes(4, "little") for k in range(8)) + bytes(number) \
            + bytes([flags, round(li["brightness"] * 2.55), BLINKS[pr["reconnect_blink"]], BLINKS[pr["pairing_blink"]]]) \
            + b"".join(sent(x, li["color_order"]) for m in SLOTS for x in pr[m])
        put(lights_at, bytes(LIGHTS_SIZE), blob.ljust(LIGHTS_SIZE, b"\0"), "lights: settings")
        site("light", features._jal(1, b.sites["light"][0], where[light_code]) + NOP, "lights: our part after the original light")
    if "back_buttons" in on:
        put(modes_at + 8, bytes(8), back_block(c), "back buttons: settings")
        site("back", features._call_auipc(lite._run(b.sites["back"][0]), where["back_hook"]), "back buttons set in the app")
    if "keep_pairings" in on:
        slot = lambda m: SLOTS.index(m) if m else 0xFF
        mb = c["mode_buttons"]
        put(modes_at, bytes(8), bytes([slot(mb[k]) for k in MODE_KEYS] + [slot(mb["alone"]), OURS | (HOME if c["reconnect"] else 0)
                                                                       | (PS4 if c["ps4"] else 0), 0, 0]), "modes: buttons and options")
        for n, to, rd, what in (("swap", "swap_hook", 1, "swap at a mode change"), ("start", "start_hook", 1, "check at every start"),
                                ("choose", "choose_hook", 0, "mode buttons with sync"),
                                ("home", "home_hook", 0, "reconnect with Home and a mode button"),
                                ("latch", "latch_hook", 0, "remember the mode button while Home is down"),
                                ("release", "release_hook", 0, "Home also while already reconnecting"),
                                ("mode_read", "mode_read", 1, "read the mode at the start"),
                                ("mode_save", "mode_save", 1, "save the mode once connected")):
            site(n, features._jal(rd, b.sites[n][0], where[to]), "one device per mode: " + what)
    if "ps4" in on:
        jump = lambda n, to, rd, what: site(n, features._jal(rd, b.sites[n][0], where[to]), "PS4 mode: " + what)
        jump("addr", "own_addr", 0, "its own Bluetooth address")
        jump("rec_dev", "rec_dev", 1, "device ID 054C:05C4")
        jump("rec_hid", "rec_hid", 1, "Bluetooth HID record")
        jump("get", "get_hook", 0, "calibration replies")
        site("name_gen", features._jal(0, b.sites["name_gen"][0], where["name_hook"]) + NOP * 3, "PS4 mode: Bluetooth name")
        for n, to, what in (("report", "report_hook", "report builder"), ("out", "out_hook", "rumble and light bar")):
            site(n, lite._jump_auipc(lite._run(b.sites[n][0]), where[to]), "PS4 mode: " + what)
    return bytes(out), changes


def to_stock(code):
    """(stock code, changed?) for 1.17 changed by this app; anything else comes back as it is."""
    code = bytes(code)
    if fw.identify(code):
        return code, False
    if len(code) < 0x50000:
        return code, False
    c = bytearray(code)
    for a, stock in [(v[0], v[1]) for v in SITES.values()] + list(MODE_SITES.values()) + [USB_SITE, RANGE_SITE]:
        b = bytes.fromhex(stock)
        c[a - BASE:a - BASE + len(b)] = b
    for a, n in GAPS + SMALL_GAPS:
        c[a - BASE:a - BASE + n] = bytes(n)
    c[PALETTE - BASE:PALETTE - BASE + len(COLOUR_TABLE)] = COLOUR_TABLE
    return (bytes(c), True) if fw.identify(bytes(c)) == "ES01 1.17" else (code, False)


USB_SITE = (0x1000F964, "63f7e704")
NAME_GAP = 0x10000050
GAPS = [(0x10000050, 0x1a8), (0x1000dad8, 0x128), (0x1000f424, 0x1dc), (0x10011640, 0x1c0), (0x100132d4, 0x12c), (0x10013498, 0x168), (0x1001dccc, 0x134), (0x1002b658, 0x1a8), (0x1002b84c, 0x1b4), (0x1002ba54, 0x1ac), (0x1002bd24, 0xdc), (0x1002bf14, 0xec), (0x1002c09c, 0x164), (0x1003d6a4, 0x15c), (0x1003d8b0, 0x148), (0x100478a8, 0x158), (0x10047b18, 0xe4)]
# Smaller ones of the same kind, each from the end of a function to the start of the next group
SMALL_GAPS = [(0x1000a4e0, 0x120), (0x1001df80, 0x7c), (0x1002bea8, 0x54), (0x10012954, 0xac), (0x1001a348, 0xb8), (0x100261d0, 0x30), (0x1002c5c8, 0x38), (0x10041d90, 0x70)]
LIGHTS_AT = GAPS[1][0]
MODES_AT = NAME_GAP + 4 * (NAME_MAX + 1)


def read_settings(code):
    """The settings of a build made by this app (stock firmware gives everything off)."""
    c = without(default_config(), NEEDS)
    stock, changed = to_stock(code)
    if not changed:
        return c
    at = lambda a, n: bytes(code[a - BASE:a - BASE + n])
    now = lambda n: at(SITES[n][0], len(SITES[n][1]) // 2)
    ch = lambda n: now(n) != bytes.fromhex(SITES[n][1])
    c["xbox_rumble_fix"], c["motion_fast"] = ch("rumble1"), ch("accel")
    c["usb_keep"] = at(USB_SITE[0], 4) != bytes.fromhex(USB_SITE[1])
    c["stick_shape"] = "round" if ch("gain") else "stock"
    c["stick_fit"] = at(RANGE_SITE[0], 24) == RANGE_FIT
    c["dead_zone"] = next((p for p in DEAD_ZONES[1:] if now("dead_l") == _li(12, dead_value(p))), "stock")
    c["full_tilt"] = next((p for p in FULL_TILT[1:] if now("full_l") == _li(13, full_value(p))), "stock")
    if ch("idle"):
        w = int.from_bytes(now("idle")[:4], "little")
        t = 0xFFFFFFFF if w & 0x7F == 0x13 else w & 0xFFFFF000
        c["idle_minutes"] = next((m for m in IDLE_CHOICES[1:] if idle_ticks(m) == t), "stock")
    site = lambda n: at(MODE_SITES[n][0], len(MODE_SITES[n][1]) // 2) != bytes.fromhex(MODE_SITES[n][1])
    c["keep_pairings"], c["ps4"] = site("start"), site("report")
    c["turbo_off"] = site("turbo")
    if site("back"):
        t = at(MODES_AT + 8, 8)
        for k in range(2):
            if t[0] >> k & 1:
                m = t[1 + 3 * k:4 + 3 * k]
                c["back_buttons"][k] = next((n for n, _, byte, bit in features.BACK_TARGETS if m[byte] & bit), "none")
    if c["keep_pairings"]:
        t = at(MODES_AT, 8)
        slot = lambda v: SLOTS[v] if v < 4 else None
        c["mode_buttons"] = {**{k: slot(t[i]) for i, k in enumerate(MODE_KEYS)}, "alone": slot(t[4])}
        c["reconnect"] = bool(t[5] & HOME)
    else:
        for s, k in (("with_x", "x"), ("with_y", "y"), ("alone", "alone")):
            v = int.from_bytes(now(s), "little") >> 2 & 31
            c["mode_buttons"][k] = next((m for m, n in MODES.items() if n == v), DEFAULTS["mode_buttons"][k])
        if "switch" in (c["mode_buttons"]["x"], c["mode_buttons"]["y"]):
            c["mode_buttons"]["b"] = None
        c["reconnect"] = True
    for i, (k, s) in enumerate((("generic", "name_gen"), ("xbox", "name_xb"), ("switch", "name_sw"), ("ps4", None))):
        if c["ps4"] if s is None else ch(s):
            n = at(NAME_GAP + i * (NAME_MAX + 1), NAME_MAX + 1).split(b"\0")[0].decode("ascii", "replace")
            if n and (k, n) != ("ps4", PS4_NAME):
                c["names"][k], c["names"]["on"][k] = n, True
    li, pr, ps = c["lights"], c["lights"]["profile"], c["lights"]["presets"]
    b = at(LIGHTS_AT, LIGHTS_SIZE)
    ours = ch("light")
    if c["ps4"] and not ours:
        c["ps4_lightbar"] = False
    if ours:
        f = b[42]
        li["color_order"] = order = "rgb" if f & 16 else "grb"
        pr["enabled"], pr["while_connected"], pr["on_usb"] = bool(f & 1), bool(f & 2), bool(f & 4)
        li["low_battery"] = bool(f & 8)
        li["brightness"] = min(BRIGHTNESS, key=lambda x: abs(round(x * 2.55) - b[43]))
        styles = {v: k for k, v in BLINKS.items()}
        pr["reconnect_blink"], pr["pairing_blink"] = styles.get(b[44], "slow"), styles.get(b[45], "pulse")
        c["ps4_lightbar"] = bool(f & 32) or not c["ps4"]
        for i, m in enumerate(SLOTS if c["ps4"] else MODES):
            pr[m] = [unsent(b[46 + 18 * i + 3 * x:49 + 18 * i + 3 * x], order) for x in range(LEDS)]
        for k in range(8):
            p = int.from_bytes(b[4 * k:4 * k + 4], "little")
            if not p:
                continue
            x = bytearray(at(p, 76))
            used = (x[1] & 3) + 1 if features.FX_EFFECTS[x[0]] == "cycle" else 1
            x[4 + 18 * used:] = bytes(18 * (4 - used))      # what follows is not part of it
            fx, per = features.FX_EFFECTS[x[0]], int.from_bytes(x[2:4], "little")
            col = [[unsent(x[4 + 18 * n + 3 * d:7 + 18 * n + 3 * d], order) for d in range(LEDS)] for n in range(4)]
            ps["enabled"][k], ps["effect"][k], ps["leds"][k] = True, fx, col[0]
            ps["count"][k], ps["smooth"][k] = (x[1] & 3) + 1, bool(x[1] & 4)
            ps["extra"][k] = [[col[n][d] for n in (1, 2, 3)] for d in range(LEDS)]
            periods = features.FX_PERIODS[fx]
            if fx != "static":
                ps["speed"][k] = features.FX_SPEEDS[min(range(5), key=lambda i: abs(periods[i] - per))]
    t = at(PALETTE, len(COLOUR_TABLE))
    for k, n in enumerate(STEPS):
        r, x, g = t[3 * n:3 * n + 3]
        if t[3 * n:3 * n + 3] != COLOUR_TABLE[3 * n:3 * n + 3]:
            li["palette"][k] = unsent(bytes([g, r, x]), li["color_order"])
    return c
