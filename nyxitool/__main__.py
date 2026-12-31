"""Entry point: GUI by default, or headless commands.

    nyxi-tool                         start the app
    nyxi-tool build SOURCE OUT [--config settings.json] [--target chaos|ech]
    nyxi-tool defaults [--target chaos|ech|lite|es01]     print default settings as JSON
    nyxi-tool extract-code SOURCE OUT [--split]  write the decrypted firmware code (for study)
"""
import argparse
import json
import sys

from . import es01, features as F, fw, lite


def cli(argv):
    if argv[:1] == ["--run-helper"] and len(argv) >= 2:      # the portable program, started as root
        from . import runner
        runner.helper_main(argv[1], argv[2:])
    ap = argparse.ArgumentParser(prog="nyxi-tool")
    sub = ap.add_subparsers(dest="cmd")
    b = sub.add_parser("build", help="build an updater from the official one, without the GUI")
    b.add_argument("source", help="full backup of your controller (.bin, 1 MB), official updater .exe, or package .bin")
    b.add_argument("out", help="where to write the custom updater")
    b.add_argument("--config", help="settings JSON (saved with Save in the app)")
    b.add_argument("--target", choices=["chaos", "ech"])
    d = sub.add_parser("defaults", help="print the default settings")
    d.add_argument("--target", choices=["chaos", "ech", "lite", "es01"], default="chaos")
    x = sub.add_parser("extract-code", help="write the decrypted firmware code, e.g. to study it in Ghidra")
    x.add_argument("source", help="full backup (.bin, 1 MB), official updater .exe, or package .bin")
    x.add_argument("out", help="where to write the code (loads at 0x10000000)")
    x.add_argument("--split", action="store_true",
                   help="also write the three blocks that run from RAM (see tools/firmware-map)")
    a = ap.parse_args(argv)
    if a.cmd == "defaults":
        own = {"lite": lite, "es01": es01}.get(a.target)
        cfg = dict(own.default_config(), target=a.target) if own else F.default_config(a.target)
        print(json.dumps(cfg, indent=2))
        return 0
    if a.cmd == "extract-code":
        raw = open(a.source, "rb").read()
        if len(raw) == fw.FLASH_SIZE and b"FOT\x00" not in raw[:0x1000]:
            findings, plan = fw.check_backup(raw)
            if plan is None:
                print("[FAIL] backup not usable; take a new one from the controller")
                return 1
            src, _ = fw.package_from_backup(raw)
        else:
            src = fw.load(raw)
        code = fw.code_of(src)
        with open(a.out, "wb") as fh:
            fh.write(code)
        print(f"[ OK ] wrote {a.out}: {len(code)} bytes, {fw.identify(code)}")
        if a.split:
            import os
            base = os.path.splitext(a.out)[0]
            b1, b2, b3 = (0x3E00, 0x7E00, 0xA600) if lite.is_lite(src) or es01.is_es01(src) else (0x3C00, 0x7C00, 0xA000)
            for name, lo, hi in (("ram_14400", 0x200, b1), ("ram_50000", b1, b2), ("ram_54000", b2, b3)):
                with open(f"{base}_{name}.bin", "wb") as fh:
                    fh.write(code[lo:hi])
                print(f"[ OK ] wrote {base}_{name}.bin")
        return 0
    if a.cmd == "build":
        raw = open(a.source, "rb").read()
        if len(raw) == fw.FLASH_SIZE and b"FOT\x00" not in raw[:0x1000]:
            findings, plan = fw.check_backup(raw)
            for ok, msg in findings:
                print(f"   [{' OK ' if ok else 'FAIL'}] {msg}")
            if plan is None:
                print("[FAIL] backup not usable; take a new one from the controller")
                return 1
            src, _ = fw.package_from_backup(raw)
        else:
            src = fw.load(raw)
        own, key, name = ((lite, "lite", "Warrior Lite") if lite.is_lite(src) else
                          (es01, "es01", "ECHTPower ES01") if es01.is_es01(src) else (None, None, None))
        if own:
            cfg = own.default_config()
            if a.config:
                with open(a.config, encoding="utf-8") as fh:
                    raw_cfg = json.load(fh)
                if raw_cfg.get("target") != key:
                    raise fw.FirmwareError(f"these settings are for another controller, not the {name}")
                cfg.update({k: v for k, v in raw_cfg.items() if k in own.DEFAULTS})
            if a.target:
                raise fw.FirmwareError(f"--target is only for the Chaos/ECHTPower; this is {name} firmware")
        else:
            cfg = F.load_config(a.config) if a.config else F.default_config(a.target or "chaos")
            if a.target:
                cfg["target"] = a.target
        code, undone = (own or F).to_stock(fw.code_of(src))
        build = fw.identify(code)
        print(f"source: {build}" + (" (changes from an earlier build undone)" if undone else ""))
        if own:
            if build is None:
                raise fw.FirmwareError(f"this {name} version is untested; the command line builds on "
                                       f"{'1.69 and 1.71' if key == 'lite' else '1.17'} only")
            (new, changes), ver = own.apply(code, cfg)[:2], own.version_number(own.normalize(cfg))
            model = fw.MODEL_LITE if key == "lite" else fw.MODEL_ES01
        else:
            new, ver, model, changes = F.apply(code, cfg)
        for addr, n, what in changes:
            print(f"   change {addr:#010x} ({n:3d} bytes): {what}")
        pkg = fw.rebuild(src, new, model, ver, own_startup=cfg.get("turbo_recovery", False),
                         stamp=int(__import__("time").time()))
        bad = [m for ok, m in fw.verify(pkg) if not ok]
        if bad or fw.code_of(pkg) != new:
            print("[FAIL] checks failed:", bad)
            return 1
        open(a.out, "wb").write(pkg.container if pkg.is_exe else pkg.data)
        print(f"[ OK ] wrote {a.out}: {fw.MODELS[model]}, version {fw.vstr(ver)}, every check passed")
        return 0
    try:
        from .gui import main
        main()
    except Exception:
        startup_failed()
        return 1
    return 0


def startup_failed():
    """The app was started from a menu or file manager, where errors are invisible: save and show them."""
    import os, shutil, subprocess, traceback
    text = traceback.format_exc()
    d = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "nyxi-tool")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "startup-error.log")
    with open(path, "w") as f:
        f.write(text)
    sys.stderr.write(text)
    msg = f"NYXI Chaos Tool could not start.\n\n{text.strip().splitlines()[-1]}\n\nDetails: {path}"
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk(); root.withdraw(); messagebox.showerror("NYXI Chaos Tool", msg); root.destroy()
        return
    except Exception:
        pass
    for cmd in (["kdialog", "--error", msg], ["zenity", "--error", "--text", msg],
                ["notify-send", "NYXI Chaos Tool", msg]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd)
            return


def main():
    try:
        sys.exit(cli(sys.argv[1:]))
    except fw.FirmwareError as e:
        print(f"[FAIL] {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
