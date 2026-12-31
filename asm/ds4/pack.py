#!/usr/bin/env python3
"""Build the PS4 mode / effects / Switch-fix code and pack it into free gaps of the firmware.

Every function and every constant goes into its own section; the settings block (CFG, then FX)
stays at a fixed address because the app writes it. Everything else is placed best-fit into
REGIONS: runs of zero bytes in the stock firmware that lie between functions, with nothing in the
firmware pointing into them (checked against the firmware map; see docs/FIRMWARE_MAP.md). The app
lists the same regions (features.DS4_HOLES) so a rebuild without these features zeroes them again.

Prints "region ADDRESS HEX" for each region used, "tramp ADDRESS HEX" and "sym NAME ADDRESS".
Needs clang and riscv64-unknown-elf binutils. Fails if anything does not fit."""
import os
import random
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CFG_ADDR = 0x10011094
REGIONS = [                     # (start, size); the first one holds the settings block
    # 0x1002A12C: the gap starts 8 bytes earlier, but then fx_steps -> mix is just out of reach of a short jump
    (0x10011094, 0x16C), (0x10017FF4, 0x1D8), (0x10029A34, 0x1CC), (0x10029C48, 0x1B8),
    (0x10029E50, 0x1B0), (0x1002A498, 0x168), (0x1003BCAC, 0x14C), (0x10045EC0, 0x140),
    (0x10017D68, 0x94), (0x1001BD98, 0x64), (0x1001BF80, 0x78), (0x1002A12C, 0xD0),
    (0x1002A2AC, 0x4C), (0x1002A314, 0xE8), (0x1003BB14, 0xE8), (0x100401A4, 0x58),
    (0x10046118, 0xE0), (0x1002A6C4, 0x38), (0x1002A9C8, 0x34), (0x1000CE60, 0xA0),
    (0x1000CF18, 0xE0), (0x10010354, 0xA8),
    (0x1000F6F0, 0x2C), (0x10023D9C, 0x20), (0x10023ED8, 0x20), (0x100245CC, 0x30), (0x1002465C, 0x20),
    (0x1002A660, 0x1C), (0x1003D324, 0x18), (0x10010CD4, 0x124),
    (0x10040310, 0x70), (0x1000CD90, 0x70), (0x10000050, 0x1A8),
    (0x10009F70, 0x90), (0x10007BBC, 0x44),     # 2.7: end of the third RAM region; behind the trampolines
    (0x1000F124, 0x1C), (0x1000F1D8, 0x28),     # 2.7: between the ring and mode button code
    (0x10010F4C, 0xB4),         # behind the per-LED preset code and table (features.PERLED_SNAP)
]
CC = ["clang", "--target=riscv32", "-march=rv32imc", "-mabi=ilp32", "-Oz", "-ffreestanding", "-fno-builtin",
      "-nostdlib", "-mrelax", "-fno-jump-tables", "-mcmodel=medany", "-ffunction-sections",
      "-fdata-sections", "-c"]
SYMS = ["get_hook", "out_hook", "led_hook", "spi_hook", "ds4_report", "swap_hook", "cap_changed", "cap_same", "swap_now",
        "route", "prof_tick", "back_hook", "start_hook", "round_sticks", "SWITCH_NAME",
        "latch_hook", "release_hook", "home_hook", "home_pick"]
TRAMP_AT = 0x53F98


def run(*a, **k):
    return subprocess.run(list(a), check=True, capture_output=True, text=True, **k).stdout


def sections(obj):
    out = []
    for line in run("riscv64-unknown-elf-readelf", "-S", "-W", obj).splitlines():
        m = re.match(r"\s*\[\s*\d+\]\s+(\S+)\s+(\S+)\s+\S+\s+\S+\s+([0-9a-f]+)\s+\S+\s+(\S*)\s+\S+\s+\S+\s+(\d+)", line)
        if not m:
            continue
        name, typ, size, flags, align = m.group(1), m.group(2), int(m.group(3), 16), m.group(4), int(m.group(5))
        if "A" not in flags or size == 0:
            continue
        if typ == "NOBITS" or name.startswith((".data", ".bss", ".sdata", ".sbss")):
            sys.exit(f"pack: {obj} has writable data {name}; this code must not have any")
        out.append((name, size, max(align, 1)))
    return out


