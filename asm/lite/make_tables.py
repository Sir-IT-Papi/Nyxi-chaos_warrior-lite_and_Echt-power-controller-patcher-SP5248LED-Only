#!/usr/bin/env python3
"""Developer tool: work out where every patch goes in each known Warrior Lite version, and the fingerprints
that find the same places in an unknown one. Writes nyxitool/lite_sigs.py.

    make_tables.py WARRIOR_1.71_UPDATER.exe LITE_1.69_CODE.bin"""
import os, sys
from collections import Counter
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
from nyxitool import fw, link, locate                                    # noqa: E402

B = 0x10000000
# place in 1.71, bytes the patch replaces
SITES = {"rumble1": (0x9F4, 4), "rumble2": (0xA3E, 2), "swap": (0x183C4, 4), "start": (0x40564, 4), "cap": (0x183D0, 8),
         "beq": (0x183B8, 4), "variant": (0x1838C, 4), "mode": (0x40C4, 8), "idle": (0x166E8, 4),
         "sticks": (0x16722, 4), "back": (0x8C22, 8), "turbo": (0x1A8B4, 2), "positions": (0x19C6C, 4),
         "color": (0x18A0A, 4), "li_generic": (0x1A214, 2), "li_xbox": (0x1A1B2, 2), "li_xbox2": (0x1A23C, 2),
         "li_switch": (0x1A1C8, 2),
         # mode buttons, reconnecting with Home, names, addresses, round sticks
         "choose": (0x18362, 6), "alone": (0x1848E, 8), "home": (0x18576, 4), "name": (0x13A58, 6), "addr": (0x13AD4, 4),
         "round": (0x8C12, 8),
         # PS4 mode
         "rec_dev": (0x15E68, 4), "rec_hid": (0x15E26, 4), "report": (0x8A1C, 8), "out": (0x9DA, 8), "get": (0xA700, 4)}
ONLY_171 = {"square": (0x4AD2, 2)}          # circle to square, new in 1.71
FUNCS = {"read": 0x1E338, "save": 0x1E390, "flush": 0x1E2F0, "own_addr": 0x13AD4, "macros": 0x1B2EC,
         "bt_restart": 0x3FBA6, "host_check": 0x45284, "round_sticks": 0x4AD2,      # new in 1.71 (runs at RAM 0x50CD2)
         # where the hooks go back to
         "chosen": 0x18390, "not_chosen": 0x1839E, "alone_done": 0x18496, "home_zero": 0x1857C, "home_stock": 0x18542,
         "home_switch": 0x183A8, "name_go": 0x13A5E, "curve": 0x1807C, "register": 0x45D68, "send": 0x88E0,
         "report_go": 0x8A24, "out_done": 0x958, "out_go": 0x9E2, "get_go": 0xA704, "reply": 0xA6AE}
DATA = {"devid": (0x53FCC, 107), "record": (0x54038, 359)}      # service records, same place in both
BATTERY = 0x1264C                           # variable: battery voltage, moved between the versions
# 0x11684/5 (triggers) are always reached from 0x1167C, so they have no witness of their own
VARS = (0x115F2, 0x11572, 0x115F4, 0x10C8F, 0x10F71, 0x1156D, 0x116A9, 0x1167C, 0x1167D, 0x10F6E, 0x1186E,
        0x1176B, 0x11042, 0x10F82, 0x112CC)


def uses(code, sh):
    """{offset of a load/store/addi: (offset of its lui, address)} within straight runs of code"""
    out, reg = {}, {}
    for o, _ in sh:
        w = int.from_bytes(code[o:o + 4], "little")
        if w & 3 == 3:
            op, rd, rs = w & 0x7F, w >> 7 & 31, w >> 15 & 31
            if op == 0x37:
                reg[rd] = o
                continue
            if rs in reg and (op in (3, 0x23) or op == 0x13 and w >> 12 & 7 == 0):
                out[o] = (reg[rs], locate.absolute(code, reg[rs], o))
            if op not in (0x23, 0x63):
                reg.pop(rd, None)
            if op in (0x6F, 0x67):
                reg = {}
        else:
            w &= 0xFFFF
            q, f, rd = w & 3, w >> 13, w >> 7 & 31
            if q == 1 and f == 3 and rd not in (0, 2):
                reg[rd] = o
            elif q == 1 and f in (0, 2) or q == 2 and f in (0, 2, 4):
                reg.pop(rd, None)
            elif q == 0 and f in (0, 2):
                reg.pop(8 + (w >> 2 & 7), None)
            elif q == 1 and f == 4:
                reg.pop(8 + (w >> 7 & 7), None)
    return out


