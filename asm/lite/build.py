#!/usr/bin/env python3
"""Compile lite.c, ps4.c and stubs.S and export every function on its own, with the places where addresses go in.
The app puts the ones it needs into free space of the firmware version at hand (nyxitool/link.py)."""
import os, re, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
KEEP = {"R_RISCV_HI20": "H", "R_RISCV_LO12_I": "I", "R_RISCV_LO12_S": "S", "R_RISCV_CALL_PLT": "C", "R_RISCV_CALL": "C",
        "R_RISCV_PCREL_HI20": "P", "R_RISCV_JAL": "J"}


def local(b, off, typ, d):
    """Fill in a jump inside one section."""
    w = int.from_bytes(b[off:off + 2 if "RVC" in typ else off + 4], "little")
    if typ == "R_RISCV_RVC_JUMP":
        w = w & 0xE003 | (d >> 11 & 1) << 12 | (d >> 4 & 1) << 11 | (d >> 8 & 3) << 9 | (d >> 10 & 1) << 8 \
            | (d >> 6 & 1) << 7 | (d >> 7 & 1) << 6 | (d >> 1 & 7) << 3 | (d >> 5 & 1) << 2
    elif typ == "R_RISCV_RVC_BRANCH":
        w = w & 0xE383 | (d >> 8 & 1) << 12 | (d >> 3 & 3) << 10 | (d >> 6 & 3) << 5 | (d >> 1 & 3) << 3 | (d >> 5 & 1) << 2
    elif typ == "R_RISCV_BRANCH":
        w = w & 0x01FFF07F | (d >> 12 & 1) << 31 | (d >> 5 & 0x3F) << 25 | (d >> 1 & 15) << 8 | (d >> 11 & 1) << 7
    else:
        raise SystemExit(f"unexpected {typ}")
    n = 2 if "RVC" in typ else 4
    b[off:off + n] = w.to_bytes(n, "little")


def build(folder=HERE, sources=("lite.c", "ps4.c")):
    """({section: (align, bytes, [(offset, kind, symbol, addend)])}, {symbol: (section, offset)})"""
    run = lambda *a: subprocess.run(a, check=True, capture_output=True, text=True).stdout
    out, syms = {}, {}
    with tempfile.TemporaryDirectory() as d:
        objs = []
        for src in sources:
            o = os.path.join(d, src + ".o")
            run("clang", "--target=riscv32", "-march=rv32imc", "-mabi=ilp32", "-Oz", "-ffreestanding", "-fno-builtin",
                "-mno-relax", "-fno-jump-tables", "-ffunction-sections", "-fdata-sections", "-mno-outline", "-c",
                os.path.join(folder, src), "-o", o)
            objs.append(o)
        o = os.path.join(d, "stubs.o")
        run("riscv64-unknown-elf-as", "-march=rv32imc", "-mabi=ilp32", "-mno-relax", os.path.join(folder, "stubs.S"), "-o", o)
        objs.append(o)
        for o in objs:
            names, here = {}, {}
            for m in re.finditer(r"^\s*\[\s*(\d+)\]\s+(\S+)\s+PROGBITS\s+\S+\s+\S+\s+([0-9a-f]+)\s+\S+\s+(\S+)\s+\d+\s+\d+\s+(\d+)",
                                 run("riscv64-unknown-elf-readelf", "-SW", o), re.M):
                if "A" in m[4] and int(m[3], 16):
                    if "W" in m[4]:
                        raise SystemExit(f"writable data {m[2]}")
                    names[m[1]] = m[2]
                    f = os.path.join(d, "sec")
                    run("riscv64-unknown-elf-objcopy", "-O", "binary", "-j", m[2], o, f)
                    out[m[2]] = (max(4 if m[2].startswith(".text") else 1, int(m[5])), bytearray(open(f, "rb").read()), [])
            for m in re.finditer(r"^\s*\d+:\s+([0-9a-f]+)\s+\d+\s+(\w+)\s+(\w+)\s+\w+\s+(\w+)\s*(\S*)$",
                                 run("riscv64-unknown-elf-readelf", "-sW", o), re.M):
                if m[4] in names:
                    at = (names[m[4]], int(m[1], 16))
                    here[m[5] or names[m[4]]] = at
                    if m[3] == "GLOBAL":
                        syms[m[5]] = at
                    if m[2] == "SECTION":
                        here[names[m[4]]] = (names[m[4]], 0)
            sec = None
            for line in run("riscv64-unknown-elf-readelf", "-rW", o).splitlines():
                m = re.match(r"Relocation section '\.rela(\S+)'", line)
                if m:
                    sec = m[1]
                    continue
                m = re.match(r"([0-9a-f]+)\s+[0-9a-f]+\s+(R_RISCV_\w+)\s+([0-9a-f]+)\s+(\S+)\s+\+ ([0-9a-f]+)", line)
                if not m or sec not in out:
                    continue
                off, typ, value, sym, add = int(m[1], 16), m[2], int(m[3], 16), m[4], int(m[5], 16)
                target = here.get(sym)
                if typ.startswith("R_RISCV_PCREL_LO12"):        # points at the auipc it belongs to
                    out[sec][2].append((off, "L", value, 0))        # (such labels share one name: go by value)
                elif typ in KEEP:
                    if target and sym not in syms:              # local symbol: name its section
                        sym, add = target[0], add + target[1]
                    out[sec][2].append((off, KEEP[typ], sym, add))
                else:
                    assert target[0] == sec, (sec, sym)
                    local(out[sec][1], off, typ, value + add - off)
    return {k: (a, bytes(b), sorted(r)) for k, (a, b, r) in out.items()}, syms


if __name__ == "__main__":
    secs, syms = build()
    for n, (a, b, r) in secs.items():
        print(n, len(b), a, len(r))
    print("total", sum(len(b) for _, b, _ in secs.values()))
