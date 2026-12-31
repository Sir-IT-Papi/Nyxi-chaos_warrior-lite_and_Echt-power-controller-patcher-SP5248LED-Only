"""Firmware changes for the NYXI Warrior Lite (SP04-LV), firmware 1.69 and 1.71, and others on trial.

The Lite shares the chip, startup format and Bluetooth stack with the Chaos, but its firmware is a
different build, so it has its own patch list. Source of the added code: asm/lite/ (built by
asm/lite/update_app.py); the places it hooks into per version: lite_sigs.py. Every change checks the
stock bytes first and can be undone (to_stock)."""
import copy
import hashlib

from . import features, fw, link, locate, usbfix
from .fw import FirmwareError, MODEL_LITE
from .features import BACK_TARGETS, _beq, _call_auipc, _jal
from .lite_sigs import BATTERY, COLOR_TABLE, PLACES, RECORDS, SIGS, VARIABLES

BASE = 0x10000000

DEFAULTS = {
    "target": "lite",
    "xbox_rumble_fix": True,        # Xbox mode: accept the standard motor-enable bits
    "keep_pairings": True,          # one remembered device per mode; Capture reconnects
    "ps4": False,                   # the fourth mode is a PS4 controller instead of a second Xbox profile
    "ps4_lightbar": True,           # games colour the main light
    "mode_buttons": {"generic": "a", "xbox": "x", "xbox2": "y", "switch": "b"},        # None = mode off
    "sync_alone": "switch",         # mode for sync held 3 s without a button, or None
    "reconnect": "home",            # RECONNECT key
    "version": "1.90",              # the number the controller reports in update mode; NYXI's own are 1.69 and 1.71
    # Bluetooth names: "on" says which modes use theirs, the others keep the stock name
    "names": {"on": {"generic": True, "xbox": True, "xbox2": True, "switch": False, "ps4": False},
              "generic": "NYXI Warrior Lite (Generic)", "xbox": "NYXI Warrior Lite (Xbox)",
              "xbox2": "NYXI Warrior Lite (Xbox 2)", "switch": "NYXI Warrior Lite (Switch)", "ps4": "NYXI Warrior Lite (PS4)"},
    "stick_shape": "round",         # "round", "gate" (round, for an octagonal GameCube gate), or "stock": per axis (1.69) or stretched to a square (1.71)
    "dead_zone": "stock",           # stick dead zone: DEAD_ZONES key
    "full_tilt": "stock",           # where the stick counts as fully tilted: FULL_TILT key
    "back_buttons": ["stock", "stock"],                 # M1, M2: "stock", "none" or a button
    "switch_positions": False,      # Switch mode: buttons by position instead of by label
    "turbo_off": False,
    "usb_keep": False,              # wired Xbox mode: no USB restart while nothing reads it (usbfix.py)
    "idle_minutes": "stock",        # "stock" or minutes; 0 = never
    "lights": {"generic": None, "xbox": None, "xbox2": None, "switch": None},   # None = stock, or see light()
    "brightness": 15,               # percent of full LED power for these lights
    "low_battery": False,           # main light: a red pulse every 10 s below about 10 %
    "turbo_recovery": True,
}
DEAD_ZONES = {"stock": 0xFF, "8": 4, "4": 2, "2": 1, "0": 0}        # % of travel -> firmware units
# % of travel -> outer margin. 1.71 counts it in percent of the travel, older versions in the dead zone's units
FULL_TILT = {"percent": {"stock": 0xFF, "90": 10, "95": 5, "98": 2}, "units": {"stock": 0xFF, "90": 5, "95": 2, "98": 1}}
ROUND_DEAD = {"stock": 43, "8": 21, "4": 10, "2": 5, "0": 0}         # the same for round sticks, in 1/256 of the travel
ROUND_FULL = {"stock": 49, "90": 26, "95": 13, "98": 5}
MODE_KEYS = ("a", "b", "x", "y", "l", "r", "up", "down", "left", "right")
MODE_SLOTS = ("generic", "xbox", "switch", "xbox2")                     # slot numbers in asm/lite/lite.c
RECONNECT = {"home": 2, "capture": 1, "both": 3, "off": 0}
NAME_MAX = 31
PS4_NAME = "Wireless Controller"
IDLE_CHOICES = ("stock", 5, 10, 15, 30, 60, 0)
LIGHT_SLOTS = ("generic", "xbox", "xbox2", "switch")
STOCK_COLORS = {"generic": "00ff00", "xbox": "0000ff", "xbox2": "ff00ff", "switch": "ffffff"}
BRIGHTNESS = (5, 15, 30, 50)
EFFECTS = ("static", "breathe", "cycle", "fade", "rainbow", "strobe", "heartbeat", "candle")    # order: asm/lite/lite.c
# seconds for one round at speed 1 (slow) to 5 (fast). Strobe stays at or below 3 flashes a second.
ROUND = {"static": (1, 1, 1, 1, 1), "breathe": (8, 5, 3.5, 2.5, 1.5), "cycle": (12, 8, 4, 2, 1), "fade": (30, 16, 8, 4, 2),
         "rainbow": (60, 30, 12, 6, 3), "strobe": (2, 1.2, 0.8, 0.5, 0.34), "heartbeat": (2, 1.5, 1.1, 0.8, 0.6),
         "candle": (0.5, 0.3, 0.2, 0.12, 0.08)}

