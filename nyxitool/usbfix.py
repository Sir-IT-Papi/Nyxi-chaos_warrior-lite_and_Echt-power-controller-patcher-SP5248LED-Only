"""Stay connected on USB when no program reads the controller (Linux).

In wired Xbox mode the firmware restarts USB when its report has not been collected for about 90 ms, unless the
computer once asked for 64 bytes or more of the configuration. Linux asks for less, so the controller connects and
disconnects in a loop until a program reads it. The change turns that one conditional branch into a jump.

The same code is in every firmware of this family seen so far, at different addresses. It is found by its shape
(locate.py), and the change is accepted only if a run of the code itself, before and after, gives the right answer:
the stock code must restart USB, the changed code must not, and nothing else may differ."""
from . import locate
from .fw import FirmwareError

BASE = 0x10000000
SIG = (0x00044703, 15, "7248d73b00f0be1b")              # (first instruction's shape, instructions, hash); the wanted branch is number 2
XBOX, RESTART = 0x59, 6                                     # USB identity "Xbox 360"; state "restart USB"
LIMIT = 23                                                  # stock restarts from this count on
RA, SP = 0x0FFF0000, 0x0001F000


class Stop(Exception):
    pass


class Sim:
    """Just enough of a RISC-V processor (RV32IC, no multiply) to run a short piece of the firmware."""

    def __init__(self, code):
        self.code, self.mem, self.x, self.writes = bytes(code), {}, [0] * 32, {}

    def byte(self, a):
        o = a - BASE
        if 0 <= o < len(self.code):
            return self.code[o]
        return self.mem.get(a, 0)

    def load(self, a, n):
        return sum(self.byte(a + i & 0xFFFFFFFF) << 8 * i for i in range(n))

    def store(self, a, v, n):
        if not 0x10000 <= a < 0x20000:
            raise Stop(f"write to {a:#x}")
        for i in range(n):
            self.mem[a + i] = self.writes[a + i] = v >> 8 * i & 255

    def run(self, pc, until, limit=200):
        """Run from pc until one of the addresses in `until`; returns it."""
        for _ in range(limit):
            if pc in until:
                return pc
            pc = self.step(pc)
        raise Stop("too long")

    def step(self, pc):
        x, sx = self.x, locate.sx
        w = self.load(pc, 2)
        if w & 3 == 3:
            w, nxt = self.load(pc, 4), pc + 4
            op, rd, f, a, b = w & 0x7F, w >> 7 & 31, w >> 12 & 7, x[w >> 15 & 31], x[w >> 20 & 31]
            imm = sx(w >> 20, 12)
            if op == 0x37:
                v = w & 0xFFFFF000
            elif op == 0x13 and f in (0, 7, 6):
                v = a + imm if f == 0 else a & imm if f == 7 else a | imm
            elif op == 0x03 and f in (2, 4, 5):
                v = self.load(a + imm & 0xFFFFFFFF, {2: 4, 4: 1, 5: 2}[f])
            elif op == 0x23 and f in (0, 1, 2):
                self.store(a + sx((w >> 25) << 5 | rd, 12) & 0xFFFFFFFF, b, 1 << f)
                return nxt
            elif op == 0x63 and f in (0, 1, 6, 7):
                d = sx((w >> 31) << 12 | (w >> 7 & 1) << 11 | (w >> 25 & 63) << 5 | (w >> 8 & 15) << 1, 13)
                return pc + d if {0: a == b, 1: a != b, 6: a < b, 7: a >= b}[f] else nxt
            elif op == 0x6F:
                v = nxt
                nxt = locate.jump_target(self.code, pc - BASE)
            else:
                raise Stop(f"instruction {w:#010x}")
        else:
            nxt = pc + 2
            q, f, rd, imm = w & 3, w >> 13, w >> 7 & 31, sx((w >> 12 & 1) << 5 | w >> 2 & 31, 6)
            if q == 1 and f == 2:
                v = imm
            elif q == 1 and f == 0:
                v = x[rd] + imm
            elif q == 1 and f == 3 and rd not in (0, 2):
                v = imm << 12
            elif q == 1 and f in (6, 7):
                d = sx((w >> 12 & 1) << 8 | (w >> 5 & 3) << 6 | (w >> 2 & 1) << 5 | (w >> 10 & 3) << 3 | (w >> 3 & 3) << 1, 9)
                return pc + d if (x[8 + (w >> 7 & 7)] == 0) == (f == 6) else nxt
            elif q == 1 and f == 5:
                return pc + sx((w >> 12 & 1) << 11 | (w >> 8 & 1) << 10 | (w >> 9 & 3) << 8 | (w >> 6 & 1) << 7
                               | (w >> 7 & 1) << 6 | (w >> 2 & 1) << 5 | (w >> 11 & 1) << 4 | (w >> 3 & 7) << 1, 12)
            elif q == 2 and f == 4 and w >> 2 & 31:
                v = x[w >> 2 & 31] + (x[rd] if w >> 12 & 1 else 0)
            else:
                raise Stop(f"instruction {w:#06x}")
        if rd:
            x[rd] = v & 0xFFFFFFFF
        return nxt