def main(new, old):
    codes = [fw.code_of(fw.load(new)), open(old, "rb").read()]
    F = [locate.Finder(c) for c in codes]
    pos = [{o: i for i, (o, _) in enumerate(f.shape)} for f in F]

    def signature(k, i, width, back):
        s = F[k].shape[i - back:i - back + width]
        return (s[0][1], width, back, locate.digest(s))

    def pick(o):
        """Signatures for the instruction at offset o of 1.71 (and its counterpart in 1.69)."""
        i, best = pos[0][o], None
        for width in (14, 18, 24, 32, 44):
            for back in (width // 2, 0, width - 4, width // 4):
                s = signature(0, i, width, back)
                if len(F[0].spots(s[0], s[1], s[3])) != 1:
                    continue
                best = best or s
                hit = F[1].spots(s[0], s[1], s[3])
                if len(hit) == 1:
                    return [s], F[1].shape[hit[0] + back][0]
        # changed nearby: shorter windows decide only which spot it is in 1.69, then that spot gets its own
        for width in (12, 10, 8, 7, 6):
            for back in range(width):
                s = signature(0, i, width, back)
                hit = F[1].spots(s[0], s[1], s[3])
                if len(hit) == 1 and len(F[0].spots(s[0], s[1], s[3])) == 1:
                    o2 = F[1].shape[hit[0] + back][0]
                    for w2 in (14, 18, 24, 32):
                        s2 = signature(1, pos[1][o2], w2, w2 // 2)
                        if len(F[1].spots(s2[0], s2[1], s2[3])) == 1 and best:
                            return [best, s2], o2
        return ([best] if best else []), None

    sites, sigs = [{}, {}], {}
    for name, (o, n) in SITES.items():
        s, o2 = pick(o)
        assert o2 is not None, name
        sigs[name] = s
        for k, at in ((0, o), (1, o2)):
            sites[k][name] = (B + at, codes[k][at:at + n].hex())
    funcs = [{}, {}]
    for name, o in FUNCS.items():
        s, o2 = pick(o) if name != "round_sticks" else ([signature(0, pos[0][o], 32, 0)], None)
        sigs[name] = s
        funcs[0][name], funcs[1][name] = B + o, B + o2 if o2 is not None else None
    for k in (0, 1):
        for name, (o, n) in DATA.items():
            assert codes[k][o:o + n] == codes[0][o:o + n], name
            funcs[k][name] = B + o
    sites[0]["square"] = (B + ONLY_171["square"][0], codes[0][ONLY_171["square"][0]:][:2].hex())
    sigs["square"] = sigs["round_sticks"]
    u = [uses(c, f.shape) for c, f in zip(codes, F)]
    for o, (l, a) in u[0].items():                  # code that loads the battery voltage: read the address there
        if a == BATTERY:
            s, o2 = pick(o)
            d = pos[0][o] - pos[0][l]
            if o2 is not None and o2 in u[1] and len(s) == 1 and d <= s[0][2]:
                funcs[0]["battery"], funcs[1]["battery"] = a, u[1][o2][1]
                battery = (s[0], d)
                break
    witness = {}
    for v in VARS:
        for o, (l, a) in u[0].items():
            if a != v:
                continue
            s, o2 = pick(o)
            if o2 is None or u[1].get(o2, (0, 0))[1] != v or len(s) != 1:
                continue
            d = pos[0][o] - pos[0][l]
            if d <= s[0][2] and F[1].shape[pos[1][o2] - d][0] == u[1][o2][0]:
                witness[v] = (s[0], d)
                break
        if v not in witness:
            print("no witness for", hex(v))
    # number of the light colour per mode: 7 bytes of a small table
    t = [codes[0].index(codes[0][0x3CD3:0x3CDC], 0x200)]
    t.append(codes[1].index(codes[0][0x3CD3:0x3CDC], 0x200))
    assert all(c.count(codes[0][0x3CD3:0x3CDC]) == 1 for c in codes)
    import hashlib
    for k in (0, 1):
        for name, d in (("tb_generic", 2), ("tb_xbox", 3), ("tb_switch", 7)):
            sites[k][name] = (B + t[k] + d, codes[k][t[k] + d:t[k] + d + 1].hex())
    table = hashlib.sha256(codes[0][0x3CD3:0x3CDC]).hexdigest()[:16]
    with open(os.path.join(HERE, "..", "..", "nyxitool", "lite_sigs.py"), "w") as f:
        f.write('"""Generated by asm/lite/make_tables.py: patch places of the known Warrior Lite versions, and fingerprints\n'
                '(hashes) that find them in other versions. No vendor code beyond the few bytes each patch replaces."""\n\n')
        f.write("PLACES = {\n")
        for k, name in ((0, "Warrior Lite 1.71"), (1, "Warrior Lite 1.69")):
            f.write(f'    "{name}": {{\n        "sites": {{\n')
            f.writelines(f'            "{n}": ({a:#010x}, "{h}"),\n' for n, (a, h) in sites[k].items())
            f.write('        },\n        "funcs": {' + ",\n                  ".join(
                f'"{n}": {a:#010x}' if a else f'"{n}": None' for n, a in funcs[k].items()) + "},\n")
            f.write('        "gaps": [' + ", ".join(f"({a:#010x}, {n:#x})" for a, n in link.free_gaps(codes[k])) + "],\n    },\n")
        f.write("}\nSIGS = {        # (shape of the first instruction, instructions, index of the wanted one, hash)\n")
        f.writelines(f'    "{n}": {s},\n' for n, s in sigs.items())
        f.write("}\nVARIABLES = {   # address: (fingerprint of code that uses it, instructions back to its lui)\n")
        f.writelines(f"    {v:#x}: {w},\n" for v, w in witness.items())
        f.write(f'}}\nCOLOR_TABLE = ("{table}", 9)      # hash and length of the table that holds the colour numbers\n')
        f.write(f"BATTERY = {battery}          # code that reads the battery voltage, instructions back to its lui\n")
        import hashlib as h
        f.write("RECORDS = {" + ", ".join(f'"{n}": ("{h.sha256(codes[0][o:o + k]).hexdigest()[:16]}", {k})'
                                         for n, (o, k) in DATA.items()) + "}      # service records: hash, length\n")
    print(Counter(len(s) for s in sigs.values()), funcs)


main(*sys.argv[1:])