# Tables the added code reads: 1.69, 1.71 and so far every version has free space here
TABLES = {"CFG": (0x1002E050, 16), "FX": (0x1002E520, 64), "VEC": (0x1002E560, 40), "CFG2": (0x1002E710, 16),
          "NAMES": (0x1002E720, 96), "VEC2": (0x1002E780, 80), "NAME_SW": (0x1002E7D0, 32)}
VEC2 = ("chosen", "not_chosen", "alone_done", "home_zero", "home_stock", "home_switch", "name_go", "curve", "register",
        "send", "report_go", "out_done", "out_go", "get_go", "reply")      # then our two service records
# free space that 2.1 and 2.2 used, always at these addresses; a few bytes more than build.gaps in places
OLD_SPACE = [(0x1002DE54, 0x1AC), (0x1002E050, 0x1B0), (0x1002E254, 0x1AC), (0x1002E520, 0xE0), (0x1002E710, 0xF0),
             (0x1002E898, 0x168)]
OURS = 0x80                     # CFG2.flags: made by 2.3 or later

# what each option needs: places, firmware functions, variables
NEEDS = {
    "xbox_rumble_fix": (("rumble1", "rumble2"), (), ()),
    "keep_pairings": (("swap", "start", "cap", "beq", "mode", "choose", "alone", "home"),
                      ("read", "save", "flush", "own_addr", "bt_restart", "host_check") + VEC2[:6],
                      (0x115F2, 0x11572, 0x115F4, 0x10C8F, 0x10F71, 0x1156D)),
    "names": (("name",), ("name_go",), (0x115F2,)),
    "sticks": (("sticks",), ("read",), ()),
    "round": (("sticks", "round"), ("read", "curve"), ()),
    "back_buttons": (("back",), ("macros",), (0x116A9, 0x1167C, 0x1167D, 0x10F6E, 0x1186E)),
    "switch_positions": (("positions",), (), ()),
    "turbo_off": (("turbo",), (), ()),
    "usb_keep": (("usb",), (), ()),
    "idle_minutes": (("idle",), (), ()),
    "lights": (("color", "li_generic", "li_xbox", "li_xbox2", "li_switch", "tb_generic", "tb_xbox", "tb_switch"),
               (), (0x1176B, 0x11042, 0x10F82, 0x112CC)),
    "ps4": (("addr", "rec_dev", "rec_hid", "report", "out", "get", "name"),
            VEC2[8:] + ("name_go",) + ("battery", "devid", "record"), (0x1167C, 0x1167D)),
}
NEEDS["low_battery"] = tuple(a + b for a, b in zip(NEEDS["lights"], ((), ("battery",), ())))
NEEDS["ps4"] = tuple(a + b + c for a, b, c in zip(NEEDS["ps4"], NEEDS["keep_pairings"], NEEDS["lights"]))
ROOTS = {"keep_pairings": ("swap_hook", "start_hook", "cap_changed", "choose_hook", "home_hook", "save_mode"),
         "names": ("name_hook",), "sticks": ("sticks_set",), "round": ("sticks_set", "round_hook"), "back_buttons": ("back_hook",),
         "idle_minutes": ("idle_set",), "lights": ("color_hook",), "low_battery": ("color_hook",),
         "ps4": ("own_addr", "rec_dev", "report_hook", "out_hook", "get_hook", "name_hook")}

OPTION_NAMES = {"names": "Bluetooth names", "round": "round sticks", "ps4": "PS4 mode", "xbox_rumble_fix": "Xbox-mode rumble fix", "keep_pairings": "one device per mode, mode buttons, reconnect",
                "sticks": "stick dead zone and full tilt", "back_buttons": "back buttons",
                "switch_positions": "Switch buttons by position", "turbo_off": "rapid-fire off", "usb_keep": "staying connected on USB",
                "idle_minutes": "idle power-off", "lights": "main light", "low_battery": "low-battery warning"}


RUMBLE_NEW = {"rumble1": "13f76600", "rumble2": "a58a"}
TURBO_NEW, POSITIONS_NEW = "0100", "82800100"       # never assign rapid-fire; keep A/B and X/Y as they are


class Build:
    """Where everything is in one firmware version."""
    def __init__(self, name, sites, funcs, tilt, gaps, missing=(), tested=True):
        self.name, self.sites, self.funcs, self.tilt = name, sites, funcs, tilt
        self.gaps = gaps
        self.extra = EXTRA_GAPS.get(name, [])
        self.missing, self.tested = tuple(missing), tested      # options that can't be offered


