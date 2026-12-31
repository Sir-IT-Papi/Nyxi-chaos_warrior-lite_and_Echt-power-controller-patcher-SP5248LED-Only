"""A small linker: puts our own functions (lite_code.py) into free space of a firmware image."""
import random

from . import lite_code
from .fw import FirmwareError

BASE = 0x10000000


def free_gaps(code):
    """[(address, size)] of unused space in a stock firmware: 200 or more zero bytes from the end of a function
    or table up to a 512-byte boundary (the linker of the vendor's tools pads each group of functions this way), and
    the space between the start-up code and the first group."""
    out, o, end = [(BASE + 0x50, 0x1A8)] if not any(code[0x48:0x200]) else [], 0x200, min(len(code), 0x4B000)
    while o < end:
        o = code.find(bytes(200), o, end)
        if o < 0:
            break
        e = o
        while e < end and not code[e]:
            e += 1
        stop = e & ~0x1FF if e % 0x200 < 0x40 else e + 8 & ~0x1FF if e % 0x200 > 0x1F0 else 0
        stop = min(stop, e & ~3)
        start = o + 7 & ~3                              # the last instruction may end in zero bytes
        if o >= 0xA600 and stop - start >= 160:
            out.append((BASE + start, stop - start))
        o = e
    return out


def needed(roots, lib=lite_code):
    """Sections that these symbols need, directly or through others."""
    SECTIONS, SYMBOLS = lib.SECTIONS, lib.SYMBOLS
    todo, got = [SYMBOLS[r][0] for r in roots], []
    while todo:
        s = todo.pop()
        if s in got:
            continue
        got.append(s)
        for _, kind, sym, _ in SECTIONS[s][2]:
            if kind != "L":
                t = SYMBOLS[sym][0] if sym in SYMBOLS else sym
                if t in SECTIONS:
                    todo.append(t)
    return got


def _signed(v, bits):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


def _place(items, space):
    at = {}
    for size, align, name in items:
        fit = [((p[1] - ((p[0] + align - 1) & -align)) - size, i) for i, p in enumerate(space)]
        fit = [f for f in fit if f[0] >= 0]
        if not fit:
            return None
        p = space[min(fit)[1]]
        at[name] = (p[0] + align - 1) & -align
        p[0] = at[name] + size
    return at


def link(roots, gaps, tables, data=(), lib=lite_code):
    """Place what `roots` need into `gaps`. tables: {symbol: fixed address} (left out of the gaps); data: {name: bytes}
    to place as well. Returns ([(address, bytes)], {symbol or data name: address})."""
    SECTIONS, SYMBOLS = lib.SECTIONS, lib.SYMBOLS
    data = dict(data)
    items = [(len(SECTIONS[s][1]) // 2, SECTIONS[s][0], s) for s in needed(roots, lib)] + [(len(b), 4, n) for n, b in data.items()]
    space = []                                          # free pieces: [start, end]
    for a, n in gaps:
        pieces = [[a, a + n]]
        for t, size in tables.values():
            for p in list(pieces):
                if t < p[1] and t + size > p[0]:
                    pieces.remove(p)
                    pieces += [q for q in ([p[0], t], [t + size + 3 & ~3, p[1]]) if q[1] - q[0] >= 16]
        space += pieces
    space.sort()
    items.sort(key=lambda x: (-x[0], x[2]))
    rnd = random.Random(1)
    for attempt in range(400):                          # largest first, tightest space; then slightly shuffled
        order = items if not attempt else sorted(items, key=lambda x: -x[0] * rnd.uniform(0.6, 1))
        at = _place(order, [list(p) for p in space])
        if at is not None:
            break
    else:
        raise FirmwareError("these options together need more free space than this firmware version has. Turn one off")
    where = {n: a for n, (a, _) in tables.items()}
    where.update({s: at[sec] + off for s, (sec, off) in SYMBOLS.items() if sec in at})
    where.update({n: at[n] for n in at})
    out = [(at[n], b) for n, b in data.items()]
    for _, _, s in items:
        if s in data:
            continue
        b, base, his = bytearray.fromhex(SECTIONS[s][1]), at[s], {}
        word = lambda o: int.from_bytes(b[o:o + 4], "little")
        low_i = lambda o, v: b.__setitem__(slice(o, o + 4), (word(o) & 0xFFFFF | (v & 0xFFF) << 20).to_bytes(4, "little"))
        high = lambda o, v: b.__setitem__(slice(o, o + 4), (word(o) & 0xFFF | ((v + 0x800 >> 12) & 0xFFFFF) << 12).to_bytes(4, "little"))
        for off, kind, sym, add in sorted(SECTIONS[s][2], key=lambda r: r[1] == "L"):
            if kind == "L":
                low_i(off, his[sym])
                continue
            v = where[sym] + add
            if kind == "H":
                high(off, v)
            elif kind == "I":
                low_i(off, v)
            elif kind == "S":
                w = word(off) & 0x01FFF07F | (v >> 5 & 0x7F) << 25 | (v & 31) << 7
                b[off:off + 4] = w.to_bytes(4, "little")
            elif kind == "P":
                his[off] = v - (base + off)
                high(off, his[off])
            elif kind == "C":
                d = v - (base + off)
                high(off, d)
                low_i(off + 4, d)
            else:
                raise FirmwareError(f"linker: {kind}")
        out.append((at[s], bytes(b)))
    out.sort()
    ends = [a + len(b) for a, b in out]
    assert all(e <= out[i + 1][0] for i, e in enumerate(ends[:-1]))
    return out, where
