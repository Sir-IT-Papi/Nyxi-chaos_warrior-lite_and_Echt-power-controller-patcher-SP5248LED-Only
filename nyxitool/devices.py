"""What is plugged in right now: sysfs on Linux, the storage and USB device lists on Windows.
Neither needs administrator rights."""
import glob
import sys

GAMEPAD_IDS = {("045e", "028e"): "Xbox mode", ("057e", "2009"): "Switch mode", ("0079", "181c"): "generic mode"}
NONE, NORMAL, UPDATE, RECOVERY = "none", "normal", "update", "recovery"


def _read(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except OSError:
        return ""


def mode(sysfs="/sys"):
    """(state, text) for the first controller found."""
    if sys.platform == "win32":
        return _mode_windows()
    if not sys.platform.startswith("linux"):
        return NONE, "Controller detection works on Linux and Windows only"
    for sb in glob.glob(sysfs + "/block/sd*"):
        v, m = _read(sb + "/device/vendor"), _read(sb + "/device/model")
        if v == "Generic" and m.startswith("Bootloader"):
            return RECOVERY, "Recovery mode (Generic Bootloader)"
        if v == "Gamepad" and m.startswith("Updater"):
            return UPDATE, "Update mode (Gamepad Updater)"
    for d in glob.glob(sysfs + "/bus/usb/devices/*"):
        ids = (_read(d + "/idVendor").lower(), _read(d + "/idProduct").lower())
        if ids in GAMEPAD_IDS:
            return NORMAL, f"Running normally on USB ({GAMEPAD_IDS[ids]})"
    return NONE, "No controller on USB"


def _mode_windows():
    try:
        import importlib.util
        import os
        spec = importlib.util.spec_from_file_location(
            "winstor", os.path.join(os.path.dirname(os.path.abspath(__file__)), "helpers", "winstor.py"))
        ws = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ws)
        for _path, v, p, _r, _rem in ws.drives():
            if v == "Generic" and p.startswith("Bootloader"):
                return RECOVERY, "Recovery mode (Generic Bootloader)"
            if v == "Gamepad" and p.startswith("Updater"):
                return UPDATE, "Update mode (Gamepad Updater)"
        for _inst, vid, pid, _ in ws.usb_devices():
            if (vid, pid) in GAMEPAD_IDS:
                return NORMAL, f"Running normally on USB ({GAMEPAD_IDS[(vid, pid)]})"
    except Exception as e:                      # detection must never take the app down
        return NONE, f"Controller detection failed ({e})"
    return NONE, "No controller on USB"