PLACES["Warrior Lite 1.71"]["sites"]["usb"] = (0x1000F70C, "63f7e704")      # found by usbfix.py, not by SIGS
PLACES["Warrior Lite 1.69"]["sites"]["usb"] = (0x1000FB0C, "63f7e704")
for _v, _latch, _release in (("1.71", 0x1001840A, 0x10018518), ("1.69", 0x10018650, 0x1001875E)):      # Home with a mode button
    PLACES["Warrior Lite " + _v]["sites"].update(latch=(_latch, "2390f654"), release=(_release, "6317b502"))
# Smaller unused gaps, each from the end of a function to the start of the next group (512-byte boundary)
EXTRA_GAPS = {"Warrior Lite 1.71": [(0x10012754, 172), (0x1001c964, 156), (0x100289cc, 52), (0x100401a8, 88), (0x1004a1b4, 76)],
               "Warrior Lite 1.69": [(0x10012b54, 172), (0x1001cbb8, 72), (0x100289d0, 48), (0x1002edc8, 56)]}
HOME_SIGS = {"latch": ("2390f654", "b7b2da09b70382f1"), "release": ("6317b502", "799e7e4618e0aba7")}      # bytes, hash of the 32 bytes around
KNOWN = {n: Build(n, p["sites"], p["funcs"], "percent" if p["funcs"]["round_sticks"] else "units", p["gaps"])
         for n, p in PLACES.items()}


def default_config():
    return copy.deepcopy(DEFAULTS)


def light(effect="static", colors=("ffffff",), speed=3):
    return {"effect": effect, "colors": list(colors), "speed": speed}


def _c_li_a4(n):
    n &= 0x3F
    return (0x4701 | (n & 0x1F) << 2 | (n >> 5) << 12).to_bytes(2, "little")


def _undo(code, build):
    c = bytearray(code)
    for a, h in list(build.sites.values()) + [(a, "00" * n) for a, n in build.gaps + build.extra + list(TABLES.values()) + OLD_SPACE]:
        b = bytes.fromhex(h)
        c[a - BASE:a - BASE + len(b)] = b
    return bytes(c)


def to_stock(code):
    """(stock code, changed?) from firmware built by this tool; other changes are left and then refused."""
    code = bytes(code)
    if fw.identify(code):
        return code, False
    for b in KNOWN.values():
        if len(code) >= max(a for a, _ in b.sites.values()) - BASE:
            c = _undo(code, b)
            if fw.identify(c) == b.name:
                return c, True
    return code, False


def has_our_code(code):
    """Firmware this tool changed, whatever version it was based on: the address table is filled in."""
    a = TABLES["VEC"][0] - BASE
    return all(BASE < int.from_bytes(code[a + k:a + k + 4], "little") < BASE + len(code) for k in (0, 4))


def find_build(code):
    """Build for this stock code: the known one, or for another version whatever the search finds."""
    name = fw.identify(code)
    if name in KNOWN:
        return KNOWN[name]
    code = bytes(code)
    f = locate.Finder(code)
    sites, funcs, good_vars, missing = {}, {}, set(), []
    for n in SIGS:
        o = f.find(SIGS[n])
        if o is None:
            continue
        if n in PLACES["Warrior Lite 1.71"]["funcs"]:
            funcs[n] = BASE + o
        else:
            size = len(PLACES["Warrior Lite 1.71"]["sites"][n][1]) // 2
            sites[n] = (BASE + o, code[o:o + size].hex())
    for n, (h, sig) in HOME_SIGS.items():
        b, o, hits = bytes.fromhex(h), code.find(bytes.fromhex(h)), []
        while o >= 0:
            if hashlib.sha256(code[max(0, o - 8):o + 24]).hexdigest()[:16] == sig:
                hits.append(o)
            o = code.find(b, o + 1)
        if len(hits) == 1:
            sites[n] = (BASE + hits[0], h)
    r = usbfix.find(code)
    if r:
        sites["usb"] = (r[0], r[1].hex())
    funcs.setdefault("round_sticks", None)
    if funcs["round_sticks"] is None:
        sites.pop("square", None)
    for n, (h, size) in RECORDS.items():
        hits = [o for o in range(0x50000, len(code) - size) if code[o] == 0x36
                and hashlib.sha256(code[o:o + size]).hexdigest()[:16] == h]
        if len(hits) == 1:
            funcs[n] = BASE + hits[0]
    h, n = COLOR_TABLE
    hits = [o for o in range(0x200, 0x4000) if hashlib.sha256(code[o:o + n]).hexdigest()[:16] == h]
    if len(hits) == 1:
        for name, d in (("tb_generic", 2), ("tb_xbox", 3), ("tb_switch", 7)):
            sites[name] = (BASE + hits[0] + d, code[hits[0] + d:hits[0] + d + 1].hex())
    offs = [o for o, _ in f.shape]
    at = {o: i for i, o in enumerate(offs)}
    for v, (sig, back) in VARIABLES.items():
        o = f.find([sig])
        if o is not None and locate.absolute(code, offs[at[o] - back], o) == v:
            good_vars.add(v)
    o = f.find([BATTERY[0]])
    if o is not None:
        funcs["battery"] = locate.absolute(code, offs[at[o] - BATTERY[1]], o)
    # the calls at these places must go where the search says the function is
    calls = {"swap": "bt_restart", "start": "host_check", "idle": "read", "sticks": "read", "rec_dev": "register",
             "rec_hid": "register"}
    for s, fn in calls.items():
        if s in sites and locate.jump_target(code, sites[s][0] - BASE) != funcs.get(fn, 0):
            del sites[s]
    for s, fn in (("mode", "save"), ("back", "macros"), ("round", "curve")):
        d = locate.call_target(code, sites[s][0] - BASE) if s in sites else None
        if d is None or funcs.get(fn) is None or funcs[fn] - d != _run(sites[s][0]):
            sites.pop(s, None)
    room = all(not any(code[a - BASE:a - BASE + n]) and len(code) >= a - BASE + n for a, n in TABLES.values())
    for opt, (ss, fs, vs) in NEEDS.items():
        own_code = opt not in ("xbox_rumble_fix", "switch_positions", "turbo_off", "usb_keep")
        if any(s not in sites for s in ss) or any(funcs.get(x) is None for x in fs) or any(v not in good_vars for v in vs) \
                or own_code and not room:
            missing.append(opt)
    return Build("untested version", sites, funcs, "percent" if funcs["round_sticks"] else "units", link.free_gaps(code), missing, False)


