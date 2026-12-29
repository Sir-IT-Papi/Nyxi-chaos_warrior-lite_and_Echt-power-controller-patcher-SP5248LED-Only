"""Run the controller helper scripts (updater and recovery) and stream their output.

Linux: sending the vendor SCSI commands needs root (the kernel filters them for normal users),
so the helpers run as root through pkexec using the system Python.
Windows: the helpers run inside the app (the packaged app has no separate Python), sending the
same commands through helpers/winstor.py; that needs the app to run as administrator.
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
HELPERS = {"updater": "gamepad_updater.py", "recovery": "bt_flash.py", "recmode": "recovery_mode.py"}
SUPPORTED = sys.platform.startswith("linux") or sys.platform == "win32"
IS_WIN = sys.platform == "win32"
_lock = threading.Lock()


def is_admin():
    if not IS_WIN:
        return os.geteuid() == 0
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (OSError, AttributeError):
        return False


def restart_as_admin():
    """Windows: start this app again with administrator rights (the user confirms). True if started."""
    import ctypes
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, ""
    else:
        exe, params = sys.executable, "-m nyxitool"
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, os.path.dirname(HERE), 1) > 32


def log_dir():
    base = os.environ.get("LOCALAPPDATA") if IS_WIN else None
    base = base or os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "nyxi-tool")


class _Lines(io.TextIOBase):
    """A stdout replacement that hands every finished line (or progress update) to on_line."""

    def __init__(self, on_line):
        self.on_line, self.buf = on_line, ""

    def writable(self):
        return True

    def write(self, s):
        self.buf += s
        while True:
            cut = min((i for i in (self.buf.find("\n"), self.buf.find("\r")) if i >= 0), default=-1)
            if cut < 0:
                break
            line, self.buf = self.buf[:cut], self.buf[cut + 1:]
            if line:
                self.on_line(line)
        return len(s)

    def flush(self):
        pass

    def close_out(self):
        if self.buf:
            self.on_line(self.buf)
            self.buf = ""


def _run_here(name, args, on_line, stdin_text):
    """Windows: run a helper in this process, as if started as a script. Returns its exit code."""
    import runpy
    import traceback
    path = os.path.join(HERE, "helpers", HELPERS[name])
    out = _Lines(on_line)
    with _lock:
        saved = sys.argv, sys.stdout, sys.stderr, sys.stdin, os.environ.get("NYXI_LOG_DIR")
        sys.argv = [path] + list(args)
        sys.stdout = sys.stderr = out
        sys.stdin = io.StringIO(stdin_text or "")
        os.environ["NYXI_LOG_DIR"] = log_dir()
        code = 0
        try:
            runpy.run_path(path, run_name="__main__")
        except SystemExit as e:
            if isinstance(e.code, str):
                print(e.code)
                code = 1
            else:
                code = e.code or 0
        except EOFError:
            print("(cancelled: no confirmation given)")
            code = 1
        except Exception:
            print(traceback.format_exc())
            code = 1
        finally:
            out.close_out()
            sys.argv, sys.stdout, sys.stderr, sys.stdin = saved[:4]
            if saved[4] is None:
                os.environ.pop("NYXI_LOG_DIR", None)
            else:
                os.environ["NYXI_LOG_DIR"] = saved[4]
    return code


def helper_dir():
    """Copy the helpers out of the app bundle so root can read them (AppImage mounts are per-user).

    A new private folder (mode 0700) is made for every run: the scripts run as root, so they must
    not come from a shared, predictable path that another user could have prepared."""
    d = tempfile.mkdtemp(prefix="nyxi-tool-helpers-")
    for f in list(HELPERS.values()) + ["winstor.py"]:   # recovery_mode.py loads the others from its folder
        shutil.copyfile(os.path.join(HERE, "helpers", f), os.path.join(d, f))
    return d


def system_python():
    for p in ("/usr/bin/python3", "/usr/local/bin/python3", "/bin/python3"):
        if os.path.exists(p):
            return p
    return shutil.which("python3")


def self_runnable():
    """The portable program can run the helpers itself (its own Python): a real file root can execute.
    Not inside an AppImage, whose mount only the user can read."""
    return getattr(sys, "frozen", False) and not os.environ.get("APPIMAGE") and os.path.isfile(sys.executable)


def install_hint(what):
    """The install command for a package on this distribution (python3, tk or polkit)."""
    names = {"pacman": {"python3": "python", "tk": "tk", "polkit": "polkit"},
             "apt": {"python3": "python3", "tk": "python3-tk", "polkit": "pkexec"},
             "dnf": {"python3": "python3", "tk": "python3-tkinter", "polkit": "polkit"},
             "zypper": {"python3": "python3", "tk": "python3-tk", "polkit": "polkit"},
             "xbps-install": {"python3": "python3", "tk": "python3-tkinter", "polkit": "polkit"},
             "apk": {"python3": "python3", "tk": "py3-tkinter", "polkit": "polkit"},
             "emerge": {"python3": "dev-lang/python", "tk": "dev-lang/tk", "polkit": "sys-auth/polkit"},
             "eopkg": {"python3": "python3", "tk": "python3-tkinter", "polkit": "polkit"}}
    verbs = {"pacman": "sudo pacman -S", "apt": "sudo apt install", "dnf": "sudo dnf install",
             "zypper": "sudo zypper install", "xbps-install": "sudo xbps-install", "apk": "sudo apk add",
             "emerge": "sudo emerge", "eopkg": "sudo eopkg install"}
    for pm, verb in verbs.items():
        if shutil.which(pm):
            return f"{verb} {names[pm][what]}"
    return f"install {what} with your package manager"


def linux_command(name, args, folder):
    """Command line that runs a helper with root rights."""
    if self_runnable():
        cmd = [sys.executable, "--run-helper", name] + list(args)
    else:
        py = system_python()
        if not py:
            raise RuntimeError(f"python3 was not found on this system; install it ({install_hint('python3')})")
        cmd = [py, "-I", "-u", os.path.join(folder, HELPERS[name])] + list(args)   # -I: ignore env and user site
    if os.geteuid() != 0:
        if not shutil.which("pkexec"):
            raise RuntimeError(f"pkexec was not found ({install_hint('polkit')}); or start this app with sudo")
        cmd = ["pkexec"] + cmd
    return cmd


def helper_main(name, args):
    """--run-helper NAME ARGS: run a bundled helper as this process's main script (the portable program
    started through pkexec). Exits with the helper's exit code."""
    import runpy
    if name not in HELPERS:
        sys.exit(f"unknown helper {name}")
    path = os.path.join(HERE, "helpers", HELPERS[name])
    sys.argv = [path] + list(args)
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    runpy.run_path(path, run_name="__main__")
    sys.exit(0)


