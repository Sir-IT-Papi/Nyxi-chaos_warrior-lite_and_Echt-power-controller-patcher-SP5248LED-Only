"""Chaos / ECHTPower firmware versions nobody has tested: which options can be built on them?

The firmware is brought as close to ECHTPower 1.05 as the known conversion allows (convert.py) and compared
with it block by block (chaos_blocks.py holds hashes, no vendor code). An option is offered only if every
block it changes, and every firmware function its added code calls, is identical to 1.05."""
import copy
import hashlib

from . import convert, features as F
from .chaos_blocks import HASHES, SIZE

BASE = 0x10000000
BLOCK = 256
VREC = F.VREC_ADDR - BASE

# option: (name for people, settings that turn it on)
_ON = ["ff0000"] * 4
OPTIONS = {
    "switch_fixes": ("Switch-mode fixes", {"_stock_switch": False}),
    "power_on": ("mode buttons", {"power_on": {"none": "xbox", "buttons": {"y": "switch", "x": "generic"}}}),
    "battery_meter": ("battery level on the player lights", {"battery_meter": True}),
    "names": ("Bluetooth names", {"names": {"on": {"generic": True, "xbox": True, "switch": True, "ps4": False}, "xbox": "A",
                                             "generic": "B", "switch": "C", "ps4": "D"}}),
    "charger_nyxi": ("NYXI charger setting", {"charger_nyxi": True}),
    "turbo_off": ("rapid-fire off", {"turbo_off": True}),
    "usb_keep": ("staying connected on USB", {"usb_keep": True}),
    "xbox_rumble_fix": ("Xbox-mode rumble fix", {"xbox_rumble_fix": True}),
    "motion_fast": ("faster motion sensor", {"motion_fast": True}),
    "idle_off": ("idle power-off", {"idle_off": "30"}),
    "palette": ("preset colours", {"palette": ["010203"] * 8}),
    "ring_profiles": ("ring colours per mode", {"ring_profiles": {"enabled": True, "generic": _ON, "xbox": _ON, "switch": _ON,
                                                                 "pairing_blink": "pulse", "reconnect_blink": "slow",
                                                                 "while_connected": False, "on_usb": False}}),
    "preset_leds": ("custom presets and effects", {"preset_leds": dict(F.preset_defaults(), enabled=[True] * 8,
                                                                       effect=["puke"] * 8)}),
    "ds4": ("PS4 controller mode", {"ds4": True}),
    "low_battery": ("low-battery warning", {"low_battery": True}),
    "mode_switch": ("switching modes without pairing", {"mode_switch": True, "home_switch": False}),
    "home_switch": ("Home with a mode button", {"mode_switch": True, "home_switch": True}),
    "profiles": ("D-pad profiles", {"mode_switch": True, "profiles": True}),
    "stick_shape": ("round sticks, dead zone and full tilt", {"stick_shape": "round"}),
    "back_buttons": ("back buttons", {"back_buttons": ["a"] * 4}),
}


def _off(target="chaos"):
    c = F.default_config(target)
    c.update(power_on=copy.deepcopy(F.STOCK_POWER_ON), battery_meter=False, charger_nyxi=False, turbo_off=False, usb_keep=False,
             xbox_rumble_fix=False, motion_fast=False, ds4=False, low_battery=False, mode_switch=False, home_switch=False,
             profiles=False,
             back_buttons=["stock"] * 4, idle_off="stock", palette=list(F.PALETTE_STOCK), preset_leds=F.preset_defaults())
    c["ring_profiles"]["enabled"] = False
    c["names"]["on"] = dict.fromkeys(c["names"]["on"], False)
    c["stick_shape"] = "stock"
    c["_stock_switch"] = True
    return c


def _different(code):
    """Set of block numbers that are not as in 1.05."""
    c = bytearray(code[:SIZE].ljust(SIZE, b"\xff"))
    c[VREC:VREC + 6] = bytes(6)
    return {i for i in range(SIZE // BLOCK)
            if hashlib.sha256(bytes(c[i * BLOCK:(i + 1) * BLOCK])).hexdigest()[:8] != HASHES[8 * i:8 * i + 8]}


def _flash_offset(a):
    if BASE <= a < BASE + SIZE:
        return a - BASE
    for lo, hi, r in convert.RAM:
        if r <= a < r + hi - lo:
            return a - r + lo
    return None


def _calls(code, a, n):
    """Flash offsets that the patched bytes at a..a+n jump to or load as an address."""
    out, high, o, end = set(), {}, a - BASE, a - BASE + n
    while o + 2 <= end:
        size = 4 if code[o] & 3 == 3 else 2
        w = int.from_bytes(code[o:o + size], "little")
        pc, rd, rs = convert._run(o), w >> 7 & 31, w >> 15 & 31
        t = convert._target(w, size, pc)
        if size == 4 and w & 0x7F == 0x17:
            high[rd] = pc + convert._sx(w >> 12, 20) * 4096
        elif size == 4 and w & 0x7F == 0x37:
            high[rd] = w >> 12 << 12
        elif size == 4 and w & 0x7F in (0x13, 0x67, 0x03) and rs in high:
            t = high[rs] + convert._sx(w >> 20, 12)
        if t is not None:
            x = _flash_offset(t & 0xFFFFFFFF)
            if x is not None:
                out.add(x)
        o += size
    return out


def examine(code):
    """(code to build from, [options that can't be offered], share of the firmware that equals 1.05), or None if
    this is too different to work with."""
    best = None
    for c in (bytes(code), convert.chaos_100_to_105(code)):
        if c is None or len(c) != SIZE:
            continue
        d = _different(c)
        if best is None or len(d) < len(best[1]):
            best = (c, d)
    if best is None or len(best[1]) > SIZE // BLOCK // 5:
        return None
    base, diff = bytearray(best[0]), best[1]
    base[VREC:VREC + 6] = bytes.fromhex("1017200e0105")         # replaced by every build
    base = bytes(base)
    missing = []
    for key, (_, on) in OPTIONS.items():
        cfg = _off()
        cfg.update(copy.deepcopy(on))
        try:
            new, _, _, changes = F.apply(base, cfg, lambda *a: None)
        except F.FirmwareError:
            missing.append(key)
            continue
        used = set()
        for a, n, _ in changes:
            used.update(range((a - BASE) // BLOCK, (a - BASE + n - 1) // BLOCK + 1))
            for t in _calls(new, a, n):
                used.update((t // BLOCK, min(t // BLOCK + 1, SIZE // BLOCK - 1)))
        used.discard(VREC // BLOCK) if VREC // BLOCK not in diff else None
        if used & diff:
            missing.append(key)
    return base, missing, 1 - len(diff) / (SIZE // BLOCK)


def without(cfg, options):
    """The settings with these options at stock."""
    cfg, off = copy.deepcopy(cfg), _off(cfg["target"])
    for o in options:
        if o == "switch_fixes":
            cfg["_stock_switch"] = True
        else:
            cfg[o] = off[o]
    if "mode_switch" in options:
        cfg["profiles"] = False
    return cfg


def names(options):
    return [OPTIONS[o][0] for o in options]