def _run(a):
    """Run address of a place: three parts of the firmware are copied to RAM."""
    o = a - BASE
    return 0x14400 + o - 0x200 if 0x200 <= o < 0x3E00 else 0x50000 + o - 0x3E00 if 0x3E00 <= o < 0x7E00 else 0x54000 + o - 0x7E00 if 0x7E00 <= o < 0xA600 else a


def _config_block(cfg, tilt):
    b = bytearray(16)
    mins = cfg["idle_minutes"]
    ticks = 60000 if mins == "stock" else 0xFFFFFFFF if int(mins) == 0 else int(mins) * 12000
    b[0:4] = ticks.to_bytes(4, "little")
    try:
        b[4], b[5] = DEAD_ZONES[str(cfg["dead_zone"])], FULL_TILT[tilt][str(cfg["full_tilt"])]
    except KeyError as e:
        raise FirmwareError(f"unknown stick setting {e}") from None
    names = {k: (byte, bit) for k, _, byte, bit in BACK_TARGETS}
    for k, v in enumerate(cfg["back_buttons"]):
        if v == "stock":
            continue
        if v != "none" and v not in names:
            raise FirmwareError(f"back button M{k + 1}: unknown button '{v}'")
        b[6] |= 1 << k
        if v != "none":
            byte, bit = names[v]
            b[8 + 3 * k + byte] |= bit
    pct = int(cfg["brightness"])
    if not 1 <= pct <= 50:
        raise FirmwareError("light brightness must be 1-50 %")
    b[7] = (pct * 256 + 50) // 100
    return bytes(b)


def config2(cfg, build):
    b = bytearray(16)
    keys = {k: (byte, bit) for k, _, byte, bit in BACK_TARGETS if k in MODE_KEYS}
    used = [k for k in cfg["mode_buttons"].values() if k]
    if any(k not in keys for k in used):
        raise FirmwareError("mode buttons can be A, B, X, Y, L, R or the D-pad")
    if len(set(used)) != len(used):
        raise FirmwareError("two modes have the same button")
    if cfg["sync_alone"] not in (None,) + MODE_SLOTS or cfg["reconnect"] not in RECONNECT:
        raise FirmwareError("unknown mode or reconnect setting")
    if not used and not cfg["sync_alone"]:
        raise FirmwareError("every mode is off: leave at least one mode button, or a mode for sync alone")
    for i, slot in enumerate(MODE_SLOTS):
        if cfg["mode_buttons"].get(slot):
            b[2 * i:2 * i + 2] = bytes(keys[cfg["mode_buttons"][slot]])
    b[8] = MODE_SLOTS.index(cfg["sync_alone"]) if cfg["sync_alone"] else 0xFF
    b[9] = OURS | RECONNECT[cfg["reconnect"]] | (4 if cfg["ps4"] else 0) | (8 if cfg["ps4_lightbar"] else 0) \
        | {"round": 16, "gate": 48}.get(cfg["stick_shape"], 0) | (64 if cfg["low_battery"] else 0)
    try:
        b[10], b[11] = ROUND_DEAD[str(cfg["dead_zone"])], ROUND_FULL[str(cfg["full_tilt"])]
    except KeyError as e:
        raise FirmwareError(f"unknown stick setting {e}") from None
    if cfg["stick_shape"] not in ("round", "gate", "stock"):
        raise FirmwareError("stick shape must be round, gate or stock")
    b[12:16] = ((build and build.funcs.get("battery")) or 0).to_bytes(4, "little")
    return bytes(b)


def name_block(cfg):
    """Names of Generic, Xbox, the fourth mode and Switch, 32 bytes each; empty = stock."""
    out = b""
    for k in ("generic", "xbox", "ps4" if cfg["ps4"] else "xbox2", "switch"):
        n = cfg["names"][k] if cfg["names"]["on"][k] else PS4_NAME if k == "ps4" else ""
        if cfg["names"]["on"][k] and (not 1 <= len(n) <= NAME_MAX or any(not 32 <= ord(c) < 127 for c in n)):
            raise FirmwareError(f"Bluetooth names need 1 to {NAME_MAX} plain letters, digits or signs")
        out += n.encode("ascii").ljust(32, b"\0")
    return out