def _branch(code, o):
    """Target of the 'bgeu' at offset o."""
    w = int.from_bytes(code[o:o + 4], "little")
    if w & 0x707F != 0x7063:
        return None
    return BASE + o + locate.sx((w >> 31) << 12 | (w >> 7 & 1) << 11 | (w >> 25 & 63) << 5 | (w >> 8 & 15) << 1, 13)


def _jump(o, target):
    d = target - BASE - o
    return ((d >> 20 & 1) << 31 | (d >> 1 & 0x3FF) << 21 | (d >> 11 & 1) << 20 | (d >> 12 & 0xFF) << 12 | 0x6F).to_bytes(4, "little")


def _behaviour(code, o, target, names):
    """What the code from the counter check on does for every count and both flags: {case: (end, writes)}"""
    count, flags, end = names
    out = {}
    for n in range(256):
        for f in range(4):
            s = Sim(code)
            s.x[8] = s.x[14] = 0x11000                      # s0, a4: base the function has loaded before
            s.x[9] = 0x11000                                # s1
            s.mem[count] = n
            s.mem[flags[0]], s.mem[flags[1]] = f & 1, f >> 1
            at = s.run(o, (target, end))
            out[n, f] = ("goes on" if at == target else "ends", tuple(sorted(s.writes.items())))
    return out


def find(code):
    """(address of the branch, stock bytes, new bytes), or None if this firmware does not have this code or the
    trial run does not show exactly the behaviour described above."""
    code = bytes(code)
    f = locate.Finder(code)
    first, n, sig = SIG
    hits = f.spots(first, n, sig)
    if len(hits) != 1:
        return None
    seq = [o for o, _ in f.shape[hits[0]:hits[0] + n]]
    o, start = seq[2], BASE + seq[0]
    target = _branch(code, o)
    if target is None:
        return None
    new = _jump(o, target)
    try:
        absolute = locate.absolute
        count = 0x11000 + locate.sx(int.from_bytes(code[seq[0]:seq[0] + 4], "little") >> 20, 12)
        flags = absolute(code, seq[3], seq[4]), absolute(code, seq[6], seq[7])
        state, ident = absolute(code, seq[10], seq[11]), 0x11000 + _store_imm(code, seq[13])
        end = BASE + seq[14]
        stock = _behaviour(code, start, target, (count, flags, end))
        fixed = _behaviour(code[:o] + new + code[o + 4:], start, target, (count, flags, end))
    except Stop:
        return None
    restart = ("ends", tuple(sorted({state: RESTART, ident: XBOX}.items())))
    want = {(n, f): restart if n >= LIMIT and f == 0 else ("goes on", ()) for n in range(256) for f in range(4)}
    if stock != want or any(v != ("goes on", ()) for v in fixed.values()):
        return None
    return BASE + o, code[o:o + 4], new


def _store_imm(code, o):
    w = int.from_bytes(code[o:o + 4], "little")
    return locate.sx((w >> 25) << 5 | (w >> 7 & 31), 12)


def to_stock(code):
    """The same firmware with this change undone (unchanged if it does not have it)."""
    code = bytes(code)
    f = locate.Finder(code)
    # the changed place looks like the stock one except for its third instruction: put the stock branch back and look
    for i, (o, w) in enumerate(f.shape):
        if w == SIG[0] and i + 2 < len(f.shape) and code[f.shape[i + 2][0] + 0:][:1] == b"\x6f" and f.shape[i + 2][1] >> 32 == 0:
            p = f.shape[i + 2][0]
            t = locate.jump_target(code, p)
            d = t - BASE - p
            if not 0 < d < 0x1000:
                continue
            br = ((d >> 12 & 1) << 31 | (d >> 5 & 63) << 25 | 14 << 20 | 15 << 15 | 7 << 12 | (d >> 1 & 15) << 8
                  | (d >> 11 & 1) << 7 | 0x63).to_bytes(4, "little")
            c = code[:p] + br + code[p + 4:]
            if locate.digest(locate.shape(c[o & ~1:o + 200])[:SIG[1]]) == SIG[2]:
                return c
    return code


def apply(code):
    """(changed code, (address, size, description)). Raises FirmwareError if the place is not found."""
    r = find(code)
    if r is None:
        raise FirmwareError("the USB restart was not found in this firmware version, or did not behave as expected in "
                            "the trial run")
    a, _, new = r
    o = a - BASE
    return bytes(code[:o]) + new + bytes(code[o + 4:]), (a, 4, "USB: stay connected when no program reads the controller")
