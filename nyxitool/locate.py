"""Find the places a patch needs in a firmware version nobody has tested.

Instructions are compared with their addresses and offsets blanked out, so code that only moved still
matches. What is stored are 8-byte hashes of such windows (nyxitool/lite_sigs.py), never vendor code.
A place counts only if exactly one spot in the whole firmware matches."""
import hashlib


def shape(code):
    """[(offset, instruction with its addresses blanked)] for a code image, decoded from offset 0."""
    out, i = [], 0
    while i + 4 <= len(code):
        h = code[i] | code[i + 1] << 8
        if h & 3 == 3:
            w = h | code[i + 2] << 16 | code[i + 3] << 24
            op = w & 0x7F
            if op in (0x6F, 0x17, 0x37):
                w &= 0xFFF
            elif op in (0x63, 0x23):
                w &= 0x01FFF07F
            elif op in (0x03, 0x13, 0x67):
                w &= 0x000FFFFF
            out.append((i, w))
            i += 4
        else:
            out.append((i, (h & 0xE003 if h & 3 == 1 and h >> 13 in (1, 5, 6, 7) else h) | 1 << 32))
            i += 2
    return out


def digest(window):
    return hashlib.sha256(b"".join(w.to_bytes(5, "little") for _, w in window)).hexdigest()[:16]


class Finder:
    def __init__(self, code):
        self.code = bytes(code)
        self.shape = shape(self.code)
        self._index = {}

    def spots(self, first, count, sig):
        """Offsets of every window of `count` instructions whose first instruction looks like `first`."""
        if first not in self._index:
            self._index[first] = [i for i, (_, w) in enumerate(self.shape) if w == first]
        return [i for i in self._index[first] if digest(self.shape[i:i + count]) == sig]

    def find(self, sigs):
        """Offset of the instruction the signatures point at, if all that match agree on one spot; else None.
        A signature is (first instruction's shape, count, index of the wanted instruction, hash)."""
        got = set()
        for first, count, index, sig in sigs:
            hits = self.spots(first, count, sig)
            if len(hits) > 1:
                return None
            got.update(self.shape[i + index][0] for i in hits)
        return got.pop() if len(got) == 1 else None


def sx(v, bits):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


def absolute(code, lui, use):
    """The address formed by the lui at `lui` and the load, store or addi at `use`."""
    w = int.from_bytes(code[lui:lui + 4], "little")
    hi = w >> 12 if w & 3 == 3 else sx((w >> 12 & 1) << 5 | (w >> 2 & 31), 6) & 0xFFFFF
    u = int.from_bytes(code[use:use + 4], "little")
    imm = (u >> 25) << 5 | (u >> 7 & 31) if u & 0x7F == 0x23 else u >> 20
    return ((hi << 12) + sx(imm, 12)) & 0xFFFFFFFF


def jump_target(code, o):
    """Target of the 'jal' at flash offset o (code running from flash)."""
    w = int.from_bytes(code[o:o + 4], "little")
    if w & 0x7F != 0x6F:
        return None
    return 0x10000000 + o + sx((w >> 31) << 20 | (w >> 12 & 0xFF) << 12 | (w >> 20 & 1) << 11
                               | (w >> 21 & 0x3FF) << 1, 21)


def call_target(code, o):
    """(target - pc) of an auipc + jalr pair at offset o, else None."""
    a, j = (int.from_bytes(code[k:k + 4], "little") for k in (o, o + 4))
    if a & 0x7F != 0x17 or j & 0x7F != 0x67:
        return None
    return sx(a >> 12, 20) * 4096 + sx(j >> 20, 12)
