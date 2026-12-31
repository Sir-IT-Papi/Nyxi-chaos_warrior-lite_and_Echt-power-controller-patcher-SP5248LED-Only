"""Python copy of the ES01 light effects in asm/es01/es01.c, integer for integer: live preview and tests."""
from . import features as F

WHITE = (255, 255, 255)
NAMES = F.FX_EFFECTS            # same names and order as the Chaos effects


def noise(k):
    k = (k * 40503 + 12345) & 0xFFFFFFFF
    k ^= k >> 7
    return (k * 2654435 & 0xFFFFFFFF) >> 11 & 0xFF


def put(a, b, f):
    return [(a[j] * (256 - f) + b[j] * f) >> 8 & 255 for j in range(3)]


def level(o, lv):
    return [v * lv // 255 & 255 for v in o]


def hue(h, rgb_order=False):
    c = []
    for j in range(3):
        x = (h + 1536 * 2 - 512 * j) % 1536
        c.append(255 if x < 256 or x >= 1280 else 511 - x if x < 512 else 0 if x < 1024 else x - 1024)
    return [c[0], c[1], c[2]] if rgb_order else [c[1], c[0], c[2]]


def _hues(e, led, t, P, fade, order):
    s, f, k = t // P, t % P * 256 // P, led * 977
    if e == "puke":
        return hue((noise(s + k) * 6 * (256 - f) + noise(s + 1 + k) * 6 * f) >> 8, order)
    return put(hue(noise(s + k) * 6, order), hue(noise(s + 1 + k) * 6, order), (f - 128) * 2 if fade and f >= 128 else 0)


def _wave(e, led, t, P):
    ph = t % P
    f = ph * 256 // P
    if e == "breathe":
        x = f * 2 if f < 128 else (255 - f) * 2
        return x * x // 254
    if e == "strobe":
        return 255 if ph < P // 5 else 0
    if e == "heartbeat":
        d = f & 63
        peak = (d if d < 24 else 48 - d) * 8 if f < 128 and d < 48 else 0
        return 40 + (peak if f < 64 else peak * 3 // 4)
    if e == "comet":
        b = (f * 3 + 768 - 256 * (led % 3)) % 768
        return 255 - b // 2 if b < 512 else b - 512
    if e == "fire":
        s, g, k = ph * 8 // P + t // P * 8, ph * 8 % P * 256 // P, led * 977
        return 70 + ((noise(s + k) * (256 - g) + noise(s + 1 + k) * g) * 185 >> 16)
    return 255


def frame(p, t, bright=255, rgb_order=False):
    """18 bytes as sent. p: {"effect": name, "count", "smooth", "period", "c": [4][6] of 3 bytes as sent}"""
    e, P, out = p["effect"], p["period"], []
    s, f0 = t // P, t % P * 256 // P
    f0 = (f0 - 128) * 2 if p["smooth"] and f0 >= 128 else 0
    for led in range(6):
        if e in ("puke", "confetti"):
            o = _hues(e, led, t, P, p["smooth"], rgb_order)
        elif e in ("rainbow", "rainbow_spin"):
            o = hue(t % P * 1536 // P + (512 * (led % 3) if e == "rainbow_spin" else 0), rgb_order)
        else:
            a = b = p["c"][0][led]
            f = f0
            if e == "cycle":
                a, b = p["c"][s % p["count"]][led], p["c"][(s + 1) % p["count"]][led]
            elif e == "spin":
                r = 0 if led < 3 else 3
                a, b = p["c"][0][r + (led + s) % 3], p["c"][0][r + (led + s + 1) % 3]
            elif e == "twinkle":
                age = t % P - noise(s + led * 977) * (P - 120) // 256
                b, f = WHITE, (120 - age) * 2 if 0 <= age < 120 else 0
            o = level(put(a, b, f), _wave(e, led, t, P))
        out += level(o, bright)
    return out


def blink(style, t):
    n = style & 15
    if not style:
        return 255
    if not style & 0x80:
        return 0 if t >> n & 1 else 255
    t = t >> n & 511
    return t if t < 256 else 511 - t