def place(items, cfg_size):
    """(regions filled best fit, None), or (regions so far, what did not fit)."""
    fill = [{"start": start, "end": start + size, "at": start, "names": []} for start, size in REGIONS]
    fill[0]["at"] += cfg_size
    for name, size, align in items:
        best = None
        for r in fill:
            at = (r["at"] + align - 1) & -align
            left = r["end"] - (at + size)
            if left >= 0 and (best is None or left < best[0]):
                best = (left, r, at)
        if best is None:
            return fill, f"{name} ({size} bytes)"
        _, r, at = best
        r["names"].append(name)
        r["at"] = at + size
    return fill, None


def main():
    with tempfile.TemporaryDirectory() as d:
        objs = []
        for src in ("ds4.c", "fx.c", "modes.c"):
            o = os.path.join(d, src + ".o")
            run(*CC, os.path.join(HERE, src), "-o", o)
            objs.append(o)
        o = os.path.join(d, "stubs.o")
        run("riscv64-unknown-elf-as", "-march=rv32imc", "-mabi=ilp32", os.path.join(HERE, "stubs.S"), "-o", o)
        objs.append(o)

        items, seen = [], set()
        for obj in objs:
            for name, size, align in sections(obj):
                if name in seen:
                    sys.exit(f"pack: section {name} appears twice; give the functions unique names")
                seen.add(name)
                if name not in (".cfg", ".cfg.fx", ".cfg.back"):
                    items.append((name, size, align))
        fixed = [n for n in (".cfg", ".cfg.fx", ".cfg.back") if n in seen]
        if fixed != [".cfg", ".cfg.fx", ".cfg.back"]:
            sys.exit("pack: the settings sections .cfg and .cfg.fx are missing")

        # Calls between our functions become 4-byte jal after linker relaxation (everything lies
        # within 1 MB of everything else), so take each section's size from a trial link.
        trial = os.path.join(d, "trial.ld")
        # each section 4 KB from the next, so no call is short enough for a 2-byte c.jal: the sizes
        # measured are then never smaller than in the real layout
        body = [f"  .t{i} {CFG_ADDR + 0x1000 * i:#x} : {{ KEEP(*({n})) }}" for i, (n, _, _) in enumerate(items)]
        open(trial, "w").write("SECTIONS {\n  .cfg 0x10000000 : { KEEP(*(.cfg)) KEEP(*(.cfg.fx)) KEEP(*(.cfg.back)) }\n"
                               + "\n".join(body) + "\n  /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note*) }\n}\n")
        mapf = os.path.join(d, "trial.map")
        run("riscv64-unknown-elf-ld", "-m", "elf32lriscv", "--relax", "-T", trial, "-Map", mapf,
            "--defsym=GET_CONT=0x1000A0FC", "--defsym=GET_SEND=0x1000A0A8", *objs, "-o", os.path.join(d, "t.elf"))
        relaxed, txt = {}, open(mapf).read()
        for m in re.finditer(r"^ (\.\S+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+\S+\.o$", txt, re.M):
            relaxed[m.group(1)] = relaxed.get(m.group(1), 0) + int(m.group(3), 16)
        items = [(n, relaxed.get(n, s), a) for n, s, a in items]
        if os.environ.get("PACK_SIZES"):
            for n, s, a in sorted(items, key=lambda x: -x[1]):
                print(f"size {s} {n}", file=sys.stderr)
            print("total", sum(s for _, s, _ in items), "regions", sum(s for _, s in REGIONS) - 16 - 320 - 16 - 0, file=sys.stderr)

        # best fit, largest first; if that leaves something over, slightly shuffled orders. Region 0 starts after the
        # settings block
        cfg_size = sum(s for o in objs for n, s, _ in sections(o) if n in (".cfg", ".cfg.fx", ".cfg.back"))
        rnd, fill = random.Random(1), None
        for attempt in range(3000):
            order = sorted(items, key=lambda x: -x[1] * (rnd.uniform(0.6, 1) if attempt else 1))
            fill, left_over = place(order, cfg_size)
            if not left_over:
                break
        else:
            free = sum(r["end"] - r["at"] for r in fill)
            sys.exit(f"pack: {left_over} does not fit; {free} bytes left in pieces")

        script = ["SECTIONS {"]
        for i, r in enumerate(fill):
            body = " ".join(f"KEEP(*({n}))" for n in r["names"])
            if i == 0:
                body = "KEEP(*(.cfg)) KEEP(*(.cfg.fx)) KEEP(*(.cfg.back)) " + body
            if body.strip():
                script.append(f"  .r{i} {r['start']:#x} : {{ {body} }}")
        script.append("  /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note*) }")
        script.append("}")
        ld = os.path.join(d, "pack.ld")
        open(ld, "w").write("\n".join(script) + "\n")
        elf = os.path.join(d, "ds4.elf")
        run("riscv64-unknown-elf-ld", "-m", "elf32lriscv", "--relax", "-T", ld, "--defsym=GET_CONT=0x1000A0FC",
            "--defsym=GET_SEND=0x1000A0A8", *objs, "-o", elf)

        # the linker must have put everything exactly where we planned, inside its region
        heads = {}
        for line in run("riscv64-unknown-elf-objdump", "-h", elf).splitlines():
            m = re.match(r"\s*\d+\s+(\.r\d+)\s+([0-9a-f]+)\s+([0-9a-f]+)", line)
            if m:
                heads[m.group(1)] = (int(m.group(3), 16), int(m.group(2), 16))
        for i, r in enumerate(fill):
            key = f".r{i}"
            if key not in heads:
                continue
            vma, size = heads[key]
            if vma != r["start"] or vma + size > r["end"]:
                sys.exit(f"pack: region {i} came out at {vma:#x}+{size:#x}, outside {r['start']:#x}-{r['end']:#x}")
            b = os.path.join(d, "r.bin")
            run("riscv64-unknown-elf-objcopy", "-O", "binary", "-j", key, elf, b)
            print(f"region {vma:#010x} {open(b, 'rb').read().hex()}")

        nm = {}
        for line in run("riscv64-unknown-elf-nm", elf).splitlines():
            p = line.split()
            if len(p) == 3:
                nm[p[2]] = int(p[0], 16)
        to = os.path.join(d, "tramp.o")
        te = os.path.join(d, "tramp.elf")
        tb = os.path.join(d, "tramp.bin")
        run("riscv64-unknown-elf-as", "-march=rv32im", "-mabi=ilp32", os.path.join(HERE, "tramp.S"), "-o", to)
        run("riscv64-unknown-elf-ld", "-m", "elf32lriscv", f"-Ttext={TRAMP_AT:#x}", "--defsym=SEND_LOGIC=0x54934",
            f"--defsym=DS4_REPORT={nm['ds4_report']:#x}", f"--defsym=OUT_HOOK={nm['out_hook']:#x}",
            f"--defsym=LED_HOOK={nm['led_hook']:#x}", f"--defsym=SPI_HOOK={nm['spi_hook']:#x}", to, "-o", te)
        run("riscv64-unknown-elf-objcopy", "-O", "binary", te, tb)
        print(f"tramp {TRAMP_AT:#x} {open(tb, 'rb').read().hex()}")
        for s in SYMS + ["CFG", "FX", "BACK"]:
            print(f"sym {s} {nm[s]:#010x}")
        free = sum(r["end"] - r["at"] for r in fill)
        print(f"free {free}", file=sys.stderr)


if __name__ == "__main__":
    main()