def light_block(cfg):
    """The 4 light entries (struct fx in asm/lite/lite.c)."""
    out = b""
    for name in LIGHT_SLOTS:
        x = cfg["lights"].get(name)
        if not x and not cfg.get("ps4") and not cfg.get("low_battery"):
            out += bytes(16)
            continue
        if not x:                           # PS4 mode and the battery warning need the hook in every mode: look like stock. 0 colours marks it
            v = min(255, round(12 * 256 / ((int(cfg["brightness"]) * 256 + 50) // 100)))
            out += bytes(4) + bytes(v * (c > 0) for c in bytes.fromhex(STOCK_COLORS[name])) + bytes(9)
            continue
        try:
            effect, n = EFFECTS.index(x["effect"]), len(x["colors"])
            rgb = [bytes.fromhex(c.lstrip("#")) for c in x["colors"]]
            secs = ROUND[x["effect"]][int(x["speed"]) - 1]
        except (ValueError, KeyError, IndexError, TypeError):
            raise FirmwareError(f"light for {name}: unknown effect, speed or colour") from None
        if not 1 <= n <= 4 or any(len(c) != 3 for c in rgb) or not 1 <= int(x["speed"]) <= 5:
            raise FirmwareError(f"light for {name}: needs 1-4 colours and a speed from 1 to 5")
        out += bytes([effect, n]) + round(65536 / (secs * 200)).to_bytes(2, "little") + b"".join(rgb).ljust(12, b"\0")
    return out


def normalize(cfg):
    """Settings with every key present; settings saved by 2.1 (one colour per mode) are converted."""
    full = default_config()
    cfg = copy.deepcopy(dict(cfg))
    for name, c in (cfg.pop("colors", None) or {}).items():
        if c and name in LIGHT_SLOTS:
            cfg.setdefault("lights", {})[name] = light("static", [c.lstrip("#")])
    lights = cfg.pop("lights", None) or {}
    names = dict(cfg.pop("names", None) or {})
    on = names.pop("on", None) or {}
    if "enabled" in names:                  # 2.3.0: one switch for Generic and both Xbox profiles
        on = dict.fromkeys(("generic", "xbox", "xbox2"), bool(names["enabled"]))
    full["names"]["on"].update({a: bool(b) for a, b in on.items() if a in full["names"]["on"]})
    full["names"].update({a: b for a, b in names.items() if a in full["names"]})
    full["mode_buttons"].update({a: b for a, b in (cfg.pop("mode_buttons", None) or {}).items() if a in MODE_SLOTS})
    full.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    full["lights"].update({k: v for k, v in lights.items() if k in LIGHT_SLOTS})
    return full


def version_number(cfg):
    major, minor = features.parse_version(str(cfg["version"]))
    return major * 100 + minor


def check(cfg):
    """Raise FirmwareError if a setting has a value that can't be built."""
    cfg = normalize(cfg)
    version_number(cfg)
    _config_block(cfg, "percent")
    config2(cfg, None)
    name_block(cfg)
    light_block(cfg)


def wanted(cfg):
    """Names (NEEDS) of the options that these settings turn on."""
    cfg = normalize(cfg)
    return [k for k, on in (
        ("xbox_rumble_fix", cfg["xbox_rumble_fix"]), ("keep_pairings", cfg["keep_pairings"]),
        ("names", any(cfg["names"]["on"][k] for k in ("generic", "xbox", "ps4" if cfg["ps4"] else "xbox2", "switch"))), ("round", cfg["stick_shape"] != "stock"), ("ps4", cfg["ps4"]),
        ("sticks", str(cfg["dead_zone"]) != "stock" or str(cfg["full_tilt"]) != "stock"),
        ("back_buttons", any(v != "stock" for v in cfg["back_buttons"])), ("switch_positions", cfg["switch_positions"]),
        ("turbo_off", cfg["turbo_off"]), ("usb_keep", cfg["usb_keep"]), ("idle_minutes", cfg["idle_minutes"] != "stock"),
        ("lights", any(cfg["lights"].values())), ("low_battery", cfg["low_battery"])) if on]


def without(cfg, options):
    """The settings with these options (NEEDS names) back at stock."""
    cfg, d = normalize(cfg), default_config()
    for o in options:
        if o == "sticks":
            cfg["dead_zone"] = cfg["full_tilt"] = "stock"
        elif o == "round":
            cfg["stick_shape"] = "stock"
        elif o == "names":
            cfg["names"]["on"] = dict.fromkeys(cfg["names"]["on"], False)
        elif o == "ps4":
            cfg["ps4"] = False
        elif o in ("xbox_rumble_fix", "keep_pairings"):
            cfg[o] = False
        else:
            cfg[o] = d[o]
    return cfg


def _jump_auipc(pc, to):
    """auipc t1 / jr: a jump from the part that runs in RAM to flash."""
    d = to - pc & 0xFFFFFFFF
    hi = d + 0x800 >> 12 & 0xFFFFF
    return (hi << 12 | 6 << 7 | 0x17).to_bytes(4, "little") + ((d - (hi << 12) & 0xFFF) << 20 | 6 << 15 | 0x67).to_bytes(4, "little")


def _ps4_devid(code, at):
    """The firmware's own device ID record with the PS4 controller's numbers."""
    b = bytes(code[at - BASE:at - BASE + RECORDS["devid"][1]])
    for old, new in ((b"\x02\x01\x09\x19\x49", b"\x02\x01\x09\x05\x4c"), (b"\x02\x02\x09\x04\x02", b"\x02\x02\x09\x05\xc4"),
                     (b"\x02\x03\x09\x01\x1b", b"\x02\x03\x09\x01\x00")):
        if b.count(old) != 1:
            raise FirmwareError("PS4 mode: unexpected device ID record")
        b = b.replace(old, new)
    return b


def apply(code, cfg, log=print, build=None):
    """(patched code, list of (address, size, what))."""
    cfg = normalize(cfg)
    build = build or find_build(code)
    on = wanted(cfg)
    if "ps4" in on and "keep_pairings" not in on:
        raise FirmwareError("PS4 mode needs \"Remember one device per mode\"")
    bad = [OPTION_NAMES[o] for o in on if o in build.missing]
    if bad:
        raise FirmwareError("not available for this firmware version: " + ", ".join(bad))
    if not build.tested and has_our_code(code):
        raise FirmwareError("this firmware already has changes from this tool; open your original backup")
    S, V = build.sites, build.funcs
    c, changes = bytearray(code), []

    def put(site, new, what):
        a, old = site[0], bytes.fromhex(site[1])
        new = bytes.fromhex(new) if isinstance(new, str) else bytes(new)
        o = a - BASE
        if bytes(c[o:o + len(old)]) != old or len(new) != len(old):
            raise FirmwareError(f"{what}: firmware at {a:#x} is not {build.name}")
        c[o:o + len(new)] = new
        changes.append((a, len(new), what))

    if "xbox_rumble_fix" in on:
        for n, new in RUMBLE_NEW.items():
            put(S[n], new, "Xbox-mode rumble: accept the standard motor bits")
    roots = [r for o in on for r in ROOTS.get(o, ())]
    if "ps4" in on and "color_hook" not in roots:
        roots.append("color_hook")
    H = {}
    if roots:
        data = {}
        if "ps4" in on:
            data = {"our_devid": _ps4_devid(code, V["devid"]), "our_record": features.ds4_hid_record().rstrip(b"\0") + b"\0"}
        easy_home = ["latch_hook", "release_hook"] if "keep_pairings" in on and "latch" in S and "release" in S else []
        place = lambda extra: link.link(dict.fromkeys(roots + extra), build.gaps + build.extra, TABLES, data)
        try:
            pieces, H = place(easy_home)
        except FirmwareError:                       # no room: then hold the mode button until Home is let go, as before 2.6
            if not easy_home:
                raise
            easy_home = []
            pieces, H = place(easy_home)
        for a, b in pieces:
            put((a, "00" * len(b)), b, "added routines (asm/lite)")
        table = lambda n, b, what: put((TABLES[n][0], "00" * TABLES[n][1]), b, "added routines: " + what)
        table("CFG", _config_block(cfg, build.tilt), "settings")
        table("CFG2", config2(cfg, build), "modes, reconnect, sticks")
        table("NAMES", name_block(cfg)[:96], "Bluetooth names")
        table("NAME_SW", name_block(cfg)[96:], "Bluetooth names")
        table("FX", light_block(cfg), "lights")
        o = S["cap"][0] - BASE if "cap" in S else None      # li a4,-1 / lui a5 / sb a4: which variable it clears
        var = locate.absolute(code, o + 2, o + 4) if o is not None else 0
        vec = [V.get(k) or 0 for k in ("read", "save", "flush", "own_addr", "macros", "bt_restart", "host_check")]
        vec += [S["cap"][0] + 8 if "cap" in S else 0, var, S["color"][0] + 4 if "color" in S else 0]
        words = lambda v: b"".join(x.to_bytes(4, "little") for x in v)
        table("VEC", words(vec), "firmware addresses")
        table("VEC2", words([_run(V.get(k) or BASE) for k in VEC2] + [H.get("our_devid", 0), H.get("our_record", 0)]
              + ([S["latch"][0] + 4, S["release"][0] + 4, S["release"][0] + 0x2E] if "latch" in S and "release" in S else [0] * 3)),
              "firmware addresses")
    if "keep_pairings" in on:
        a = S["cap"][0]
        put(S["swap"], _jal(1, S["swap"][0], H["swap_hook"]), "pairings: swap at a mode change")
        put(S["start"], _jal(1, S["start"][0], H["start_hook"]), "pairings: check at every start")
        put(S["cap"], _jal(0, a, H["cap_changed"]) + _jal(0, a + 4, H["cap_same"]), "pairings: Capture reconnects")
        put(S["beq"], _beq(14, 15, S["beq"][0], a + 4), "pairings: same check when the mode did not change")
        put(S["choose"], _jal(0, S["choose"][0], H["choose_hook"]) + b"\x01\0", "mode buttons with sync")
        put(S["alone"], _jal(0, S["alone"][0], H["alone_hook"]) + b"\x01\0" * 2, "mode for sync alone")
        put(S["home"], _jal(0, S["home"][0], H["home_hook"]), "reconnect with Home and a mode button")
        if easy_home:
            put(S["latch"], _jal(0, S["latch"][0], H["latch_hook"]), "Home: remember the mode button while Home is down")
            put(S["release"], _jal(0, S["release"][0], H["release_hook"]), "Home: also while already reconnecting")
        put(S["mode"], _call_auipc(_run(S["mode"][0]), H["save_mode"]), "pairings: save mode and Xbox profile once connected")
    if "idle_minutes" in on:
        put(S["idle"], _jal(1, S["idle"][0], H["idle_set"]), "idle power-off time")
    if "names" in on or "ps4" in on:
        put(S["name"], _jal(0, S["name"][0], H["name_hook"]) + b"\x01\0", "Bluetooth names")
    if "round" in on:
        put(S["round"], _call_auipc(_run(S["round"][0]), H["round_hook"]), "round sticks")
        if "square" in S:
            put(S["square"], "8280", "round sticks: do not stretch the circle to a square")
    if "sticks" in on or "round" in on:
        put(S["sticks"], _jal(1, S["sticks"][0], H["sticks_set"]), "stick dead zone and full tilt")
    if "back_buttons" in on:
        put(S["back"], _call_auipc(_run(S["back"][0]), H["back_hook"]), "back buttons set in the app")
    if "usb_keep" in on:
        r = usbfix.find(code)
        if r is None:
            raise FirmwareError("the USB restart did not behave as expected in the trial run")
        put(S["usb"], r[2], "USB: stay connected when no program reads the controller")
    if "turbo_off" in on:
        put(S["turbo"], TURBO_NEW, "rapid-fire off")
    if "switch_positions" in on:
        put(S["positions"], POSITIONS_NEW, "Switch mode: buttons by position")
    if "ps4" in on:
        put(S["addr"], _jal(0, S["addr"][0], H["own_addr"]), "PS4 mode: its own Bluetooth address")
        put(S["rec_dev"], _jal(1, S["rec_dev"][0], H["rec_dev"]), "PS4 mode: device ID 054C:05C4")
        put(S["rec_hid"], _jal(1, S["rec_hid"][0], H["rec_hid"]), "PS4 mode: Bluetooth HID record")
        put(S["report"], _jump_auipc(_run(S["report"][0]), H["report_hook"]), "PS4 mode: report builder")
        put(S["out"], _jump_auipc(_run(S["out"][0]), H["out_hook"]), "PS4 mode: rumble and light bar")
        put(S["get"], _jal(0, S["get"][0], H["get_hook"]), "PS4 mode: calibration replies")
    if "lights" in on or "ps4" in on or "low_battery" in on:
        put(S["color"], _jal(0, S["color"][0], H["color_hook"]), "main light: colours and effects")
        for i, name in enumerate(LIGHT_SLOTS):
            if cfg["lights"][name] or cfg["ps4"] or cfg["low_battery"]:
                if "tb_" + name in S:
                    put(S["tb_" + name], bytes([0xF8 + i]), f"main light: {name}")
                put(S["li_" + name], _c_li_a4(0xF8 + i), f"main light: {name} (USB or second profile)")
    return bytes(c), changes


def read_settings(code):
    """The settings of a build made by this tool (stock firmware gives everything off)."""
    c = default_config()
    c = without(c, NEEDS)
    stock, changed = to_stock(code)
    if not changed:
        return c
    b0 = KNOWN[fw.identify(stock)]
    at = lambda a, n: bytes(code[a - BASE:a - BASE + n])
    ch = lambda s: at(b0.sites[s][0], len(b0.sites[s][1]) // 2) != bytes.fromhex(b0.sites[s][1])
    c["xbox_rumble_fix"], c["keep_pairings"] = ch("rumble1"), ch("start")
    c["usb_keep"] = ch("usb")
    c["turbo_off"], c["switch_positions"] = ch("turbo"), ch("positions")
    b, b2 = at(TABLES["CFG"][0], 16), at(TABLES["CFG2"][0], 16)
    if b2[9] & OURS:                        # 2.3 and later
        keys = {(byte, bit): k for k, _, byte, bit in BACK_TARGETS if k in MODE_KEYS}
        for i, slot in enumerate(MODE_SLOTS):
            c["mode_buttons"][slot] = keys.get((b2[2 * i], b2[2 * i + 1]))
        c["sync_alone"] = MODE_SLOTS[b2[8]] if b2[8] < 4 else None
        c["reconnect"] = next(k for k, v in RECONNECT.items() if v == b2[9] & 3)
        c["ps4"], c["ps4_lightbar"] = bool(b2[9] & 4), bool(b2[9] & 8)
        spots = {k: TABLES["NAMES"][0] + 32 * i for i, k in enumerate(("generic", "xbox", "ps4" if c["ps4"] else "xbox2"))}
        if ch("name"):
            for k, a in {**spots, "switch": TABLES["NAME_SW"][0]}.items():
                n = at(a, 32).split(b"\0")[0].decode("ascii", "replace")
                if n and n.isprintable() and "\ufffd" not in n and (k, n) != ("ps4", PS4_NAME):
                    c["names"][k], c["names"]["on"][k] = n, True
            if c["ps4"]:                    # not stored in such a build: as the first Xbox profile
                c["names"]["on"]["xbox2"] = c["names"]["on"]["xbox"]
        c["low_battery"] = bool(b2[9] & 64)
        if b2[9] & 16:
            c["stick_shape"] = "gate" if b2[9] & 32 else "round"
            c["dead_zone"] = next((k for k, v in ROUND_DEAD.items() if v == b2[10]), "stock")
            c["full_tilt"] = next((k for k, v in ROUND_FULL.items() if v == b2[11]), "stock")
    else:                                   # made by 2.1 or 2.2
        c["reconnect"], c["mode_buttons"]["switch"] = "capture", None
    if ch("idle"):
        t = int.from_bytes(b[0:4], "little")
        c["idle_minutes"] = 0 if t == 0xFFFFFFFF else t // 12000
    if ch("sticks") and c["stick_shape"] == "stock":
        c["dead_zone"] = next((k for k, v in DEAD_ZONES.items() if v == b[4]), "stock")
        c["full_tilt"] = next((k for k, v in FULL_TILT[b0.tilt].items() if v == b[5]), "stock")
    if ch("back"):
        for k in range(2):
            if b[6] >> k & 1:
                m = b[8 + 3 * k:11 + 3 * k]
                c["back_buttons"][k] = next((n for n, _, byte, bit in BACK_TARGETS if m[byte] & bit), "none")
    if ch("color"):
        c["brightness"] = min(BRIGHTNESS, key=lambda p: abs((p * 256 + 50) // 100 - b[7]))
        for i, name in enumerate(LIGHT_SLOTS):
            x = at(TABLES["FX"][0] + 16 * i, 16)
            if ch("li_" + name) and x[0] < len(EFFECTS) and 1 <= x[1] <= 4:
                effect, step = EFFECTS[x[0]], int.from_bytes(x[2:4], "little")
                speed = min(range(1, 6), key=lambda s: abs(round(65536 / (ROUND[effect][s - 1] * 200)) - step))
                if effect == "static":
                    speed = 3
                c["lights"][name] = light(effect, [x[4 + 3 * k:7 + 3 * k].hex() for k in range(x[1])], speed)
    return c


# ---------------------------------------------------------------- preview: same arithmetic as asm/lite/lite.c
def _noise(k):
    k = (k * 40503 + 12345) & 0xFFFFFFFF
    k ^= k >> 7
    return ((k * 2654435) & 0xFFFFFFFF) >> 11 & 0xFF


def light_at(entry, frame, bright=256):
    """(r, g, b) the firmware shows `frame` 5 ms ticks in, for one light() entry. bright: 0-256."""
    cfg = default_config()
    cfg["lights"]["generic"] = entry
    x = light_block(cfg)[:16]
    effect, n, step = EFFECTS[x[0]], x[1], int.from_bytes(x[2:4], "little")
    col = [x[4 + 3 * k:7 + 3 * k] for k in range(4)]
    p = (frame & 0xFFFF) * step
    x, level, i, j, mix = p & 0xFFFF, 255, 0, 0, 0
    if effect == "breathe":
        v = x >> 7 if x < 0x8000 else (0xFFFF - x) >> 7
        level = 6 + (v * v * 249 >> 16)
    elif effect == "strobe":
        level = 255 if x < 0x4000 else 0
    elif effect == "heartbeat":
        v = x - 0x3000 if x >= 0x3000 else x
        level = max(10, 255 - v // 50 if v < 0x3000 else 10)
    elif effect == "candle":
        k, m = p >> 16, x >> 8
        level = 90 + ((_noise(k) * (256 - m) + _noise(k + 1) * m) * 165 >> 16)
    elif effect in ("cycle", "fade"):
        x *= n
        i = x >> 16
        j = 0 if i + 1 == n else i + 1
        mix = x >> 8 & 0xFF if effect == "fade" else 0
    level *= bright
    if effect == "rainbow":
        out = []
        for b in range(3):
            h = ((x * 6 >> 8) + 512 * (2 - b)) % 1536
            v = h if h < 256 else 255 if h < 768 else 1023 - h if h < 1024 else 0
            out.append((v * level + 65279) >> 16)
        return tuple(out)
    return tuple((((col[i][b] * (256 - mix) + col[j][b] * mix) >> 8) * level + 65279) >> 16 for b in range(3))


def is_lite(pkg_or_model):
    return bytes(getattr(pkg_or_model, "model_id", pkg_or_model)) == MODEL_LITE