def run(name, args, on_line, stdin_text=None):
    """Run a helper; call on_line(text) for every output line. Returns the exit code."""
    if IS_WIN:
        if not is_admin():
            raise RuntimeError("talking to the controller needs administrator rights on Windows: "
                               "use 'Restart as administrator' at the top of the app")
        on_line(f"$ {HELPERS[name]} " + " ".join(args))
        return _run_here(name, args, on_line, stdin_text)
    if not SUPPORTED:
        raise RuntimeError("talking to the controller directly works on Linux and Windows only")
    folder = helper_dir()
    try:
        cmd = linux_command(name, args, folder)
        on_line("$ " + " ".join(cmd))
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        try:
            if stdin_text is not None:
                proc.stdin.write(stdin_text)
            proc.stdin.close()
        except BrokenPipeError:                  # the helper ended early; its output says why
            pass
        for line in proc.stdout:
            on_line(line.rstrip("\n").replace("\r", ""))
        code = proc.wait()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if code in (126, 127) and cmd[0] == "pkexec":
        on_line("(the administrator password prompt was cancelled or failed)")
    return code


def open_file(path):
    """Open a file with the system's default handler (runs the updater .exe on Windows)."""
    if sys.platform.startswith("win"):
        os.startfile(path)                      # the Windows updater asks for rights itself
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
