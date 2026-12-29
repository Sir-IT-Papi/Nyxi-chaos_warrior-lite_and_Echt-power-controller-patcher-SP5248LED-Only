"""Turn the original NYXI Chaos firmware (1.00) into the build this tool patches (ECHTPower 1.05).

The two differ in one charger setting, the product and version numbers, and in the addresses that
moved because that setting takes 2 bytes less. So nothing has to be downloaded: this module writes the
setting, closes the gap and recalculates every address that crosses it. No vendor code is included,
and the result is only used if its SHA-256 is exactly the known build's (fw.identify)."""

BASE = 0x10000000
# RAM copies: flash offset start, end, run address
RAM = ((0x200, 0x3C00, 0x14400), (0x3C00, 0x7C00, 0x50000), (0x7C00, 0xA000, 0x54000))
SETTING = 0x119BE           # "li a4, 0x40" (4 bytes) becomes "li a4, -16" (2 bytes)
PAD = 0x11BE6               # 2 padding bytes that are no longer needed
END = 0x17D66               # from here on nothing moved
VREC = 0x3B1A               # product ID, version (major, minor)
ADDI = (0x11B5A, 0x12D34)
STRINGS = ((0x11C40, 0x11C54),)     # text between the instructions: moved, never decoded
TABLES = ((0x4C000, 0x4C020), (0x4E450, 0x4E458), (0x4E480, 0x4E488))       # tables of code addresses


def _moved(o):
    """New flash offset of old offset o."""
    return o if o < SETTING + 4 or o >= END else o - 2 if o < PAD else o - 4


def _run(o):
    for a, b, r in RAM:
        if a <= o < b:
            return r + o - a
    return BASE + o


def _sx(v, bits):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


def _target(w, n, pc):
    """Where a jump or branch goes, else None."""
    if n == 4 and w & 0x7F == 0x6F:
        return pc + _sx((w >> 31) << 20 | (w >> 12 & 0xFF) << 12 | (w >> 20 & 1) << 11 | (w >> 21 & 0x3FF) << 1, 21)
    if n == 4 and w & 0x7F == 0x63:
        return pc + _sx((w >> 31) << 12 | (w >> 7 & 1) << 11 | (w >> 25 & 0x3F) << 5 | (w >> 8 & 15) << 1, 13)
    if n == 2 and w & 3 == 1 and w >> 13 in (1, 5):
        return pc + _sx((w >> 12 & 1) << 11 | (w >> 11 & 1) << 4 | (w >> 9 & 3) << 8 | (w >> 8 & 1) << 10
                        | (w >> 7 & 1) << 6 | (w >> 6 & 1) << 7 | (w >> 3 & 7) << 1 | (w >> 2 & 1) << 5, 12)
    if n == 2 and w & 3 == 1 and w >> 13 >= 6:
        return pc + _sx((w >> 12 & 1) << 8 | (w >> 10 & 3) << 3 | (w >> 5 & 3) << 6 | (w >> 3 & 3) << 1
                        | (w >> 2 & 1) << 5, 9)
    return None


def _set_target(w, n, d):
    if n == 4 and w & 0x7F == 0x6F:
        return w & 0xFFF | (d >> 20 & 1) << 31 | (d >> 1 & 0x3FF) << 21 | (d >> 11 & 1) << 20 | (d >> 12 & 0xFF) << 12
    if n == 4:
        return w & 0x01FFF07F | (d >> 12 & 1) << 31 | (d >> 5 & 0x3F) << 25 | (d >> 1 & 15) << 8 | (d >> 11 & 1) << 7
    if w >> 13 in (1, 5):
        return w & 0xE003 | (d >> 11 & 1) << 12 | (d >> 4 & 1) << 11 | (d >> 8 & 3) << 9 | (d >> 10 & 1) << 8 \
            | (d >> 6 & 1) << 7 | (d >> 7 & 1) << 6 | (d >> 1 & 7) << 3 | (d >> 5 & 1) << 2
    return w & 0xE383 | (d >> 8 & 1) << 12 | (d >> 3 & 3) << 10 | (d >> 6 & 3) << 5 | (d >> 1 & 3) << 3 | (d >> 5 & 1) << 2


def chaos_100_to_105(old):
    """The converted code, or None if this is clearly not NYXI's first Chaos build. The caller must check
    the result: a build with other changes gives a result that does not match."""
    old = bytes(old)
    if len(old) < 0x4E500 or old[SETTING:SETTING + 4] != bytes.fromhex("13070004") or old[PAD:PAD + 2] != b"\0\0":
        return None
    out = bytearray(old)
    out[SETTING:SETTING + 2] = bytes.fromhex("4157")
    body = old[SETTING + 4:PAD] + old[PAD + 2:END]
    out[SETTING + 2:SETTING + 2 + len(body)] = body
    out[SETTING + 2 + len(body):END] = bytes(END - SETTING - 2 - len(body))
    out[VREC:VREC + 4] = bytes.fromhex("200e0105")

    new_addr = lambda t: BASE + _moved(t - BASE) if BASE <= t < BASE + len(old) else t
    word = lambda o, n: int.from_bytes(old[o:o + n], "little")
    lo = BASE + SETTING + 4
    o = 0
    while o + 2 <= len(old):
        n = 4 if old[o] & 3 == 3 else 2
        if o == SETTING or o == PAD:
            o += n
            continue
        skip = next((b for a, b in STRINGS if a <= o < b), None)
        if skip:
            o = skip
            continue
        w, at = word(o, n), _moved(o)
        pc, npc = _run(o), _run(at)
        t = _target(w, n, pc)
        if t is not None and new_addr(t) - npc != t - pc:
            out[at:at + n] = _set_target(w, n, new_addr(t) - npc).to_bytes(n, "little")
        if n == 4:
            rd = w >> 7 & 31
            if w & 0x7F == 0x17:                      # auipc and the instruction that completes the address
                y = word(o + 4, 4)
                if y & 0x7F in (0x67, 0x13, 0x03) and y >> 15 & 31 == rd:
                    d = new_addr(pc + _sx(w >> 12, 20) * 4096 + _sx(y >> 20, 12)) - npc
                    hi = d + 0x800 >> 12
                    out[at:at + 4] = (w & 0xFFF | (hi & 0xFFFFF) << 12).to_bytes(4, "little")
                    out[at + 4:at + 8] = (y & 0xFFFFF | (d - (hi << 12) & 0xFFF) << 20).to_bytes(4, "little")
        o += n
    for o in ADDI:                              # the low half of two address constants (lui + addi)
        at = _moved(o)
        out[at:at + 4] = (word(o, 4) - (4 << 20)).to_bytes(4, "little")
    for a, b in TABLES:
        for o in range(a, b, 4):
            t = word(o, 4)
            if lo <= t < BASE + END:
                out[o:o + 4] = new_addr(t).to_bytes(4, "little")
    return bytes(out)
