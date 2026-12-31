"""Desktop app (Tkinter). Looks: theme.py. Shared parts: ui_parts.py. The ES01's pages: gui_es01.py."""
import datetime
import hashlib
import json
import os
import queue
import re
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__, devices, es01, features as F, fw, lite, ringfx, runner, theme, trial
from .gui_es01 import Es01Pages
from .ui_parts import (BLINK_KEYS, BLINK_LABELS, FX_KEYS, FX_LABELS, PresetEditor, RingPreview, Swatch)

IS_LINUX = sys.platform.startswith("linux")
IS_WIN = sys.platform == "win32"
CAN_TALK = runner.SUPPORTED           # Linux (pkexec) and Windows (administrator)
MODE_LABELS = {"xbox": "Xbox (XInput)", "switch": "Switch (Pro Controller)", "generic": "Generic (DInput)"}
PS4_LABEL = "PS4 (DualShock 4)"      # shown for the generic mode when PS4 mode is ticked
MODE_BY_NUMBER = {1: "Generic", 2: "Xbox", 6: "Switch"}
PROFILE_LABELS = {"xbox": "Xbox", "switch": "Switch", "generic": "Generic"}
NOT_USED = "Not used"



RATE_LABELS = {200: "200 Hz (default)", 100: "100 Hz (busy Bluetooth links)"}
BACK_LABELS = {"stock": "Stock (KeyLinker / macros)", "none": "Off (does nothing)"}
BACK_LABELS.update({k: lab for k, lab, _, _ in F.BACK_TARGETS})
LIGHTBAR_LABELS = {"follow": "follows ring brightness", "full": "full brightness", "half": "half brightness",
                   "quarter": "quarter brightness", "off": "off (keep ring colours)"}
IDLE_LABELS = {"stock": "after 5 minutes (stock)", "10": "after 10 minutes", "15": "after 15 minutes",
               "30": "after 30 minutes", "60": "after 1 hour", "never": "never"}

DEAD_LABELS = {"stock": "stock (about 17-21 % of the travel)", "8": "8 %", "4": "4 % (recommended)", "2": "2 %",
               "0": "none"}
FULL_LABELS = {"stock": "stock (1.71: about 80 %, 1.69: about 60 %)", "90": "90 % of the travel",
               "95": "95 % of the travel (recommended)", "98": "98 % of the travel"}
LITE_IDLE = {"stock": "after 5 minutes (stock)", 10: "after 10 minutes", 15: "after 15 minutes",
             30: "after 30 minutes", 60: "after 1 hour", 0: "never"}
LITE_BACK = dict(BACK_LABELS)
LITE_FX = {"static": "One colour", "breathe": "Breathe", "cycle": "Colour cycle (steps)", "fade": "Colour cycle (fade)",
           "rainbow": "Rainbow", "strobe": "Strobe", "heartbeat": "Heartbeat", "candle": "Candle"}
LITE_SPEED = {1: "very slow", 2: "slow", 3: "medium", 4: "fast", 5: "very fast"}
DISCLAIMER = ("NYXI Chaos and ECHTPower changes are built on ECHTPower firmware 1.05 (NYXI's original Chaos firmware is "
              "converted to it automatically). Warrior Lite changes are built and tested on NYXI firmware 1.69 and 1.71. "
              "Patching any other version is experimental: some options may be missing or may not work. Always make a "
              "backup first, so you can restore your original firmware. Use at your own risk.")
LITE_MODES = {"generic": "Generic", "xbox": "Xbox", "xbox2": "Xbox, second", "switch": "Switch"}
MODE_BTNS = {None: "Off", **{k: lab for k, lab, _, _ in F.BACK_TARGETS if k in lite.MODE_KEYS}}
RECON_LABELS = {"home": "Home + mode button", "capture": "Capture + mode button + sync",
                "both": "both of these", "off": "off (Home: last device only)"}
SHAPE_LABELS = {"round": "Round (recommended)", "gate": "Round, for a GameCube gate",
                "stock": "Stock (1.71: square, 1.69: uneven)"}
# Chaos and ECHTPower
C_SHAPE_LABELS = {"round": "Round (recommended)", "stock": "Stock (KeyLinker's settings)"}
C_DEAD_LABELS = {"12": "12 %", "8": "8 % (about stock)", "4": "4 %", "2": "2 %", "0": "none"}
C_FULL_LABELS = {"80": "80 % of the travel", "90": "90 % of the travel", "95": "95 % of the travel (recommended)",
                 "98": "98 % of the travel"}
NAME_HINT = ("Shown over Bluetooth; unticked modes keep the stock name (Switch \"Pro Controller\", PS4 \"Wireless Controller\"). "
             "PCs and phones still see the same kind of controller. Caution: a real Switch console may look for \"Pro "
             "Controller\", so it may not accept a renamed Switch mode (untested). To see a new name, remove the controller "
             "from the device's Bluetooth list and pair again.")


SHORTCUTS = (
    "\u2022 Hold Turbo (gear button), push the right stick up or down: rapid-fire speed.\n"
    "\u2022 Hold Turbo (gear button) 3 seconds: clear all rapid-fire buttons.\n"
    "\u2022 On USB, hold + and \u2212 for 3 seconds: change between the wired PC modes.\n"
    "\u2022 Hold L and the left stick click for 3 seconds: reset the controller's settings.\n"
    "\u2022 The three small lights above Home are not battery lights: Turbo in the middle, the back buttons' macros on "
    "both sides.")
CONTROLLERS = {"chaos": "NYXI Chaos", "ech": "ECHTPower Pro", "lite": "NYXI Warrior Lite", "es01": "ECHTPower ES01"}
FAMILY = {"chaos": "chaos", "ech": "chaos", "lite": "lite", "es01": "es01"}
# the option tabs of each controller family
TABS = {"chaos": (("modes", "Modes and names"), ("features", "New features / fixes"), ("sticks", "Sticks"),
                  ("lights", "Lights")),
        "lite": (("l_modes", "Modes and names"), ("l_fixes", "Fixes and shortcuts"), ("l_controls", "Sticks and buttons"),
                 ("l_light", "Light and power")),
        "es01": Es01Pages.ES_PAGES}


class ChaosPresets:
    """What the preset editor needs to know about the Chaos and ECHTPower Pro."""
    kind, leds, title = "chaos", 4, "Preset"
    led_names = ("LED 1", "LED 2", "LED 3", "LED 4")

    def __init__(self, app):
        self.app = app

    def pl(self):
        return self.app.cfg["preset_leds"]

    def base(self, k):
        return self.app.cfg["palette"][k]

    def enable(self, k):
        self.app.pl_vars[k].set(True)

    def changed(self, k):
        self.app.fx_sims[k] = ringfx.FxState()          # start the preview afresh
        self.app._pl_changed()

    def preview(self, parent):
        return RingPreview(parent, size=34, gap=14)

    @staticmethod
    def halves(leds):
        return leds[:1] * 2 + leds[2:3] * 2


class App(Es01Pages):
    def __init__(self, root):
        self.root = root
        root.title("NYXI Chaos Tool")
        root.geometry("1120x860")
        root.minsize(960, 700)
        self.cfg = F.default_config("chaos")
        self.lite_cfg = lite.default_config()
        self.es_cfg = es01.default_config()
        self.source = self.code = self.built = self.built_path = None
        self.src_label = "none opened"
        self.family = "chaos"               # whose tabs are shown: "chaos" (also ECHTPower), "lite" or "es01"
        self.trial = None                   # untested version: {"missing", "sha", "version"}
        self.untested_path = None
        self.loaded = {}                    # firmware opened for the other family, kept while it isn't shown
        self.busy = False
        self.q = queue.Queue()
        self.page_now = "start"
        self.l_widgets, self.e_widgets, self.editors, self.helps = {}, {}, {}, []
        st = self._app_state()
        self.theme = theme.Theme(root)
        self.theme_var = tk.StringVar(value=st.get("theme") if st.get("theme") in theme.THEMES else theme.DEFAULT)
        self.full_help = tk.BooleanVar(value=bool(st.get("full_help")))
        self.theme.use(self.theme_var.get())
        self._build_ui()
        self.theme.paint(root)
        self._load_cfg_into_ui()
        last = self._app_state().get("controller")
        if last in CONTROLLERS and last != "chaos":
            self.target_var.set(last)
            self.on_target()
        self._show_family()
        self.show_page("start")
        root.after(100, self._drain)
        self.log(f"Started {datetime.datetime.now():%Y-%m-%d %H:%M}, version {__version__}.")
        root.after(300, self._offer_newest)

    def _offer_newest(self):
        newest = self.newest_firmware()
        last = self._app_state().get("last_source")
        if last and os.path.exists(last) and (not newest or os.path.getmtime(last) > os.path.getmtime(newest)):
            newest = last
        if not newest:
            return
        when = datetime.datetime.fromtimestamp(os.path.getmtime(newest)).strftime("%Y-%m-%d %H:%M")
        kind = {"backup": "backup", "package": "firmware build", "updater": "updater"}.get(
            self.firmware_kind(newest), "file")
        if messagebox.askyesno("Open firmware", f"Open your latest {kind}?\n\n{os.path.basename(newest)}\n"
                               f"({when}, in {os.path.dirname(newest)})"):
            self.work("Opening firmware source", lambda: self.load_source(newest))

    # ------------------------------------------------------------ remembered state
    @staticmethod
    def _state_path():
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        if sys.platform == "win32":
            base = os.environ.get("APPDATA", base)
        return os.path.join(base, "nyxi-tool", "app.json")

    def _app_state(self):
        try:
            with open(self._state_path()) as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def _remember(self, **kv):
        st = self._app_state()
        st.update(kv)
        try:
            os.makedirs(os.path.dirname(self._state_path()), exist_ok=True)
            with open(self._state_path(), "w") as fh:
                json.dump(st, fh, indent=1)
        except OSError:
            pass

    @staticmethod
    def app_dir():
        """The folder the app lives in; builds and backups are kept there."""
        if os.environ.get("APPIMAGE"):
            d = os.path.dirname(os.environ["APPIMAGE"])
        elif getattr(sys, "frozen", False):
            d = os.path.dirname(sys.executable)
        else:
            d = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if not os.access(d, os.W_OK):
            d = os.path.join(os.path.expanduser("~"), "NYXI Chaos Tool")
            os.makedirs(d, exist_ok=True)
        return d

    @staticmethod
    def firmware_kind(path):
        """'backup', 'package' or 'updater' for files this app can open, else None (cheap check)."""
        try:
            size = os.path.getsize(path)
            with open(path, "rb") as fh:
                head = fh.read(4)
                if size == fw.FLASH_SIZE and head != b"FOT\x00":
                    return "backup"
                if head == b"FOT\x00":
                    return "package"
                if head[:2] == b"MZ" and size < 8 * 1024 * 1024:
                    fh.seek(0)
                    return "updater" if b"FOT\x00" in fh.read() else None
        except OSError:
            pass
        return None

    def newest_firmware(self):
        d = self.app_dir()
        found = []
        for n in os.listdir(d):
            path = os.path.join(d, n)
            if n.lower().endswith((".bin", ".exe")) and os.path.isfile(path) and \
                    os.path.abspath(path) != os.path.abspath(sys.executable) and self.firmware_kind(path):
                found.append((os.path.getmtime(path), path))
        return max(found)[1] if found else None

    def is_lite(self):
        return self.family == "lite"

    def is_es(self):
        return self.family == "es01"

    def _read_family(self):
        """The settings on the pages of the selected controller."""
        return self._read_lite_ui() if self.is_lite() else self._read_es_ui() if self.is_es() else self._read_ui()

    def _selected(self):
        """The controller the shown pages belong to (a CONTROLLERS key)."""
        return self.chaos_target if self.family == "chaos" else self.family

    def _show_family(self):
        """Show the tabs of the selected controller, and only those."""
        for key in [k for tabs in TABS.values() for k, _ in tabs] + ["build"]:
            self.nav[key].pack_forget()
        for key in [k for k, _ in TABS[self.family]] + ["build"]:
            self.nav[key].pack(fill="x", pady=2)
        self.ver_entry.config(textvariable={"lite": self.l_ver, "es01": self.e_ver}.get(self.family, self.ver_var))
        if any(self.page_now == k for fam, tabs in TABS.items() if fam != self.family for k, _ in tabs):
            self.show_page(TABS[self.family][0][0])
        ready = "normal" if self.built else "disabled"
        self.save_btn.config(state=ready)
        self.flash_btn.config(state=ready)
        self.both_btn.config(state="normal" if self.source and CAN_TALK else "disabled")
        self._show_trial()
        self._steps()

    def _show_trial(self):
        """Untested version loaded: what is missing, and the safe first flash. Else the card is hidden."""
        t = self.trial
        for fam, groups in (("lite", self.l_widgets), ("es01", self.e_widgets)):
            gone = set(t["missing"]) if t and self.family == fam else set()
            for opt, widgets in groups.items():
                for w in widgets:
                    self._enable(w, opt not in gone)
        self._lite_labels()
        if not t:
            self.trial_card.outer.pack_forget()
            return
        self.trial_card.outer.pack(fill="x", pady=(0, 12), before=self.build_card.outer)
        names = [self._option_names()[o] for o in t["missing"]] if self.family != "chaos" else trial.names(t["missing"])
        self.trial_text.set(
            f"Version {t['version']} has not been tested with this tool. "
            + ("Every option has a clear match in it." if not names else
               "Not available on it, and left out of the build: " + ", ".join(names) + ".")
            + "\n\n1. Build and flash now: this first build only adds recovery mode (hold " + self._recovery_key() + ").\n2. Check that the controller starts. Then hold that while plugging it in: the app must show "
              "recovery mode under \"Plugged in now\".\n3. Tick the box, then build and flash again with your options. "
              "If something does not work, restore your backup from recovery mode.")
        self.trial_ok.set(t["sha"] in self._app_state().get("recovery_checked", []))

    def _option_names(self):
        return es01.OPTION_NAMES if self.is_es() else lite.OPTION_NAMES

    def _recovery_key(self):
        return {"lite": "the gear button"}.get(self.family, "Turbo")

    def _enable(self, w, on):
        try:
            w.state(["!disabled"] if on else ["disabled"])
        except (tk.TclError, AttributeError):
            pass
        for c in w.winfo_children():
            self._enable(c, on)

    def _trial_checked(self):
        done = [x for x in self._app_state().get("recovery_checked", []) if x != self.trial["sha"]]
        self._remember(recovery_checked=done + [self.trial["sha"]] if self.trial_ok.get() else done)

    def _allow_untested(self):
        self._remember(allow_untested=self.allow_var.get())
        if self.allow_var.get() and self.untested_path and not self.busy:
            path = self.untested_path
            self.work("Opening firmware source", lambda: self.load_source(path))

    def _switch_family(self, family):
        """Put the firmware opened for one family aside and bring back the other's (any thread)."""
        if family != self.family:
            self.loaded[self.family] = (self.source, self.code, self.built, self.built_path, self.src_label,
                                        self.trial)
            self.family = family
            self.source, self.code, self.built, self.built_path, self.src_label, self.trial = self.loaded.pop(
                family, (None, None, None, None, "none opened", None))

    def _select_loaded(self):
        """The firmware just opened decides which controller is selected."""
        self.target_var.set(self._selected())
        self._remember(controller=self.target_var.get())
        self._show_family()

    def _set_label(self, text):
        self.src_label = text
        self.src_var.set(text)

    # ------------------------------------------------------------ look
    def set_theme(self, name=None):
        name = name or self.theme_var.get()
        self.theme_var.set(name)
        self.theme.use(name)
        self.theme.paint(self.root)
        self._remember(theme=name)
        if hasattr(self, "tiles"):
            self._mark_tile()

    def _toggle_help(self):
        """Explanations next to every option, or only behind the "?"."""
        self._remember(full_help=self.full_help.get())
        for label, pack in self.helps:
            (label.pack(**pack) if self.full_help.get() else label.pack_forget())

    def _help(self, parent, text, after, indent=0):
        """A "?" with the explanation. Returns the label that shows the text in full if that is turned on."""
        long = ttk.Label(parent, text=text, style="Hint.TLabel", wraplength=700, justify="left")
        q = ttk.Label(after, text=" ? ", style="Help.TLabel", cursor="question_arrow")
        q.pack(side="left", padx=(8, 0))
        theme.Tip(q, lambda: long.cget("text"), self.theme)
        pack = {"anchor": "w", "padx": (indent, 0), "pady": (0, 4), "after": after}
        self.helps.append((long, pack))
        if self.full_help.get():
            long.pack(**pack)
        return long

    # ------------------------------------------------------------ layout
    def _build_ui(self):
        r = self.root
        outer = ttk.Frame(r)
        outer.pack(fill="both", expand=True)

        side = ttk.Frame(outer, padding=(14, 10))
        side.theme_part = "Side."
        side.pack(side="left", fill="y")
        ttk.Label(side, text="NYXI Chaos Tool", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(side, text=f"version {__version__}", style="Sub.TLabel").pack(anchor="w")
        ttk.Label(side, text="CONTROLLER", style="Section.TLabel").pack(anchor="w", pady=(8, 2))
        self.target_var = tk.StringVar(value="chaos")
        self.chaos_target = "chaos"
        for value, text in CONTROLLERS.items():
            ttk.Radiobutton(side, text=text, value=value, variable=self.target_var,
                            command=self.on_target).pack(anchor="w")
        self.nav = {}
        for section, items in (("START", (("start", "Get started"),)),
                               ("SETTINGS", tuple(p for tabs in TABS.values() for p in tabs) + (("build", "Build and flash"),)),
                               ("TOOLS", (("recovery", "Backup and recovery"), ("look", "Appearance")))):
            ttk.Label(side, text=section, style="Section.TLabel").pack(anchor="w", pady=(8, 2))
            box = ttk.Frame(side)
            box.pack(fill="x")
            for key, label in items:
                b = ttk.Button(box, text=label, style="Nav.TButton", command=lambda k=key: self.show_page(k))
                b.pack(fill="x")
                self.nav[key] = b
        bottom = ttk.Frame(side)
        bottom.pack(side="bottom", fill="x")
        ttk.Label(bottom, text="FIRMWARE", style="Section.TLabel").pack(anchor="w", pady=(6, 1))
        self.src_var = tk.StringVar(value="none opened")
        ttk.Label(bottom, textvariable=self.src_var, wraplength=196, style="Sub.TLabel").pack(anchor="w", pady=(0, 6))
        ttk.Button(bottom, text="Open firmware\u2026", command=self.open_source).pack(fill="x")
        vf = self.ver_row = ttk.Frame(bottom)
        vf.pack(anchor="w", pady=(6, 4))
        ttk.Label(vf, text="Build version").pack(side="left")
        self.ver_var, self.l_ver, self.e_ver = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.ver_entry = ttk.Entry(vf, textvariable=self.ver_var, width=6)
        self.ver_entry.pack(side="left", padx=8)
        ttk.Label(bottom, text="Your settings, as a file", style="Hint.TLabel").pack(anchor="w", pady=(0, 3))
        two = ttk.Frame(bottom)
        two.pack(fill="x")
        ttk.Button(two, text="Load\u2026", command=self.load_settings).pack(side="left", fill="x", expand=True)
        ttk.Button(two, text="Save\u2026", command=self.save_settings).pack(side="left", fill="x", expand=True, padx=(6, 0))

        main = ttk.Frame(outer)
        main.pack(side="left", fill="both", expand=True)
        self.pages_holder = ttk.Frame(main, padding=(18, 14))
        self.wrapped = {}
        self.pages_holder.bind("<Configure>", self._wrap)
        self.pages = {}
        for key, builder in (("start", self._page_start), ("modes", self._page_modes),
                             ("features", self._page_features), ("sticks", self._page_sticks), ("lights", self._page_lights),
                             ("l_modes", self._page_l_modes), ("l_fixes", self._page_l_fixes), ("l_controls", self._page_l_controls),
                             ("l_light", self._page_l_light),
                             ("e_modes", self._page_e_modes), ("e_fixes", self._page_e_fixes), ("e_lights", self._page_e_lights),
                             ("e_power", self._page_e_power),
                             ("build", self._page_build), ("recovery", self._page_recovery), ("look", self._page_look)):
            f = ttk.Frame(self.pages_holder)
            builder(f)
            self.pages[key] = f

        # status bar and fold-away log, at the bottom
        bar = ttk.Frame(main, padding=(18, 8, 18, 10))
        bar.theme_part = "Side."
        bar.pack(side="bottom", fill="x")
        self.dot = tk.Canvas(bar, width=12, height=12, highlightthickness=0, bd=0)
        self.dot_id = self.dot.create_oval(1, 1, 11, 11, width=0, fill="#888888")
        self.dot.pack(side="left", padx=(0, 7))
        self.dev_text = tk.StringVar(value="\u2026")
        ttk.Label(bar, textvariable=self.dev_text).pack(side="left")
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(bar, textvariable=self.status_var, style="Sub.TLabel").pack(side="left", padx=18)
        self.log_btn = ttk.Button(bar, text="Show log", command=self.toggle_log)
        self.log_btn.pack(side="right")
        self.logframe = ttk.Frame(main, padding=(18, 8, 18, 0))
        lb = ttk.Frame(self.logframe)
        lb.pack(side="bottom", fill="x", pady=(6, 8))
        ttk.Button(lb, text="Save log\u2026", command=self.save_log).pack(side="left")
        ttk.Button(lb, text="Clear", command=self.clear_log).pack(side="left", padx=6)
        self.log_shown = False
        self.logbox = tk.Text(self.logframe, height=9, wrap="word", state="disabled", relief="flat", bd=0,
                              font=("TkFixedFont", 9), highlightthickness=0, padx=10, pady=8)
        sb = ttk.Scrollbar(self.logframe, orient="vertical", command=self.logbox.yview)
        self.logbox.config(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.logbox.pack(side="left", fill="both", expand=True)
        self.pages_holder.pack(side="top", fill="both", expand=True)

    def page_header(self, f, title, sub):
        ttk.Label(f, text=title, style="Title.TLabel").pack(anchor="w")
        ttk.Label(f, text=sub, style="Sub.TLabel", wraplength=760, justify="left").pack(anchor="w", pady=(2, 12))

    def scroll_area(self, parent):
        """A vertically scrolling frame filling the rest of a page (for pages taller than the window)."""
        outer = ttk.Frame(parent)
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, highlightthickness=0, borderwidth=0)
        gutter = ttk.Frame(outer, width=12)         # fixed width, so that showing the bar never changes the layout
        bar = ttk.Scrollbar(gutter, orient="vertical", command=canvas.yview)

        def moved(lo, hi):
            bar.set(lo, hi)
            if float(lo) <= 0 and float(hi) >= 1:
                bar.place_forget()
            else:
                bar.place(relx=1, x=0, y=0, anchor="ne", relheight=1)
        inner = ttk.Frame(canvas)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=moved)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        gutter.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        def wheel(e):
            if canvas.yview() != (0.0, 1.0):
                canvas.yview_scroll(-1 if (e.num == 4 or e.delta > 0) else 1, "units")
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            outer.bind_all(seq, lambda e: wheel(e) if str(e.widget).startswith(str(outer)) else None, add="+")
        return inner

    def _admin_note(self, parent):
        """Windows without administrator rights: say so, with a button to restart the app elevated."""
        if not IS_WIN or runner.is_admin():
            return
        row = ttk.Frame(parent)
        row.pack(anchor="w", pady=(8, 0))
        ttk.Label(row, text="Talking to the controller needs administrator rights.", style="Bad.TLabel").pack(
            side="left")
        ttk.Button(row, text="Restart as administrator", command=self._restart_admin).pack(side="left", padx=10)

    def _restart_admin(self):
        if runner.restart_as_admin():
            self.root.destroy()

    def card(self, parent, title, help_text="", **pack):
        """A titled box. Returns the frame for its contents; .outer is the box itself."""
        outer = ttk.Frame(parent, style="Card.Outer.TFrame", padding=(16, 12, 16, 14))
        outer.theme_part = "Card."
        outer.pack(fill="x", pady=(0, 12), **pack)
        head = ttk.Frame(outer)
        head.pack(anchor="w", pady=(0, 8))
        ttk.Label(head, text=title, style="Head.TLabel").pack(side="left")
        if help_text:
            self._help(outer, help_text, head)
        c = ttk.Frame(outer)
        c.pack(fill="x")
        c.outer = outer
        return c

    def show_page(self, key):
        for k, f in self.pages.items():
            f.pack_forget()
            self.nav[k].config(style="Nav.TButton")
        if self.page_now != key and self.busy is False:
            self.root.focus_set()
        self.pages[key].pack(fill="both", expand=True)
        self.page_now = key
        self.nav[key].config(style="NavOn.TButton")
        self.root.after_idle(self._wrap)

    def _wrap(self, _e=None):
        """Let long texts wrap earlier when the window is narrow."""
        holder = self.pages_holder
        width = holder.winfo_width()
        if width == self.wrapped.get(self.page_now) or width < 50:
            return
        self.wrapped[self.page_now] = width
        todo = list(self.pages[self.page_now].winfo_children())
        while todo:
            w = todo.pop()
            todo += w.winfo_children()
            if w.winfo_class() == "TLabel":
                full = getattr(w, "full_wrap", None)
                if full is None:
                    full = w.full_wrap = int(str(w.cget("wraplength")) or 0)
                if full:
                    left = w.winfo_rootx() - holder.winfo_rootx() if w.winfo_ismapped() else 40
                    w.configure(wraplength=max(200, min(full, width - left - 48)))

    def toggle_log(self):
        if self.log_shown:
            self.logframe.pack_forget()
            self.log_btn.config(text="Show log")
        else:
            self.logframe.pack(side="bottom", fill="both", before=self.pages_holder)
            self.log_btn.config(text="Hide log")
        self.log_shown = not self.log_shown

    # ------------------------------------------------------------ pages
    def _page_start(self, f):
        self.page_header(f, "Get started", "First a backup of your controller's own firmware, then your settings "
                         "are built into that firmware. No download needed for the NYXI Chaos (original firmware "
                         "or a build from this app), ECHTPower 1.05, Warrior Lite 1.69 and 1.71, and ES01 1.17.")
        f = self.scroll_area(f)
        st = "normal" if CAN_TALK else "disabled"
        self.step_vars = [tk.StringVar() for _ in range(3)]
        c = self.card(f, "Step 1: recovery mode")
        ttk.Label(c, wraplength=740, justify="left", text=(
            "Turn the controller off, hold L3 and plug it in (update mode), then press the button. The "
            "controller restarts in recovery mode by itself.")).pack(anchor="w")
        row = ttk.Frame(c)
        row.pack(anchor="w", pady=(10, 0))
        self.start_enter_btn = ttk.Button(row, text="Start recovery mode", command=self.rec_enter, state=st, style="Accent.TButton")
        self.start_enter_btn.pack(side="left")
        ttk.Label(row, textvariable=self.step_vars[0], style="Sub.TLabel").pack(side="left", padx=12)
        row = ttk.Frame(c)
        row.pack(anchor="w", pady=(8, 0))
        self.inst_btn = ttk.Button(row, text="Show installed version", command=self.read_info, state=st)
        self.inst_btn.pack(side="left")
        self.inst_var = tk.StringVar(value="reads it from the controller in update mode; changes nothing")
        ttk.Label(row, textvariable=self.inst_var, style="Sub.TLabel", wraplength=560, justify="left").pack(side="left", padx=12)

        c = self.card(f, "Step 2: back up")
        ttk.Label(c, wraplength=740, justify="left", text=(
            "Saves a full backup of the controller (keep it somewhere safe), makes the controller start "
            "normally again, and opens the backup here.")).pack(anchor="w")
        row = ttk.Frame(c)
        row.pack(anchor="w", pady=(10, 0))
        self.start_dump_btn = ttk.Button(row, text="Back up and restart firmware…", command=self.rec_backup,
                                         state=st)
        self.start_dump_btn.pack(side="left")
        ttk.Label(row, textvariable=self.step_vars[1], style="Sub.TLabel").pack(side="left", padx=12)

        c = self.card(f, "Step 3: your settings, then build and flash")
        ttk.Label(c, wraplength=740, justify="left", text=(
            "The settings already in your firmware are filled in. Change what you like on the settings "
            "pages, then Build and flash with the controller in update mode.")).pack(anchor="w")
        row = ttk.Frame(c)
        row.pack(anchor="w", pady=(10, 0))
        self.start_go_btn = ttk.Button(row, text="Go to settings", state="disabled",
                                       command=lambda: self.show_page(TABS[self.family][0][0]))
        self.start_go_btn.pack(side="left")
        ttk.Label(row, textvariable=self.step_vars[2], style="Sub.TLabel").pack(side="left", padx=12)

        c = self.card(f, "Already have a backup?")
        row = ttk.Frame(c)
        row.pack(anchor="w")
        ttk.Button(row, text="Open backup or firmware…", command=self.open_source).pack(side="left")
        ttk.Label(c, style="Hint.TLabel", wraplength=740, justify="left", text=(
            "A full backup (.bin, 1 MB) made by this app, or an official updater (.exe): ECHTPower 1.05 for the "
            "Chaos and ECHTPower, NYXI's Warrior 1.71 for the Warrior Lite (recommended for older Lite versions: it "
            "also brings NYXI's own improvements).")
                  ).pack(anchor="w", pady=(8, 0))
        self.allow_var = tk.BooleanVar(value=bool(self._app_state().get("allow_untested")))
        ttk.Checkbutton(c, text="Allow patching untested versions (experimental)", variable=self.allow_var,
                        command=self._allow_untested).pack(anchor="w", pady=(10, 0))
        ttk.Label(c, style="Hint.TLabel", wraplength=740, justify="left", text=DISCLAIMER).pack(anchor="w", pady=(4, 0))
        self._admin_note(c)
        self._steps()

    def _steps(self):
        state, _ = devices.mode()
        have = self.source is not None
        self.step_vars[0].set("" if have else ("ready: controller in update mode" if state == devices.UPDATE
                                               else "waiting for the controller in update mode"))
        self.step_vars[1].set("" if have else ("ready: controller in recovery mode" if state == devices.RECOVERY
                                               else "after step 1"))
        self.step_vars[2].set(f"firmware loaded: {self.src_var.get().splitlines()[0]}" if have else "after step 2")
        if CAN_TALK:
            self.start_enter_btn.config(state="normal" if state == devices.UPDATE else "disabled")
            self.inst_btn.config(state="normal" if state == devices.UPDATE else "disabled")
            self.start_dump_btn.config(state="normal" if state == devices.RECOVERY else "disabled")
        self.start_go_btn.config(state="normal" if have else "disabled")

    def _page_modes(self, f):
        self.page_header(f, "Modes and names", "Which mode the controller picks when pairing starts, and the "
                         "names it shows. These are written into the firmware when you build.")
        f = self.scroll_area(f)
        po = self.card(f, "Which button starts which mode (hold it and press sync)")
        self.ds4_var = tk.BooleanVar()
        ttk.Checkbutton(po, text="PS4 controller in place of Generic (DInput)", variable=self.ds4_var,
                        command=self._ps4_toggled).grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(po, style="Hint.TLabel", wraplength=720, justify="left", text=(
            "Every button set to Generic then starts the controller as a DualShock 4 \"Wireless Controller\": "
            "PlayStation icons, gyro, rumble, battery, and games can colour the ring like a light bar. For PCs, "
            "Steam and Android; PlayStation consoles will not accept it. Pair again after flashing.")
                  ).grid(row=1, column=0, columnspan=4, sticky="w", padx=(26, 0), pady=(0, 10))
        self.mode_btn, self.mode_btn_cb, self.mode_name = {}, {}, {}
        for r, m in enumerate(("xbox", "switch", "generic")):
            self.mode_name[m] = ttk.Label(po, text=MODE_LABELS[m])
            self.mode_name[m].grid(row=2 + r, column=0, sticky="w", pady=4)
            v = self.mode_btn[m] = tk.StringVar(value=NOT_USED)
            cb = self.mode_btn_cb[m] = ttk.Combobox(po, textvariable=v, state="readonly", width=22)
            cb.grid(row=2 + r, column=1, sticky="w", padx=(14, 0))
            cb.bind("<<ComboboxSelected>>", lambda _e: self._mode_values())
        ttk.Label(po, text="Sync alone (hold 3 seconds)").grid(row=5, column=0, sticky="w", pady=(10, 4))
        self.none_var = tk.StringVar()
        self.none_cb = ttk.Combobox(po, textvariable=self.none_var, state="readonly", width=22)
        self.none_cb.grid(row=5, column=1, sticky="w", padx=(14, 0), pady=(10, 4))
        ttk.Label(po, style="Hint.TLabel", wraplength=720, justify="left", text=(
            "A button that is in use is not offered for the other modes. * not yet tried on a controller. L3 is left out: "
            "holding it while plugging in opens update mode.")
                  ).grid(row=6, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self._mode_values()

        nm = self.card(f, "Bluetooth names")
        g = ttk.Frame(nm)
        g.pack(anchor="w")
        self.c_name, self.c_name_on, self.c_name_cells = {}, {}, {}
        for r, (k, t) in enumerate((("generic", "Generic"), ("ps4", "PS4"), ("xbox", "Xbox"), ("switch", "Switch"))):
            self.c_name[k], self.c_name_on[k] = tk.StringVar(), tk.BooleanVar()
            box = ttk.Checkbutton(g, text=t, variable=self.c_name_on[k])
            box.grid(row=r, column=0, sticky="w", padx=(0, 10), pady=3)
            e = ttk.Entry(g, textvariable=self.c_name[k], width=36)
            e.grid(row=r, column=1)
            self.c_name_cells[k] = (box, e)
        ttk.Label(nm, style="Hint.TLabel", wraplength=720, justify="left", text=(
            f"Up to {F.XBOX_NAME_MAX} characters for Xbox and {F.SWITCH_NAME_MAX} for the others. " + NAME_HINT)).pack(
            anchor="w", pady=(6, 0))

    def _mode_labels(self):
        lab = dict(MODE_LABELS)
        if self.ds4_var.get():
            lab["generic"] = PS4_LABEL
        return lab

    BTN_LABELS = {k: lab + ("" if tested else "  *") for k, lab, _b, _m, tested in F.BUTTONS}

    def _mode_values(self):
        """Offer each mode only the buttons that the other modes do not use."""
        lab = self._mode_labels()
        for m, cb in self.mode_btn_cb.items():
            used = {v.get() for o, v in self.mode_btn.items() if o != m}
            cb.config(values=[NOT_USED] + [t for t in self.BTN_LABELS.values() if t not in used])
            self.mode_name[m].config(text=lab[m])
        self.none_cb.config(values=list(lab.values()))

    def _mode_key(self, label):
        for k, v in MODE_LABELS.items():
            if label in (v, PS4_LABEL if k == "generic" else v):
                return k
        return None

    def _ps4_toggled(self):
        """Relabel Generic as PS4 (or back) everywhere, keeping each button's choice."""
        none = self._mode_key(self.none_var.get())
        self._mode_values()
        if none:
            self.none_var.set(self._mode_labels()[none])
        ps4 = self.ds4_var.get()
        for k, cells in self.c_name_cells.items():          # PS4 mode takes the place of Generic
            for w in cells:
                (w.grid_remove if k == ("generic" if ps4 else "ps4") else w.grid)()

    def _page_sticks(self, f):
        self.page_header(f, "Sticks", "Dead zone, full tilt and shape of both sticks. Written into the firmware when you "
                         "build. New: tested in an emulator of the chip.")
        f = self.scroll_area(f)
        c = self.card(f, "Sticks")
        self.c_shape, self.c_dead, self.c_full = tk.StringVar(), tk.StringVar(), tk.StringVar()
        cb, _ = self._choice(c, "Shape", self.c_shape, C_SHAPE_LABELS,
                             "Stock reaches 100 % long before the edge and cuts each direction off separately, so the corners "
                             "stick out of the circle. Round keeps the stick's direction and stops at the circle. On Linux, "
                             "testers show about 7 % error in Xbox and Generic mode even then: the PC adds its own dead zone.")
        cb.bind("<<ComboboxSelected>>", lambda _e: self._sticks_state())
        self.c_dead_cb, _ = self._choice(c, "Dead zone", self.c_dead, C_DEAD_LABELS,
                                         "How far a stick must move before anything happens. If a stick drifts at rest, go one "
                                         "step up.")
        self.c_full_cb, _ = self._choice(c, "Full tilt at", self.c_full, C_FULL_LABELS,
                                         "Where the game sees 100 %. Later gives finer control near the edge; if a stick no "
                                         "longer reaches 100 %, go one step down.")
        ttk.Label(c, style="Hint.TLabel", wraplength=700, justify="left", text=(
            "With Round, these two replace KeyLinker's dead zone and outer limit; its response curves still work.")).pack(
            anchor="w", pady=(6, 0))

    def _sticks_state(self):
        on = self.c_shape.get() == C_SHAPE_LABELS["round"]
        for cb in (self.c_dead_cb, self.c_full_cb):
            cb.config(state="readonly" if on else "disabled")

    def _page_features(self, f):
        self.page_header(f, "New features / fixes", "Extras that are not part of the stock firmware. Tick "
                         "what you want; building again without an option removes it.")
        area = self.scroll_area(f)

        c = self.card(area, "Features")
        self.lowbat_var, self.motion_var, self.mswitch_var = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        self._option(c, self.mswitch_var, "Switch modes without pairing again",
                     "Each mode remembers its own paired devices (the mode in use up to 4, the others their last "
                     "one), so changing mode no longer forgets them. Sync + Capture + a mode button (the buttons "
                     "on Modes and names) switches to that mode and reconnects to its last device; sync + a mode "
                     "button still pairs. If that mode has no device yet it pairs instead, and the new mode is "
                     "only kept once a device connects (a failed try leaves the old mode in place).",
                     command=self._profiles_state)
        self.home_var = tk.BooleanVar(value=True)
        self.home_cb = self._option(
            c, self.home_var, "Reconnect with Home (needs the option above)",
            "With the controller off, press Home together with a mode button, in any order: that mode and its last "
            "device. This also works while it is already reconnecting. Home alone still goes to the last device.")
        self.profiles_var = tk.BooleanVar()
        self.profiles_cb = self._option(
            c, self.profiles_var, "D-pad device profiles (advanced; needs switching without pairing)",
            "Up to 6 saved pairings, each a D-pad direction plus a mode. Pair and save: sync + D-pad + mode "
            "button (for example your PC as Up in Xbox mode, your brother's as Down in Generic). Reconnect: "
            "Capture + D-pad + mode button + sync, from off. A direction with no device saved for that mode "
            "pairs and saves instead. When all 6 are used, the oldest is replaced. Without the D-pad everything "
            "works as with the option above. The D-pad can then not be a mode button on Modes and names.")
        self.meter_var, self.charger_var, self.turbo_rec_var = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        self._option(c, self.lowbat_var, "Low-battery warning",
                     "Below about 10 % (3.50 V) the ring pulses red for 1.5 s every 10 s, in every mode; it "
                     "stops while charging. Your ring colours come straight back after each pulse.")
        self._option(c, self.meter_var, "Battery level on the player lights while connected (not in Switch mode)",
                     "Shows how full the battery is on the four player lights.")
        lv = ttk.Frame(c)
        lv.pack(anchor="w", padx=(26, 0), pady=(0, 6))
        ttk.Label(lv, text="Lights shown from battery reading:", style="Hint.TLabel").grid(
            row=0, column=0, columnspan=6, sticky="w")
        self.level_vars = [tk.StringVar() for _ in range(3)]
        for i, (lab, v) in enumerate(zip(("4", "3", "2"), self.level_vars)):
            ttk.Label(lv, text=lab).grid(row=1, column=2 * i, padx=(0 if i == 0 else 10, 4))
            ttk.Spinbox(lv, from_=1, to=255, textvariable=v, width=4).grid(row=1, column=2 * i + 1)
        self._option(c, self.charger_var, "NYXI's original charger setting",
                     "Recommended for the Chaos battery (not for the ECHTPower).")
        self._option(c, self.turbo_rec_var, "Turbo recovery mode",
                     "Hold Turbo while plugging in to reach recovery mode, for backups and repairs.")
        self._option(c, self.motion_var, "Smoother motion controls",
                     "Runs the motion sensor at 208 Hz instead of 52 Hz, matching how often the firmware reads "
                     "it. Test: gyro aiming in a Switch game.")
        self.lightbar_var, self.rate_var, self.idle_var = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self._choice(c, "PS4 light bar from games", self.lightbar_var, LIGHTBAR_LABELS,
                     "How the ring shows the colour a game sets in PS4 mode.")
        self._choice(c, "PS4 report rate", self.rate_var, RATE_LABELS,
                     "If PS4 mode lags, or the light bar and Steam's gyro calibration misbehave on one PC's "
                     "Bluetooth but not another's, try 100 Hz: half the radio traffic.")
        self._choice(c, "Idle power-off while connected", self.idle_var, IDLE_LABELS,
                     "Overrides the time set in KeyLinker.")

        bk = self.card(area, "Back buttons (for testing)")
        ttk.Label(bk, style="Hint.TLabel", wraplength=700, justify="left", text=(
            "Stock keeps what KeyLinker or on-controller recording set (mappings and macros). Off makes the "
            "back button do nothing. A button makes it press that button; macros and recording are then off for "
            "it. Which back button is which: set each to a different button and press them in a game "
            "or a controller tester.")).pack(anchor="w")
        g = ttk.Frame(bk)
        g.pack(anchor="w", pady=(6, 0))
        self.back_vars = [tk.StringVar() for _ in range(4)]
        for k, v in enumerate(self.back_vars):
            ttk.Label(g, text=f"Back button {k + 1}").grid(row=k // 2, column=2 * (k % 2), sticky="w",
                                                           padx=(0 if k % 2 == 0 else 24, 8), pady=3)
            ttk.Combobox(g, textvariable=v, state="readonly", width=24, values=list(BACK_LABELS.values())).grid(
                row=k // 2, column=2 * (k % 2) + 1, pady=3)

        x = self.card(area, "Fixes")
        self.xrumble_var, self.turbo_off_var, self.keep_var = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        self._option(x, self.xrumble_var, "Fix Xbox-mode rumble on Linux",
                     "The stock firmware only starts the motors when the trigger-motor bits are set, so rumble "
                     "from the Linux driver (and some games) never arrived. Steam was not affected. Safe to "
                     "leave on.")
        self._option(x, self.keep_var, "Stay connected on USB (new)",
                     "Stock restarts USB after about a tenth of a second when no program reads the controller. On Linux "
                     "that looks like endless connecting and disconnecting. This stops the restart. The app finds the place "
                     "in your firmware and runs that piece of code before and after the change to check the result.")
        self._option(x, self.turbo_off_var, "Turn off rapid-fire",
                     "Turbo + a button no longer sets rapid-fire, and saved rapid-fire buttons are cleared. "
                     "Turbo recovery and Turbo + L3/R3 light controls still work.")
        ttk.Label(x, style="Hint.TLabel", wraplength=700, justify="left", text=(
            "Always fixed in every build: Switch mode uses Nintendo's button positions (A right, B bottom) and "
            "full-range stick calibration, like a real Pro Controller.")).pack(anchor="w", pady=(8, 0))

    def _option(self, parent, var, title, hint, command=None):
        row = ttk.Frame(parent)
        row.pack(anchor="w", pady=(4, 0))
        cb = ttk.Checkbutton(row, text=title, variable=var, command=command)
        cb.pack(side="left")
        if hint:
            self._help(parent, hint, row, 40)
        return cb

    def _profiles_state(self):
        on = self.mswitch_var.get()
        for cb in (self.home_cb, self.profiles_cb):
            cb.config(state="normal" if on else "disabled")
        if not on:
            self.profiles_var.set(False)

    def _choice(self, parent, title, var, labels, hint):
        row = ttk.Frame(parent)
        row.pack(anchor="w", pady=(8, 0))
        ttk.Label(row, text=title).pack(side="left")
        cb = ttk.Combobox(row, textvariable=var, state="readonly", values=list(labels.values()),
                          width=max(16, max(len(t) for t in labels.values()) + 1))
        cb.pack(side="left", padx=(12, 0))
        return cb, self._help(parent, hint, row)

    def _page_lights(self, f):
        self.page_header(f, "Lights", "The ring's preset colours and effects (Turbo + L3 or R3 steps through the "
                         "presets) and the colours each mode shows while pairing. Written into the firmware when "
                         "you build.")
        area = self.scroll_area(f)
        pf = self.card(area, "Preset colours")
        grid = ttk.Frame(pf)
        grid.pack(anchor="w")
        self.pal_swatches = []
        for i in range(8):
            ttk.Label(grid, text=str(i + 1), style="Sub.TLabel").grid(row=0, column=i, pady=(0, 4))
            s = Swatch(grid, lambda i=i: self.cfg["palette"][i], lambda v, i=i: self.cfg["palette"].__setitem__(i, v),
                       size=38)
            s.grid(row=1, column=i, padx=5)
            self.pal_swatches.append(s)
        ttk.Button(grid, text="Stock colours", command=self.reset_palette).grid(row=1, column=8, padx=(18, 0))
        ttk.Label(pf, style="Hint.TLabel", wraplength=740, justify="left", text=(
            "One colour per preset. A custom preset below replaces it with its own LEDs and effect. The mixed "
            "preset (9th press) shows presets 3, 6, 4 and 1 on LEDs 1 to 4; breathing goes through all 8 (custom "
            "ones breathe with their own LEDs and effect); the colour wave keeps its own colours.")
                  ).pack(anchor="w", pady=(10, 0))

        cp = self.card(area, "Custom presets: own colour per LED, plus effects")
        g = ttk.Frame(cp)
        g.pack(anchor="w")
        for col, text in enumerate(("", "Custom", "LED 1", "LED 2", "LED 3", "LED 4", "Effect", "", "Preview")):
            ttk.Label(g, text=text, style="Sub.TLabel").grid(row=0, column=col, padx=5, pady=(0, 4))
        self.pl_vars, self.pl_swatches, self.pl_fx_vars, self.pl_prev = [], [], [], []
        for k in range(8):
            r = k + 1
            ttk.Label(g, text=f"Preset {k + 1}").grid(row=r, column=0, sticky="w", padx=(0, 6), pady=3)
            v = tk.BooleanVar()
            ttk.Checkbutton(g, variable=v, command=self._pl_changed).grid(row=r, column=1)
            self.pl_vars.append(v)
            row = []
            for led in range(4):
                sw = Swatch(g, lambda k=k, l=led: self.cfg["preset_leds"]["leds"][k][l],
                            lambda val, k=k, l=led: self._set_pl(k, l, val), size=26)
                sw.grid(row=r, column=2 + led, padx=4)
                row.append(sw)
            self.pl_swatches.append(row)
            fv = tk.StringVar()
            cbx = ttk.Combobox(g, textvariable=fv, values=list(FX_LABELS.values()), state="readonly", width=16)
            cbx.grid(row=r, column=6, padx=(10, 4))
            cbx.bind("<<ComboboxSelected>>", lambda e, k=k: self._pl_effect(k))
            self.pl_fx_vars.append(fv)
            ttk.Button(g, text="Edit…", width=6, command=lambda k=k: PresetEditor(self, k, ChaosPresets(self))).grid(row=r, column=7)
            self.pl_prev.append(RingPreview(g, size=12))
            self.pl_prev[-1].grid(row=r, column=8, padx=(10, 0))
        ttk.Label(cp, style="Hint.TLabel", wraplength=740, justify="left", text=(
            "Edit… sets more colours per LED, the speed and smooth fading, with a large preview. Changing a "
            "colour or effect ticks the preset. The previews run the same maths as the firmware.")
                  ).pack(anchor="w", pady=(10, 0))

        rf = self.card(area, "Profile colours while pairing or reconnecting")
        top = ttk.Frame(rf)
        top.pack(fill="x")
        self.rp_var = tk.BooleanVar()
        ttk.Checkbutton(top, text="Enabled", variable=self.rp_var).pack(side="left")
        ttk.Label(top, text="LED colour order").pack(side="left", padx=(30, 6))
        self.order_var = tk.StringVar()
        ttk.Combobox(top, textvariable=self.order_var, values=["rgb", "grb"], state="readonly", width=5).pack(
            side="left")
        ttk.Label(top, text="(switch to grb if red shows as green)", style="Hint.TLabel").pack(side="left", padx=6)
        gg = ttk.Frame(rf)
        gg.pack(anchor="w", pady=(10, 4))
        self.rp_swatches = {}
        for r, prof in enumerate(("xbox", "switch", "generic")):
            ttk.Label(gg, text=PROFILE_LABELS[prof], width=9).grid(row=r, column=0, sticky="w", pady=4)
            sw = []
            for led in range(4):
                s = Swatch(gg, lambda p=prof, l=led: self.cfg["ring_profiles"][p][l],
                           lambda v, p=prof, l=led: self.cfg["ring_profiles"][p].__setitem__(l, v))
                s.grid(row=r, column=1 + led, padx=4)
                sw.append(s)
            ttk.Button(gg, text="All like LED 1", command=lambda p=prof: self.same_color(p)).grid(
                row=r, column=5, padx=(14, 0))
            self.rp_swatches[prof] = sw
        opt = ttk.Frame(rf)
        opt.pack(fill="x", pady=(6, 0))
        self.pblink_var, self.rblink_var = tk.StringVar(), tk.StringVar()
        ttk.Label(opt, text="Pairing").pack(side="left")
        ttk.Combobox(opt, textvariable=self.pblink_var, values=list(BLINK_LABELS.values()), state="readonly",
                     width=15).pack(side="left", padx=(6, 18))
        ttk.Label(opt, text="Reconnecting").pack(side="left")
        ttk.Combobox(opt, textvariable=self.rblink_var, values=list(BLINK_LABELS.values()), state="readonly",
                     width=15).pack(side="left", padx=(6, 18))
        self.conn_var, self.usb_var = tk.BooleanVar(), tk.BooleanVar()
        ttk.Checkbutton(opt, text="Also while connected", variable=self.conn_var).pack(side="left", padx=6)
        ttk.Checkbutton(opt, text="Also on USB", variable=self.usb_var).pack(side="left", padx=6)
        self.fx_sims = [ringfx.FxState() for _ in range(8)]
        self.fx_t0 = time.monotonic()
        self.fx_last = [0] * 8
        self.root.after(60, self._animate)

    # ------------------------------------------------------------ custom presets
    def _set_pl(self, k, led, val):
        self.cfg["preset_leds"]["leds"][k][led] = val
        self.pl_vars[k].set(True)
        self._pl_changed()

    def _pl_effect(self, k):
        self.cfg["preset_leds"]["effect"][k] = FX_KEYS[self.pl_fx_vars[k].get()]
        self.pl_vars[k].set(True)
        self._pl_changed()

    def _pl_changed(self):
        pl = self.cfg["preset_leds"]
        pl["enabled"] = [v.get() for v in self.pl_vars]
        for k in range(8):
            self.pl_fx_vars[k].set(FX_LABELS[pl["effect"][k]])
            for sw in self.pl_swatches[k]:
                sw.refresh()
        for (kind, _), ed in list(self.editors.items()):
            if kind == "chaos":
                ed.refresh()

    def preset_frame(self, k, now_ms):
        """What preset k shows at now_ms (RGB, 12 values), stepping the model in 5 ms ticks."""
        pl = self.cfg["preset_leds"]
        if not pl["enabled"][k]:
            c = self.cfg["palette"][k]
            return list(bytes.fromhex(c)) * 4
        p = ringfx.Preset.from_config(pl, k)
        last = self.fx_last[k]
        if now_ms - last > 1000 or now_ms < last:       # paused or changed: catch up quickly
            last = now_ms - 5
        fr = None
        for t in range(last + 5, now_ms + 1, 5):
            fr = ringfx.frame(self.fx_sims[k], p, t, [0, 1, 2])
        self.fx_last[k] = now_ms - (now_ms - last) % 5
        if fr is None:
            fr = [b for c in pl["leds"][k] for b in bytes.fromhex(c)]
        return fr

    def _animate(self):
        try:
            now = int((time.monotonic() - self.fx_t0) * 1000) // 5 * 5
            if self.page_now == "l_light":
                for n, r in self.l_rows.items():
                    on = r["on"].get()
                    e = self._light_entry(n) if on else lite.light("static", [lite.STOCK_COLORS[n]])
                    r["dot"].itemconfig(r["oval"], fill="#%02x%02x%02x" % lite.light_at(e, now // 5))
            for page, kind, frame, shown in (("lights", "chaos", self.preset_frame, self.pl_prev),
                                             ("e_lights", "es01", self.es_frame, self.e_prev)):
                for k in range(8):
                    ed = self.editors.get((kind, k))
                    if self.page_now == page or ed:
                        fr = frame(k, now)
                        if self.page_now == page:
                            shown[k].show(fr)
                        if ed:
                            ed.preview.show(fr)
        finally:
            self.root.after(40, self._animate)

    # Warrior Lite tabs: their values live in lite_cfg, apart from the Chaos/ECHTPower settings
    LITE_NOTE = ("NYXI Warrior Lite (SP04-LV in KeyLinker), firmware 1.69 and 1.71. Tested in an emulator of the "
                 "chip, and most options also on a real controller.")

    def _lite_only(self, opt, parent, make):
        """Build widgets with make() and remember them, so they can be greyed out if a version lacks the option."""
        before = set(parent.winfo_children())
        make()
        self.l_widgets.setdefault(opt, []).extend(w for w in parent.winfo_children() if w not in before)

    def _page_l_modes(self, f):
        self.page_header(f, "Modes and names", self.LITE_NOTE)
        self.lv = {k: tk.BooleanVar() for k in ("xbox_rumble_fix", "keep_pairings", "switch_positions",
                                                "turbo_off", "turbo_recovery", "ps4", "ps4_lightbar", "usb_keep", "low_battery")}
        area = self.scroll_area(f)
        c = self.card(area, "Mode buttons (hold the button and press sync to pair)")
        self._lite_only("keep_pairings", c, lambda: self._lite_modes(c))
        c = self.card(area, "PS4 mode (new, off by default)")
        self._lite_only("ps4", c, lambda: self._lite_ps4(c))
        c = self.card(area, "Bluetooth names")
        self._lite_only("names", c, lambda: self._lite_names(c))

    def _lite_modes(self, c):
        v = self.lv
        self._option(c, v["keep_pairings"], "Remember one device per mode",
                     "Stock remembers a single device in total: pairing in another mode overwrites it. With this, each "
                     "mode keeps its own. Needed for the settings below and for PS4 mode.", self._lite_labels)
        g = ttk.Frame(c)
        g.pack(anchor="w", pady=(6, 0))
        self.l_btn, self.l_mode_lab = {}, {}
        for k, n in enumerate(LITE_MODES):
            self.l_mode_lab[n] = ttk.Label(g, text=LITE_MODES[n])
            self.l_mode_lab[n].grid(row=k // 2, column=3 * (k % 2), sticky="w", padx=(0 if k % 2 == 0 else 30, 10), pady=3)
            self.l_btn[n] = tk.StringVar()
            cb = ttk.Combobox(g, textvariable=self.l_btn[n], state="readonly", width=14, values=list(MODE_BTNS.values()))
            cb.grid(row=k // 2, column=3 * (k % 2) + 1, sticky="w")
            cb.bind("<<ComboboxSelected>>", lambda _e, n=n: self._mode_button_changed(n))
        row = ttk.Frame(c)
        row.pack(anchor="w", pady=(8, 0))
        ttk.Label(row, text="Sync alone for 3 seconds").pack(side="left")
        self.l_alone = tk.StringVar()
        self.l_alone_cb = ttk.Combobox(row, textvariable=self.l_alone, state="readonly", width=16)
        self.l_alone_cb.pack(side="left", padx=10)
        self.l_alone_cb.bind("<<ComboboxSelected>>", lambda _e: self._lite_labels())
        self.l_recon = tk.StringVar()
        self.l_recon_cb, self.l_recon_hint = self._choice(
            c, "Reconnect to a mode's device", self.l_recon, RECON_LABELS, "")
        self.l_recon_cb.bind("<<ComboboxSelected>>", lambda _e: self._lite_labels())

    def _lite_ps4(self, c):
        v = self.lv
        self._option(c, v["ps4"], "PS4 controller in place of the second Xbox profile",
                     "The controller appears as a \"Wireless Controller\" (DualShock 4): PlayStation icons, gyro, analog "
                     "triggers, rumble and battery level. Generic, Xbox and Switch stay as they are. For PCs, Steam and "
                     "Android; PlayStation consoles will not accept it. Pair it as a new device.", self._ps4_changed)
        self._option(c, v["ps4_lightbar"], "Games can colour the main light", "The light bar of a DualShock 4.")

    def _lite_names(self, c):
        g = ttk.Frame(c)
        g.pack(anchor="w")
        self.l_name, self.l_name_on, self.l_name_cells = {}, {}, {}
        for r, (k, t) in enumerate({**LITE_MODES, "ps4": "PS4"}.items()):
            self.l_name[k], self.l_name_on[k] = tk.StringVar(), tk.BooleanVar()
            cb = ttk.Checkbutton(g, text=t, variable=self.l_name_on[k])
            cb.grid(row=r, column=0, sticky="w", padx=(0, 10), pady=3)
            e = ttk.Entry(g, textvariable=self.l_name[k], width=36)
            e.grid(row=r, column=1)
            self.l_name_cells[k] = (cb, e)
        ttk.Label(c, style="Hint.TLabel", wraplength=700, justify="left", text=(
            f"Up to {lite.NAME_MAX} letters, digits or signs. " + NAME_HINT)).pack(anchor="w", pady=(6, 0))

    def _mode_button_changed(self, n):
        """A mode set to Off is off: sync alone does not start it either, unless chosen again."""
        if self.l_btn[n].get() == MODE_BTNS[None] and self._alone_key() == n:
            self.l_alone.set(self.l_alone_names[None])
        self._lite_labels()

    def _ps4_changed(self):
        """Turning PS4 on while that mode has no button gives it the first free one, so that it can be used."""
        if self.lv["ps4"].get() and "xbox2" not in self._modes_on():
            used = {v.get() for v in self.l_btn.values()}
            self.l_btn["xbox2"].set(next(MODE_BTNS[k] for k in ("y", "up", *lite.MODE_KEYS) if MODE_BTNS[k] not in used))
        self._lite_labels()

    def _modes_on(self):
        """The modes that can be reached. Without "one device per mode" the stock buttons apply: all of them."""
        if not self.lv["keep_pairings"].get() or (self.trial and "keep_pairings" in self.trial["missing"]):
            return list(LITE_MODES)
        return [n for n in LITE_MODES if self.l_btn[n].get() != MODE_BTNS[None] or self._alone_key() == n]

    def _recon_text(self, names):
        """How to reconnect, in words, for the chosen setting and mode buttons."""
        if not self.lv["keep_pairings"].get():
            return "Needs \"Remember one device per mode\" above. Home returns to the last device."
        how = next((k for k, t in RECON_LABELS.items() if t == self.l_recon.get()), "home")
        keys = [f"{self.l_btn[n].get()} for {names[n]}" for n in LITE_MODES if self.l_btn[n].get() != MODE_BTNS[None]]
        listed = ", ".join(keys[:-1]) + " or " + keys[-1] if len(keys) > 1 else "".join(keys)
        out = []
        if how != "off" and not keys:
            return "No mode has a button, so Home returns to the last device."
        if how in ("home", "both"):
            out.append(f"From off: hold the mode button ({listed}), press Home, then let Home go. If that mode has no device "
                       "yet, Home returns to the last device.")
        if how in ("capture", "both"):
            out.append(f"{'Or hold' if out else 'Hold'} Capture and the mode button{'' if out else f' ({listed})'}, then press "
                       "sync. If that mode has no device yet, it pairs instead.")
        if how == "off":
            out.append("Mode buttons only pair (hold the button and press sync).")
        return " ".join(out + ["Home alone returns to the last device. Holding Home for 5 seconds turns the controller off."])

    def _lite_labels(self):
        """Texts and rows that follow the mode settings. The fourth mode is a second Xbox profile or PS4."""
        ps4 = self.lv["ps4"].get()
        if ps4 and not self.lv["keep_pairings"].get():
            self.lv["keep_pairings"].set(True)
        name = "PS4" if ps4 else LITE_MODES["xbox2"]
        self.l_mode_lab["xbox2"].config(text=name)
        self.l_rows["xbox2"]["cb"].config(text=name)
        old = self._alone_key()
        self.l_alone_names = {None: "nothing", **{k: name if k == "xbox2" else t for k, t in LITE_MODES.items()}}
        self.l_alone_cb.config(values=list(self.l_alone_names.values()))
        self.l_alone.set(self.l_alone_names[old])
        self.l_recon_hint.config(text=self._recon_text({**LITE_MODES, "xbox2": name}))
        on = self._modes_on()
        for k, cells in self.l_name_cells.items():      # names: the same modes; PS4 instead of the second Xbox profile
            shown = k in on and not (k == "xbox2" and ps4) or k == "ps4" and ps4 and "xbox2" in on
            for w in cells:
                (w.grid if shown else w.grid_remove)()
        for n, r in self.l_rows.items():        # lights: only modes that are on; the others keep their settings
            for w in r["cells"]:
                (w.grid if n in on else w.grid_remove)()
            if n in on:
                self._light_changed(n, tick=False)
            else:
                for w in (r["speed_cb"], r["n_cb"]):
                    w.grid_remove()
        if on:
            self.l_rows_none.pack_forget()
        else:
            self.l_rows_none.pack(anchor="w")

    def _alone_key(self):
        names = getattr(self, "l_alone_names", {})
        return next((k for k, t in names.items() if t == self.l_alone.get()), "switch")

    def _page_l_fixes(self, f):
        self.page_header(f, "Fixes and shortcuts", self.LITE_NOTE)
        f = self.scroll_area(f)
        v = self.lv
        c = self.card(f, "Fixes")
        self._lite_only("xbox_rumble_fix", c, lambda: self._option(
            c, v["xbox_rumble_fix"], "Fix Xbox-mode rumble on Linux",
                     "Stock only starts the motors when the trigger-motor bits are set, so rumble from the Linux "
                     "driver (and some games) never arrived. Same bug and fix as on the Chaos."))
        self._lite_only("usb_keep", c, lambda: self._option(
            c, v["usb_keep"], "Stay connected on USB (new)",
                     "Stock restarts USB after about a tenth of a second when no program reads the controller. On Linux "
                     "that looks like endless connecting and disconnecting. This stops the restart. The app finds the place "
                     "in your firmware and runs that piece of code before and after the change to check the result."))
        c = self.card(f, "Built-in shortcuts (stock firmware)")
        ttk.Label(c, wraplength=720, justify="left", text=SHORTCUTS).pack(anchor="w")

    def _page_l_controls(self, f):
        self.page_header(f, "Sticks and buttons", self.LITE_NOTE)
        f = self.scroll_area(f)
        v = self.lv
        c = self.card(f, "Sticks")
        self.l_dead, self.l_full, self.l_shape = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self._lite_only("round", c, lambda: self._choice(
            c, "Shape", self.l_shape, SHAPE_LABELS,
            "Testers call the difference from a circle \"error\". Stock 1.71 stretches the circle to a square on purpose "
            "(about 15 % error, full tilt changes nothing); 1.69 cuts each direction off separately. Round keeps the "
            "stick's direction and stops at the circle. The GameCube gate choice is for the octagonal ring with 8 "
            "notches: the edge between the notches then also counts as 100 %. On Linux, testers show about 7 % in Xbox and Generic mode even "
            "then: the PC adds its own dead zone there."))
        self._lite_only("sticks", c, lambda: self._lite_sticks(c))
        c = self.card(f, "Buttons")
        self._lite_only("back_buttons", c, lambda: self._lite_back(c))
        self._lite_only("switch_positions", c, lambda: self._option(
            c, v["switch_positions"], "Switch mode: buttons by position instead of by label",
            "Stock sends the button printed A as A. Turn this on only if you want the Xbox-style "
            "positions in Switch mode (A/B and X/Y change places)."))
        self._lite_only("turbo_off", c, lambda: self._option(
            c, v["turbo_off"], "Turn off rapid-fire", "Turbo (gear button) + a button no longer sets rapid-fire."))

    def _lite_sticks(self, c):
        self._choice(c, "Dead zone", self.l_dead, DEAD_LABELS,
                     "How far a stick must move before anything happens. Stock is very large for Hall-effect "
                     "sticks. If a stick drifts at rest, go one step up.")
        self._choice(c, "Full tilt at", self.l_full, FULL_LABELS,
                     "Where the game sees 100 %. Later gives finer control near the edge; if a stick no longer "
                     "reaches 100 %, go one step down. These two replace KeyLinker's values at every start. ")

    def _lite_back(self, c):
        g = ttk.Frame(c)
        g.pack(anchor="w")
        self.l_back = [tk.StringVar(), tk.StringVar()]
        for k, var in enumerate(self.l_back):
            ttk.Label(g, text=f"M{k + 1}").grid(row=0, column=2 * k, padx=(0 if k == 0 else 24, 8), pady=3)
            ttk.Combobox(g, textvariable=var, state="readonly", width=26, values=list(LITE_BACK.values())).grid(
                row=0, column=2 * k + 1)
        ttk.Label(c, style="Hint.TLabel", wraplength=700, justify="left", text=(
            "Off or a fixed button turns macros off for that back button. If M1 and M2 act the wrong way round, "
            "swap the two settings.")).pack(anchor="w", pady=(4, 0))

    def _page_l_light(self, f):
        self.page_header(f, "Light and power", self.LITE_NOTE)
        f = self.scroll_area(f)
        v = self.lv
        c = self.card(f, "Main light")
        self._lite_only("lights", c, lambda: self._lite_lights(c))
        self._lite_only("low_battery", c, lambda: self._option(
            c, v["low_battery"], "Low-battery warning", "Below about 10 % (3.50 V) the main light pulses red for 1.5 seconds every "
            "10 seconds, in every mode. It stops while the controller is plugged in. The stock firmware shows nothing."))
        c = self.card(f, "Power and recovery")
        self.l_idle = tk.StringVar()
        self._lite_only("idle_minutes", c, lambda: self._choice(
            c, "Idle power-off while connected", self.l_idle, LITE_IDLE, "Replaces the time set in KeyLinker."))
        self._option(c, v["turbo_recovery"], "Recovery mode with a button (recommended)",
                     "Turn the controller off, hold the gear button (Turbo and FN both count) and plug it in: recovery mode, "
                     "whatever the firmware does. Your way back if a build misbehaves.")

    def _lite_lights(self, c):
        g = ttk.Frame(c)
        g.pack(anchor="w")
        for k, t in enumerate(("Own light for", "", "Effect", "Speed", "Colours", "")):
            ttk.Label(g, text=t, style="Sub.TLabel").grid(row=0, column=k, sticky="w", padx=(0, 10))
        self.l_rows = {}
        for r, (name, label) in enumerate(LITE_MODES.items(), 1):
            row = self.l_rows[name] = {"on": tk.BooleanVar(), "fx": tk.StringVar(), "speed": tk.StringVar(),
                                       "n": tk.StringVar(), "colors": [lite.STOCK_COLORS[name], "ff00ff", "00ffff", "ffff00"]}
            touch = lambda _e=None, n=name: self._light_changed(n)
            row["cb"] = ttk.Checkbutton(g, text=label, variable=row["on"])
            row["cb"].grid(row=r, column=0, sticky="w", pady=4, padx=(0, 10))
            cb = ttk.Combobox(g, textvariable=row["fx"], state="readonly", width=19, values=list(LITE_FX.values()))
            cb.grid(row=r, column=2, padx=(0, 10))
            row["speed_cb"] = ttk.Combobox(g, textvariable=row["speed"], state="readonly", width=9,
                                           values=list(LITE_SPEED.values()))
            row["speed_cb"].grid(row=r, column=3, padx=(0, 10))
            box = ttk.Frame(g)
            box.grid(row=r, column=4, sticky="w")
            row["sw"] = [Swatch(box, lambda n=name, k=k: self.l_rows[n]["colors"][k],
                                lambda h, n=name, k=k: self.l_rows[n]["colors"].__setitem__(k, h), size=24,
                                on_change=touch) for k in range(4)]
            row["n_cb"] = ttk.Combobox(g, textvariable=row["n"], state="readonly", width=2, values=("2", "3", "4"))
            row["n_cb"].grid(row=r, column=5, padx=10)
            for w in (cb, row["speed_cb"], row["n_cb"]):
                w.bind("<<ComboboxSelected>>", touch)
            row["dot"] = tk.Canvas(g, width=30, height=26, highlightthickness=0, bd=0)
            row["oval"] = row["dot"].create_oval(4, 2, 26, 24, fill="#000000", outline="#555")
            row["dot"].grid(row=r, column=1, padx=(0, 10))
            row["cells"] = (row["cb"], cb, box, row["dot"])
        self.l_rows_none = ttk.Label(c, text="Every mode is off: turn one on under Modes and names.")
        row = ttk.Frame(c)
        row.pack(anchor="w", pady=(8, 0))
        ttk.Label(row, text="Brightness of these lights").pack(side="left")
        self.l_bri = tk.StringVar()
        ttk.Combobox(row, textvariable=self.l_bri, state="readonly", width=8,
                     values=[f"{b} %" for b in lite.BRIGHTNESS]).pack(side="left", padx=10)
        ttk.Label(c, style="Hint.TLabel", wraplength=720, justify="left", text=(
            "Only modes that are turned on under Modes and names are listed. Stock shows green, blue, magenta and white, "
            "at 5 %. Unticked modes stay stock. Effects run while "
            "connected or on USB; pairing and reconnecting blink in colour 1. "
            "Brighter lights use more battery. Strobe flashes up to 3 times a second.")).pack(anchor="w", pady=(6, 0))

    def _light_changed(self, name, tick=True):
        """Show the colours the chosen effect uses."""
        r = self.l_rows[name]
        fx = next((k for k, t in LITE_FX.items() if t == r["fx"].get()), "static")
        many = fx in ("cycle", "fade")
        shown = int(r["n"].get()) if many else 0 if fx == "rainbow" else 1
        for k, sw in enumerate(r["sw"]):
            sw.pack_forget()
            if k < shown:
                sw.pack(side="left", padx=2)
            sw.refresh()
        (r["n_cb"].grid if many else r["n_cb"].grid_remove)()
        (r["speed_cb"].grid if fx != "static" else r["speed_cb"].grid_remove)()
        if tick:
            r["on"].set(True)

    def _light_entry(self, name):
        r = self.l_rows[name]
        fx = next((k for k, t in LITE_FX.items() if t == r["fx"].get()), "static")
        n = int(r["n"].get()) if fx in ("cycle", "fade") else 1
        speed = next((k for k, t in LITE_SPEED.items() if t == r["speed"].get()), 3) if fx != "static" else 3
        return lite.light(fx, r["colors"][:n], speed)

    def _load_lite_ui(self):
        c = self.lite_cfg = lite.normalize(self.lite_cfg)
        for k, var in self.lv.items():
            var.set(bool(c[k]))
        self.l_dead.set(DEAD_LABELS[c["dead_zone"]])
        self.l_full.set(FULL_LABELS[c["full_tilt"]])
        self.l_idle.set(LITE_IDLE.get(c["idle_minutes"], LITE_IDLE["stock"]))
        self.l_bri.set(f"{c['brightness']} %")
        for var, b in zip(self.l_back, c["back_buttons"]):
            var.set(LITE_BACK.get(b, LITE_BACK["stock"]))
        for n in LITE_MODES:
            x, r = c["lights"].get(n), self.l_rows[n]
            e = x or lite.light("static", [lite.STOCK_COLORS[n]])
            r["on"].set(bool(x))
            r["fx"].set(LITE_FX[e["effect"]])
            r["speed"].set(LITE_SPEED[e["speed"]])
            r["n"].set(str(max(2, len(e["colors"]))))
            r["colors"][:len(e["colors"])] = e["colors"]
            self._light_changed(n, tick=False)
        for n in LITE_MODES:
            self.l_btn[n].set(MODE_BTNS[c["mode_buttons"][n]])
        self.l_recon.set(RECON_LABELS[c["reconnect"]])
        self.l_shape.set(SHAPE_LABELS[c["stick_shape"]])
        self.l_ver.set(c["version"])
        for k, var in self.l_name.items():
            var.set(c["names"][k])
            self.l_name_on[k].set(c["names"]["on"][k])
        self._lite_labels()
        self.l_alone.set(self.l_alone_names[c["sync_alone"]])
        self._lite_labels()

    def _read_lite_ui(self):
        c = self.lite_cfg
        key = lambda labels, var, d: next((k for k, t in labels.items() if t == var.get()), d)
        for k, var in self.lv.items():
            c[k] = var.get()
        c["dead_zone"], c["full_tilt"] = key(DEAD_LABELS, self.l_dead, "stock"), key(FULL_LABELS, self.l_full, "stock")
        c["idle_minutes"] = key(LITE_IDLE, self.l_idle, "stock")
        c["brightness"] = int(self.l_bri.get().split()[0])
        c["back_buttons"] = [key(LITE_BACK, var, "stock") for var in self.l_back]
        c["mode_buttons"] = {n: key(MODE_BTNS, self.l_btn[n], None) for n in LITE_MODES}
        c["sync_alone"], c["reconnect"] = self._alone_key(), key(RECON_LABELS, self.l_recon, "home")
        c["stick_shape"] = key(SHAPE_LABELS, self.l_shape, "round")
        c["version"] = self.l_ver.get().strip()
        c["names"] = {"on": {k: v.get() for k, v in self.l_name_on.items()},
                      **{k: var.get().strip() for k, var in self.l_name.items()}}
        lite.check(c)
        for n in LITE_MODES:
            c["lights"][n] = self._light_entry(n) if self.l_rows[n]["on"].get() else None
        return c

    def _page_build(self, f):
        self.page_header(f, "Build and flash", "Builds firmware from your backup (or the official updater) with "
                         "the options you chose, checks it, and flashes it. Built from the updater .exe, the saved "
                         ".exe also works as a normal updater on Windows. \"Build version\" on the left is your own "
                         "number (1.00 to 9.99), to tell your builds apart.")
        f = self.scroll_area(f)
        t = self.trial_card = self.card(f, "Untested firmware version")
        self.trial_text, self.trial_ok = tk.StringVar(), tk.BooleanVar()
        ttk.Label(t, textvariable=self.trial_text, wraplength=740, justify="left").pack(anchor="w")
        ttk.Checkbutton(t, text="I flashed the first build, and recovery mode opens with the button held",
                        variable=self.trial_ok, command=self._trial_checked).pack(anchor="w", pady=(8, 0))
        b0 = self.build_card = self.card(f, "All in one")
        row = ttk.Frame(b0)
        row.pack(anchor="w")
        self.both_btn = ttk.Button(row, text="Build and flash", style="Accent.TButton", state="disabled",
                                   command=lambda: self.build(True))
        self.both_btn.pack(side="left")
        ttk.Label(row, style="Sub.TLabel", text="Put the controller in update mode first: off, hold L3, plug it in.").pack(
            side="left", padx=14)
        self.build_state = tk.StringVar(value="Not built yet")
        ttk.Label(b0, textvariable=self.build_state, style="Sub.TLabel", wraplength=740).pack(anchor="w", pady=(8, 0))

        b1 = self.card(f, "Step 1: build")
        row = ttk.Frame(b1)
        row.pack(anchor="w")
        self.build_btn = ttk.Button(row, text="Build firmware", command=self.build)
        self.build_btn.pack(side="left")
        self.save_btn = ttk.Button(row, text="Save build\u2026", command=self.save_built, state="disabled")
        self.save_btn.pack(side="left", padx=8)

        b2 = self.card(f, "Step 2: flash")
        ttk.Label(b2, justify="left", text=(
            "Update mode: turn the controller off, unplug it, hold L3 and plug it in.\n"
            "Keep it plugged in. A \"No such device\" line at the very end is normal: the controller restarts.")
                  ).pack(anchor="w")
        row = ttk.Frame(b2)
        row.pack(anchor="w", pady=(10, 0))
        if CAN_TALK:
            self.flash_btn = ttk.Button(row, text="Flash built firmware", command=self.flash, state="disabled")
            self.flash_btn.pack(side="left")
            ttk.Button(row, text="Read controller info", command=self.read_info).pack(side="left", padx=8)
            self.confirm_btn = ttk.Button(row, text="Confirm installed version", command=self.confirm,
                                          state="disabled")
            self.confirm_btn.pack(side="left")
            ttk.Label(b2, style="Hint.TLabel", text=(
                "Needs administrator rights: Windows asks when the app starts." if IS_WIN else
                "Asks for your password: the kernel only lets administrators send the updater's commands.")
                      ).pack(anchor="w", pady=(8, 0))
            self._admin_note(b2)
        else:
            self.flash_btn = ttk.Button(row, text="Open the built updater", command=self.open_built,
                                        state="disabled")
            self.flash_btn.pack(side="left")
            self.confirm_btn = None

    def _page_recovery(self, f):
        self.page_header(f, "Recovery and backup", "Back up your controller's own firmware, with no download: the "
                         "backup is taken in the chip's built-in recovery mode, which cannot be erased. A backup "
                         "of your own firmware is also what you can build modified firmware from.")
        f = self.scroll_area(f)
        st = "normal" if CAN_TALK else "disabled"
        c = self.card(f, "Controller stuck in recovery mode? Repair it")
        ttk.Label(c, wraplength=740, justify="left", text=(
            "If an update was cut off or went wrong, the controller starts the chip's recovery loader instead of "
            "its firmware (it shows up as \"Generic Bootloader\"). Repair writes the firmware and startup area "
            "from one of your backups and checks every sector. Your settings and pairings stay as they are; "
            "a copy of the flash is saved before anything is written.")).pack(anchor="w")
        row = ttk.Frame(c)
        row.pack(anchor="w", pady=(10, 0))
        self.repair_btns = [ttk.Button(row, text="Repair from my latest backup", command=self.rec_repair_latest,
                                       state="disabled"),
                            ttk.Button(row, text="Repair from a backup…", command=self.rec_repair, state="disabled")]
        for i, b in enumerate(self.repair_btns):
            b.pack(side="left", padx=(0 if i == 0 else 8, 0))

        c = self.card(f, "1. Start recovery mode (controller in update mode)")
        ttk.Label(c, wraplength=740, justify="left", text=(
            "Turn the controller off, hold L3 and plug it in (update mode). The app sends a small generated "
            "update. The controller replaces its 4 KB startup area with a recovery routine and restarts in "
            "recovery mode by itself. The firmware and your settings are not touched.")).pack(anchor="w")
        row = ttk.Frame(c)
        row.pack(anchor="w", pady=(10, 0))
        self.rec_enter_btn = ttk.Button(row, text="Start recovery mode", command=self.rec_enter, state=st)
        self.rec_enter_btn.pack(side="left")

        c = self.card(f, "2. Back up, then start the firmware again (controller in recovery mode)")
        ttk.Label(c, wraplength=740, justify="left", text=(
            "Reads the whole flash twice and saves it only if both reads match. Then writes a new startup area "
            "built from your own firmware, so the controller starts as before. The new startup area also lets "
            "you reach recovery mode any time: hold Turbo while plugging in. On the Warrior Lite that comes with "
            "your first build (hold the gear button), on the ES01 too (hold Turbo).")).pack(anchor="w")
        row = ttk.Frame(c)
        row.pack(anchor="w", pady=(10, 0))
        self.rec_dump_btn = ttk.Button(row, text="Back up and restart firmware…", command=self.rec_backup,
                                       state=st)
        self.rec_dump_btn.pack(side="left")

        c = self.card(f, "Other recovery tools (recovery mode)")
        row = ttk.Frame(c)
        row.pack(anchor="w")
        self.check_btn = ttk.Button(row, text="Check a backup file…", command=self.check_backup_file)
        self.rec_other = [ttk.Button(row, text="Check connection", command=self.rec_info, state=st),
                          ttk.Button(row, text="Back up only…", command=self.rec_dump_only, state=st),
                          ttk.Button(row, text="Restore a full backup…", command=self.rec_restore, state=st)]
        for i, b in enumerate(self.rec_other + [self.check_btn]):
            b.pack(side="left", padx=(0 if i == 0 else 8, 0))
        ttk.Label(c, style="Hint.TLabel", wraplength=740, justify="left", text=(
            "Restore writes a whole backup back, including the startup area it was taken with. Use a backup "
            "from step 2 after the controller was restarted, or take a new one with \"Back up only\".")
                  ).pack(anchor="w", pady=(8, 0))
        self._admin_note(c)
        self.root.after(500, self._dev_tick)

    def _page_look(self, f):
        self.page_header(f, "Appearance", "Pick a theme; it is used at once and remembered.")
        f = self.scroll_area(f)
        c = self.card(f, "Dark themes")
        self.tiles = {}
        self._tiles(c, [n for n, t in theme.THEMES.items() if t[0]])
        c = self.card(f, "Light themes")
        self._tiles(c, [n for n, t in theme.THEMES.items() if not t[0]])
        c = self.card(f, "Explanations")
        ttk.Checkbutton(c, text="Always show the explanations, not only behind the ?", variable=self.full_help,
                        command=self._toggle_help).pack(anchor="w")
        self._mark_tile()

    def _tiles(self, c, names):
        """Small pictures of the themes, to click on."""
        g = ttk.Frame(c)
        g.pack(anchor="w")
        for i, n in enumerate(names):
            p = theme.palette(n)
            t = tk.Canvas(g, width=138, height=74, highlightthickness=2, bd=0, background=p["bg"], cursor="hand2", takefocus=1)
            t.theme_back = False
            t.create_rectangle(0, 0, 34, 80, fill=p["side"], width=0)
            for y in (12, 24, 36):
                t.create_line(8, y, 26, y, fill=p["accent"] if y == 12 else p["muted"], width=3)
            t.create_rectangle(42, 10, 132, 48, fill=p["card"], outline=p["border"])
            t.create_line(50, 20, 96, 20, fill=p["text"], width=3)
            t.create_line(50, 30, 84, 30, fill=p["muted"], width=2)
            t.create_rectangle(104, 34, 126, 42, fill=p["accent"], width=0)
            t.create_text(42, 61, text=n, anchor="w", fill=p["text"], font="TkDefaultFont")
            t.grid(row=i // 5, column=i % 5, padx=(0, 10), pady=(0, 10))
            for ev in ("<Button-1>", "<Return>", "<space>"):
                t.bind(ev, lambda _e, n=n: self.set_theme(n))
            self.tiles[n] = t

    def _mark_tile(self):
        for n, t in self.tiles.items():
            on = n == self.theme_var.get()
            t.configure(highlightbackground=self.theme.p["accent"] if on else theme.palette(n)["border"],
                        highlightcolor=self.theme.p["text"])

    def _dev_tick(self):
        """Refresh what is plugged in and enable only the recovery buttons that fit."""
        state, text = devices.mode()
        self.dev_text.set(text)
        self.dot.itemconfig(self.dot_id, fill=self.theme.p[{devices.NONE: "off_text", devices.NORMAL: "good", devices.UPDATE: "accent",
                                                           devices.RECOVERY: "warn"}[state]])
        if CAN_TALK:
            self.rec_enter_btn.config(state="normal" if state == devices.UPDATE else "disabled")
            rec = "normal" if state == devices.RECOVERY else "disabled"
            self.rec_dump_btn.config(state=rec)
            for b in self.rec_other + self.repair_btns:
                b.config(state=rec)
            if state == devices.RECOVERY and state != getattr(self, "_last_state", None):
                self.log("The controller is in recovery mode. If it got there by itself after an update, use "
                         "\"Repair from my latest backup\" on Backup and recovery.")
            self._last_state = state
        self._steps()
        self.root.after(2000, self._dev_tick)

    # ------------------------------------------------------------ config <-> UI
    def _load_cfg_into_ui(self):
        self._load_lite_ui()
        self._load_es_ui()
        c = F.normalize(self.cfg)
        self.chaos_target = c["target"]
        self.target_var.set(self._selected())
        self.ver_var.set(c["version"])
        self.ds4_var.set(c.get("ds4", False))
        self._mode_values()
        lab = self._mode_labels()
        self.none_var.set(lab[c["power_on"]["none"]])
        for v in self.mode_btn.values():
            v.set(NOT_USED)
        for k in self.BTN_LABELS:                       # in the firmware's order; one button per mode since 2.6
            m = c["power_on"]["buttons"].get(k)
            if m and self.mode_btn[m].get() == NOT_USED:
                self.mode_btn[m].set(self.BTN_LABELS[k])
            elif m:
                self.log(f"[info] {self.BTN_LABELS[k].rstrip(' *')} also started {lab[m]} mode. Each mode has one button now, so it is left out.")
        self._mode_values()
        self.meter_var.set(c["battery_meter"])
        for v, x in zip(self.level_vars, c.get("battery_levels", F.METER_LEVELS_STOCK)):
            v.set(str(x))
        self.turbo_rec_var.set(c.get("turbo_recovery", False))
        self.charger_var.set(c["charger_nyxi"])
        self.turbo_off_var.set(c.get("turbo_off", False))
        self.keep_var.set(c.get("usb_keep", False))
        self.motion_var.set(c.get("motion_fast", False))
        self.lowbat_var.set(c.get("low_battery", False))
        self.mswitch_var.set(c.get("mode_switch", False))
        self.home_var.set(c.get("home_switch", True))
        self.profiles_var.set(c.get("profiles", False))
        self._profiles_state()
        for v, b in zip(self.back_vars, c.get("back_buttons") or ["stock"] * 4):
            v.set(BACK_LABELS.get(b, BACK_LABELS["stock"]))
        self.rate_var.set(RATE_LABELS.get(c.get("ps4_rate", 200), RATE_LABELS[200]))
        self.xrumble_var.set(c.get("xbox_rumble_fix", True))
        self.lightbar_var.set(LIGHTBAR_LABELS.get(c.get("ps4_lightbar", "follow"), LIGHTBAR_LABELS["follow"]))
        self.idle_var.set(IDLE_LABELS.get(str(c.get("idle_off", "stock")), IDLE_LABELS["stock"]))
        for k, v in self.c_name.items():
            v.set(c["names"][k])
            self.c_name_on[k].set(c["names"]["on"][k])
        self.c_shape.set(C_SHAPE_LABELS[c["stick_shape"]])
        self.c_dead.set(C_DEAD_LABELS[str(c["dead_zone"])])
        self.c_full.set(C_FULL_LABELS[str(c["full_tilt"])])
        self._sticks_state()
        self.order_var.set(c["color_order"])
        for s in self.pal_swatches:
            s.refresh()
        for k in range(8):
            self.pl_vars[k].set(c["preset_leds"]["enabled"][k])
        self._pl_changed()
        rp = c["ring_profiles"]
        self.rp_var.set(rp["enabled"])
        for sw in self.rp_swatches.values():
            for s in sw:
                s.refresh()
        self.pblink_var.set(BLINK_LABELS[rp["pairing_blink"]])
        self.rblink_var.set(BLINK_LABELS[rp["reconnect_blink"]])
        self.conn_var.set(rp["while_connected"])
        self.usb_var.set(rp["on_usb"])
        self._ps4_toggled()

    def _read_ui(self):
        c = self.cfg
        c["target"] = self.chaos_target
        c["version"] = self.ver_var.get().strip()
        c["power_on"] = {"none": self._mode_key(self.none_var.get()),
                         "buttons": {k: m for k, t in self.BTN_LABELS.items() for m, v in self.mode_btn.items() if v.get() == t}}
        c["battery_meter"] = self.meter_var.get()
        try:
            c["battery_levels"] = [int(v.get()) for v in self.level_vars]
        except ValueError:
            raise F.FirmwareError("battery light thresholds must be whole numbers")
        c["preset_leds"]["enabled"] = [v.get() for v in self.pl_vars]
        c["turbo_recovery"] = self.turbo_rec_var.get()
        c["charger_nyxi"] = self.charger_var.get()
        c["turbo_off"] = self.turbo_off_var.get()
        c["usb_keep"] = self.keep_var.get()
        c["motion_fast"] = self.motion_var.get()
        c["ds4"] = self.ds4_var.get()
        c["low_battery"] = self.lowbat_var.get()
        c["mode_switch"], c["home_switch"] = self.mswitch_var.get(), self.home_var.get()
        c["profiles"] = self.profiles_var.get() and c["mode_switch"]
        c["back_buttons"] = [next((k for k, t in BACK_LABELS.items() if t == v.get()), "stock")
                             for v in self.back_vars]
        c["ps4_rate"] = next((k for k, v in RATE_LABELS.items() if v == self.rate_var.get()), 200)
        c["xbox_rumble_fix"] = self.xrumble_var.get()
        c["ps4_lightbar"] = next((k for k, v in LIGHTBAR_LABELS.items() if v == self.lightbar_var.get()), "follow")
        c["idle_off"] = next((k for k, v in IDLE_LABELS.items() if v == self.idle_var.get()), "stock")
        c["names"] = {"on": {k: v.get() for k, v in self.c_name_on.items()}, **{k: v.get().strip() for k, v in self.c_name.items()}}
        for key, labels, var in (("stick_shape", C_SHAPE_LABELS, self.c_shape), ("dead_zone", C_DEAD_LABELS, self.c_dead),
                                 ("full_tilt", C_FULL_LABELS, self.c_full)):
            c[key] = next(k for k, t in labels.items() if t == var.get())
        c["color_order"] = self.order_var.get()
        c["ring_profiles"].update(enabled=self.rp_var.get(), pairing_blink=BLINK_KEYS[self.pblink_var.get()],
                                  reconnect_blink=BLINK_KEYS[self.rblink_var.get()],
                                  while_connected=self.conn_var.get(), on_usb=self.usb_var.get())
        return c

    def on_target(self):
        """A controller was selected: show its tabs and the firmware opened for it."""
        new = self.target_var.get()
        if self.busy:
            self.target_var.set(self._selected())
            self.log("Wait for the current step to finish before changing the controller.")
            return
        self._remember(controller=new)
        self._switch_family(FAMILY[new])
        self._set_label(self.src_label)
        self.build_state.set("Ready to build" if self.source else "")
        self._show_family()
        if FAMILY[new] != "chaos" or new == self.chaos_target:
            return
        self.chaos_target = new
        if new == "ech":
            if self.charger_var.get():
                self.log("ECHTPower selected: NYXI charger setting switched off (it is meant for the Chaos battery).")
            self.charger_var.set(False)
        else:
            self.charger_var.set(True)

    def same_color(self, prof):
        leds = self.cfg["ring_profiles"][prof]
        leds[1:] = [leds[0]] * 3
        for s in self.rp_swatches[prof]:
            s.refresh()

    def reset_palette(self):
        self.cfg["palette"][:] = list(F.PALETTE_STOCK)
        for s in self.pal_swatches:
            s.refresh()

    def save_settings(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Settings", "*.json")])
        if path:
            try:
                cfg = self._read_family()
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(cfg, fh, indent=2)
            except (OSError, fw.FirmwareError) as e:
                messagebox.showerror("Settings", f"Could not save the settings:\n{e}")
                return
            self.log(f"Settings saved to {path}")

    def load_settings(self):
        path = filedialog.askopenfilename(filetypes=[("Settings", "*.json")])
        if path:
            try:
                with open(path, encoding="utf-8") as fh:
                    raw = json.load(fh)
                if FAMILY.get(raw.get("target"), "chaos") != self.family:
                    raise ValueError("These settings are for another controller. Select it on the left first.")
                if self.is_lite():
                    lite.check(raw)
                    self.lite_cfg = lite.normalize(raw)
                elif self.is_es():
                    es01.check(raw)
                    self.es_cfg = es01.normalize(raw)
                else:
                    self.cfg = F.load_config(path)
            except (ValueError, OSError, fw.FirmwareError) as e:
                messagebox.showerror("Settings", str(e))
                return
            self._load_cfg_into_ui()
            self.log(f"Settings loaded from {path}")

    # ------------------------------------------------------------ log and threads
    def log(self, text):
        self.q.put(text)
        m = re.search(r"model ID ([0-9a-f]{32}).*?firmware (\d+\.\d\d)", str(text), re.I)
        if m:                                       # printed by the helpers whenever they talk to the controller
            t, last = self.installed_text(bytes.fromhex(m[1]), m[2]), self._app_state().get("last_flashed") or {}
            if (last.get("model"), last.get("version")) == (m[1].lower(), m[2]):
                t = f"{fw.MODELS[bytes.fromhex(m[1])]}, firmware {m[2]}: your build {last['id']}, flashed {last['time']}"
            self.ui(lambda: self.inst_var.set(t))

    @staticmethod
    def installed_text(model, ver):
        name = fw.MODELS.get(model)
        if name is None:
            return f"unknown controller, firmware {ver}"
        if model == fw.MODEL_LITE:
            note = {"1.71": "supported, NYXI's newest that we know of",
                    "1.69": "supported. NYXI's 1.71 is newer (its updater can be opened here too)"}.get(
                ver, "a build with your own version number, or a version not tested with this app")
        elif model == fw.MODEL_ES01:
            note = "supported" if ver == "1.17" else "a build with your own version number, or a version not tested with this app"
        elif ver == "1.00":
            note = "NYXI's original firmware: the app converts it, no download needed"
        else:
            note = "the backup shows whether it can be changed"
        return f"{name}, firmware {ver}: {note}"

    def ui(self, fn):
        self.q.put(("call", fn))

    def _drain(self):
        items = []
        while True:
            try:
                items.append(self.q.get_nowait())
            except queue.Empty:
                break
        if items:
            self.logbox.config(state="normal")
            for it in items:
                if isinstance(it, tuple):
                    it[1]()
                else:
                    self.logbox.insert("end", it + "\n")
            self.logbox.see("end")
            self.logbox.config(state="disabled")
        self.root.after(100, self._drain)

    @staticmethod
    def without_home(text, home=None):
        """The log without the user's name: their folder is written as ~."""
        home = (home or os.path.expanduser("~")).rstrip("/\\")
        if len(home) < 4:
            return text
        for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
            text = re.sub(re.escape(h) + r"(?![\w.-])", "~", text, flags=re.I if os.name == "nt" or "\\" in home else 0)
        return text

    def save_log(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Text", "*.txt")])
        if path:
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(self.without_home(self.logbox.get("1.0", "end")))
            except OSError as e:
                messagebox.showerror("Save log", f"Could not save the log:\n{e}")

    def clear_log(self):
        self.logbox.config(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.config(state="disabled")

    def work(self, title, fn):
        if self.busy:
            messagebox.showinfo("Busy", "Wait for the current task to finish.")
            return
        self.busy = True
        self.status_var.set(title + "…")
        self.log(f"\n== {title}")

        def go():
            try:
                fn()
            except (fw.FirmwareError, RuntimeError, OSError, TimeoutError) as e:
                self.log(f"[FAIL] {e}")
            except Exception as e:                       # keep the app alive, show it in the log
                self.log(f"[ERROR] {e!r}")
            finally:
                self.busy = False
                self.ui(lambda: self.status_var.set("Ready"))
                if getattr(self, "flash_next", False):      # "Build and flash"
                    self.flash_next = False
                    self.ui(self.flash)
        threading.Thread(target=go, daemon=True).start()

    # ------------------------------------------------------------ firmware actions
    def open_source(self):
        path = filedialog.askopenfilename(title="Your backup (.bin), or the official updater (.exe)",
                                          initialdir=self.app_dir(),
                                          filetypes=[("Backup or updater", "*.bin *.exe"), ("All files", "*")])
        if path:
            self.work("Opening firmware source", lambda: self.load_source(path))

    def load_source(self, path):
        """Use a full backup of the controller, an updater .exe or a package .bin as the firmware to build from."""
        with open(path, "rb") as fh:
            raw = fh.read()
        name = os.path.basename(path)
        if len(raw) == fw.FLASH_SIZE and b"FOT\x00" not in raw[:0x1000]:
            self.log(f"Checking backup {name}")
            findings, plan = fw.check_backup(raw)
            for ok, msg in findings:
                self.log(f"   [{' OK ' if ok else 'FAIL'}] {msg}")
            if plan is None:
                self.log("[FAIL] this backup can't be used. A backup can't be repaired from itself: what is "
                         "missing exists only on the controller. Take a new one on the Backup and recovery page.")
                self.ui(lambda: self._set_label("backup not usable"))
                return
            pkg, slot = fw.package_from_backup(raw)
            kind = "backup"
        else:
            pkg, kind = fw.load(raw), "updater"
        code = fw.code_of(pkg)
        self.log(f"Opened {name}: {fw.MODELS.get(pkg.model_id, pkg.model_id.hex())}, version {fw.vstr(pkg.version)}")
        if lite.is_lite(pkg) or es01.is_es01(pkg):
            self._load_other(path, name, pkg, code, kind)
            return
        found, notes = F.read_settings(code, self.cfg.get("color_order", "rgb"))
        tried = None
        try:
            stock, undone = F.to_stock(code)
        except fw.FirmwareError:
            tried = self._try_untested(path, pkg, code, kind)
            if not tried:
                return
            stock, undone = tried["code"], False
        build = fw.identify(stock) or f"untested version {fw.vstr(pkg.version)}"
        converted = not undone and not tried and stock != code
        if converted:
            self.log(f"[ OK ] NYXI's original Chaos firmware, version {fw.vstr(pkg.version)}: converted, and the result is "
                     f"exactly {build}. All options are available, no download needed.")
            found, notes = F.read_settings(stock, self.cfg.get("color_order", "rgb"))
            found["charger_nyxi"] = True                    # NYXI's own charger setting stays
        elif tried:
            found, notes = F.read_settings(stock, self.cfg.get("color_order", "rgb"))
            found["charger_nyxi"] = pkg.model_id == fw.MODEL_CHAOS and "charger_nyxi" not in tried["missing"]
        elif undone:
            self.log(f"[ OK ] firmware built by this tool; its changes were undone, giving {build}")
        else:
            self.log(f"[ OK ] recognised {build}, unmodified")
        self._switch_family("chaos")
        self.source, self.code, self.built, self.built_path = pkg, stock, None, None
        self.trial = tried
        if undone or kind == "backup":
            from . import startup
            _, _, _, boot = fw.regions(pkg.data)
            found["turbo_recovery"] = (startup.make_slot(bytes(0x3C0))[0x400:]
                                       == bytes(pkg.data[boot + 0x400:boot + 0x1000]))
            found["target"] = "chaos" if pkg.model_id == fw.MODEL_CHAOS else "ech"
            found["version"] = "1.05" if converted else fw.vstr(pkg.version)
            found["names"] = {**F.default_config(found["target"])["names"], **found["names"]}
            self.cfg.update(F.normalize(found))
            self.log("[ OK ] settings read from this firmware: " + ", ".join(notes)
                     + (", Turbo recovery" if found["turbo_recovery"] else "")
                     + f"; version {found['version']}")
            if found["stick_shape"] == "stock":
                self.log("[info] round sticks are off in it: see Sticks > Shape")
            self.ui(self._load_cfg_into_ui)
        label = f"{name}\n{build}" + (" (from your backup)" if kind == "backup" else "")
        self._remember(last_source=os.path.abspath(path))
        self.ui(lambda: (self._set_label(label),
                         self.build_state.set("Ready to build"), self._select_loaded()))

    def _load_other(self, path, name, pkg, code, kind):
        """Warrior Lite or ES01 firmware."""
        from . import startup
        es = es01.is_es01(pkg)
        mod, fam = (es01, "es01") if es else (lite, "lite")
        stock, undone = mod.to_stock(code) if fw.identify(code) is None else (code, False)
        build = fw.identify(stock)
        tried = None
        if build is None:
            tried = self._try_untested(path, pkg, code, kind)
            if not tried:
                return
            build = f"untested version {fw.vstr(pkg.version)}"
        else:
            self.log(f"[ OK ] {'built by this tool; its changes were undone, giving' if undone else 'recognised'} {build}")
        self._switch_family(fam)
        self.source, self.code, self.built, self.built_path = pkg, stock, None, None
        self.trial = tried
        if undone:
            cfg = mod.read_settings(code)
            _, _, _, boot = fw.regions(pkg.data)
            own = pkg.data[boot + 0x400:boot + 0x1000]
            cfg["turbo_recovery"] = startup.es01_recovery(own) if es else startup.lite_recovery(own)
            if fw.vstr(pkg.version) not in ("1.17", "1.69", "1.71"):       # builds up to 2.3.0 kept NYXI's number
                cfg["version"] = fw.vstr(pkg.version)
            self.log(f"[ OK ] settings read from this firmware; build version {cfg['version']}")
            if cfg["stick_shape"] == "stock":
                self.log("[info] round sticks are off in it: see Shape on the sticks page")
            if es:
                self.es_cfg = cfg
            else:
                self.lite_cfg = cfg
        self._remember(last_source=os.path.abspath(path))
        label = f"{name}\n{build}" + (" (from your backup)" if kind == "backup" else "")
        self.ui(lambda: (self._load_es_ui() if es else self._load_lite_ui(), self._set_label(label),
                         self.build_state.set("Ready to build"), self._select_loaded()))

    def _try_untested(self, path, pkg, code, kind):
        """A version this tool doesn't know. Returns what can be done with it ({"code", "missing", ...}), or None
        after explaining why it isn't used."""
        is_es, is_lite, ver = es01.is_es01(pkg), lite.is_lite(pkg), fw.vstr(pkg.version)
        updater = ("a backup of firmware 1.17" if is_es else "NYXI's Warrior 1.71 updater (.exe)" if is_lite else
                   "the ECHTPower 1.05 updater (.exe)")
        self.untested_path, why, res = path, None, None
        if kind == "backup":
            self.log(f"[ OK ] this backup is good: keep it, it can restore the controller to {ver}.")
        if is_lite and lite.has_our_code(code):
            why = "it already has changes from this tool on an untested version. Open your original backup instead"
        elif kind != "backup":
            why = "untested versions are only patched from a backup of your own controller, so you can always go back"
        elif not self._app_state().get("allow_untested"):
            why = (f"version {ver} is untested. Turn on \"Allow patching untested versions\" on the Get started page, "
                   f"or open {updater}")
        elif is_lite or is_es:
            mod = es01 if is_es else lite
            b = mod.find_build(code)
            res = {"code": code, "missing": list(b.missing), "build": b}
            if len(b.missing) == len(mod.NEEDS):
                why, res = f"none of the places to change were found in version {ver}. Open {updater}", None
        else:
            x = trial.examine(code)
            if x is None or len(x[1]) == len(trial.OPTIONS):
                why = f"version {ver} is too different from ECHTPower 1.05. Open {updater}"
            else:
                res = {"code": x[0], "missing": x[1]}
                self.log(f"   {x[2]:.1%} of version {ver} is the same as ECHTPower 1.05 once converted")
        if why:
            self.log(f"[FAIL] not opened for building: {why}.")
            self._switch_family("lite" if is_lite else "es01" if is_es else "chaos")
            self.source = self.code = self.built = self.built_path = self.trial = None
            self.ui(lambda: (self._set_label(f"version {ver}: backup OK, not\nopened for building (see log)" if kind == "backup"
                                             else "firmware not supported (see log)"), self._select_loaded()))
            return None
        names = es01.OPTION_NAMES if is_es else lite.OPTION_NAMES if is_lite else {k: v[0] for k, v in trial.OPTIONS.items()}
        self.log(f"[WARN] version {ver} is untested. What the search found:")
        for o, n in names.items():
            self.log(f"   [{'FAIL' if o in res['missing'] else ' OK '}] {n}")
        res.update(sha=hashlib.sha256(code).hexdigest(), version=ver)
        return res

    def build(self, then_flash=False):
        if not self.source:
            messagebox.showinfo("Build", "Open your backup (or the official updater) first: left panel, "
                                "\"Open firmware…\". The Backup and recovery page makes a backup.")
            return
        try:
            mod = {"lite": lite, "es01": es01}.get(self.family)
            cfg = json.loads(json.dumps(self._read_family()))
        except fw.FirmwareError as e:
            messagebox.showerror("Build", str(e))
            return

        t = self.trial
        first = bool(t) and not self.trial_ok.get()
        ui_cfg = json.loads(json.dumps(cfg))

        def go():
            nonlocal cfg
            if first:                               # untested version: prove the way back before anything else
                code, changes, version, model = fw.code_of(self.source), [], self.source.version, self.source.model_id
                cfg["turbo_recovery"] = True
                self.log("Untested version, first build: only recovery mode (hold " + self._recovery_key() + " "
                         "while plugging in). Your options come in the next build.")
            elif mod:
                if t:
                    cfg = mod.without(cfg, t["missing"])
                    cfg["turbo_recovery"] = True
                code, changes = mod.apply(self.code, cfg, self.log, t and t["build"])
                version, model = mod.version_number(cfg), self.source.model_id
            else:
                if t:
                    cfg = trial.without(cfg, t["missing"])
                    cfg["turbo_recovery"] = True
                code, version, model, changes = F.apply(self.code, cfg, self.log)
            for addr, n, what in changes:
                self.log(f"   change {addr:#010x} ({n:3d} bytes): {what}")
            pkg = fw.rebuild(self.source, code, model, version, own_startup=cfg.get("turbo_recovery", False),
                             stamp=int(time.time()))
            _, _, _, boot = fw.regions(pkg.data)
            from . import startup
            if startup.make_slot(bytes(0x3C0), startup.layout(model)[3])[0x400:] == bytes(
                    pkg.data[boot + 0x400:boot + 0x1000]):
                self.log(f"   startup slot: this project's startup routine (hold {self._recovery_key()} while plugging in = "
                         "recovery mode)")
            bad = 0
            for ok, msg in fw.verify(pkg):
                self.log(f"   [{' OK ' if ok else 'FAIL'}] {msg}")
                bad += not ok
            if fw.code_of(pkg) != code:
                bad += 1
                self.log("   [FAIL] rebuilt package does not decode back to the patched code")
            if bad:
                self.log("[FAIL] build failed its checks")
                self.ui(lambda: self.build_state.set("Build failed its checks"))
                return
            self.built = pkg
            self.build_info = {"ui": ui_cfg, "first": first, "time": datetime.datetime.now(), "id": self._build_id(pkg),
                               "base": fw.identify(self.code) or "untested version"}
            msg = (f"Built {fw.MODELS[model]} version {fw.vstr(version)}: "
                   + ("recovery mode only (first build)" if first else f"{len(changes)} changes") + ", every check passed")
            self.log("[ OK ] " + msg)
            self.log(f"[ OK ] build ID {self.build_info['id']}, based on {self.build_info['base']}")
            ext = ".exe" if pkg.is_exe else ".bin"
            path = os.path.join(self.app_dir(), f"{self._built_name()}_{datetime.datetime.now():%Y-%m-%d_%H%M%S}{ext}")
            try:
                with open(path, "wb") as fh:
                    fh.write(self._built_bytes())
                self.built_path = path
                if t:                                # untested version: always build from the backup
                    self.log(f"[ OK ] saved {path}")
                else:
                    self.source = pkg                # the new build is now the firmware you edit from
                    self._remember(last_source=path)
                    self.log(f"[ OK ] saved {path}; it is now the loaded firmware")
                    self.ui(lambda: self._set_label(f"{os.path.basename(path)}\nyour build"))
            except OSError as e:
                self.built_path = None
                self.log(f"[WARN] could not save the build next to the app ({e}); use Save…")
            self.ui(lambda: (self.build_state.set(msg), self.save_btn.config(state="normal"),
                             self.flash_btn.config(state="normal"),
                             self.confirm_btn and self.confirm_btn.config(state="normal")))
            if then_flash:
                self.flash_next = True
        self.work("Building firmware", go)

    def _built_name(self):
        if lite.is_lite(self.built):
            return f"WarriorLite_custom_v{fw.vstr(self.built.version).replace('.', '')}"
        if es01.is_es01(self.built):
            return f"ES01_custom_v{fw.vstr(self.built.version).replace('.', '')}"
        t = "Chaos" if self.built.model_id == fw.MODEL_CHAOS else "ECHTPower"
        return f"SP5248LED_{t}_custom_v{fw.vstr(self.built.version).replace('.', '')}"

    def _built_bytes(self):
        return self.built.container if self.built.is_exe else bytes(self.built.data)

    def save_built(self):
        if not self.built:
            return
        ext = ".exe" if self.built.is_exe else ".bin"
        path = filedialog.asksaveasfilename(defaultextension=ext, initialfile=self._built_name() + ext)
        if path:
            try:
                with open(path, "wb") as fh:
                    fh.write(self._built_bytes())
            except OSError as e:
                messagebox.showerror("Save", f"Could not save the firmware:\n{e}")
                return
            self.log(f"Saved {path}")

    def _temp_built(self):
        if getattr(self, "built_path", None) and os.path.exists(self.built_path):
            return self.built_path
        ext = ".exe" if self.built.is_exe else ".bin"
        fd, path = tempfile.mkstemp(prefix=self._built_name() + "_", suffix=ext)   # private, never a shared name
        with os.fdopen(fd, "wb") as fh:
            fh.write(self._built_bytes())
        self.built_path = path
        return path

    def _finish(self, code, what):
        self.log(f"[ OK ] {what} finished" if code == 0 else f"[FAIL] {what} ended with code {code}")

    def flash(self):
        if not self.built:
            return
        old = ("Settings were changed after this build, and those changes are NOT in it. To include them, press Cancel "
               "and build again.\n\n") if self._changed_since_build() else ""
        if not messagebox.askokcancel(
                "Flash", old + "Is the controller in update mode (held L3 while plugging in)?\n\n"
                         "Flashing takes about a minute. Keep it plugged in."):
            return
        path, b, i = self._temp_built(), self.built, self.build_info
        what = f"{fw.MODELS[b.model_id]} version {fw.vstr(b.version)}, build ID {i['id']}, built {i['time']:%Y-%m-%d %H:%M:%S}"

        def go():
            if self._build_id(fw.load(path)) != i["id"]:
                self.log(f"[FAIL] nothing was flashed: {path} is no longer the file this app built. Build again.")
                return
            self.log(f"[ OK ] this is your latest build: {what}\n   file: {path}")
            code = runner.run("updater", ["flash", path, "--yes", "--same-version", "--wait", "30"], self.log)
            self._finish(code, "Flashing")
            if code == 0:
                self._remember(last_flashed={"model": b.model_id.hex(), "version": fw.vstr(b.version), "id": i["id"],
                                             "time": f"{datetime.datetime.now():%Y-%m-%d %H:%M}"})
                self.log(f"[ OK ] flashed: {what}")
                self.log(f"   model ID {b.model_id.hex()}, firmware {fw.vstr(b.version)}")
        self.work("Flashing", go)

    @staticmethod
    def _build_id(pkg):
        """Short fingerprint of a build. Every build has its own, even with the same settings."""
        return hashlib.sha256(bytes(pkg.data)).hexdigest()[:8]

    def _changed_since_build(self):
        """Were settings changed after the last build? They are not in it then."""
        try:
            now = json.loads(json.dumps(self._read_family()))
        except fw.FirmwareError:
            return True
        return not self.build_info["first"] and now != self.build_info["ui"]

    def confirm(self):
        if not self.built:
            return
        messagebox.showinfo("Confirm", "Unplug the controller, make sure it is off, then hold L3 and plug it in.")
        path = self._temp_built()
        self.work("Confirming installed version", lambda: self._finish(
            runner.run("updater", ["confirm", path, "--wait", "60"], self.log), "Version check"))

    def read_info(self):
        self.work("Reading controller info", lambda: self._finish(
            runner.run("updater", ["info", "--wait", "60"], self.log), "Reading"))

    def open_built(self):
        if self.built:
            p = self._temp_built()
            self.log(f"Opening {p}")
            runner.open_file(p)

    def rec_enter(self):
        if not messagebox.askyesno("Start recovery mode", "Send the recovery update to the controller in update "
                                   "mode?\n\nIt replaces the 4 KB startup area with a recovery routine; the "
                                   "controller then restarts in recovery mode. Step 2 makes it start normally "
                                   "again."):
            return
        self.work("Recovery: starting recovery mode", lambda: self._finish(
            runner.run("recmode", ["enter", "--complete", "--yes"], self.log), "Start recovery mode"))

    def _ask_backup_path(self):
        path = filedialog.asksaveasfilename(defaultextension=".bin", initialdir=self.app_dir(),
                                            initialfile=f"controller_backup_{datetime.datetime.now():%Y-%m-%d_%H%M}.bin")
        return path                             # an existing file is replaced only once the new copy is complete

    @staticmethod
    def _dump_args(path):
        return ["dump", path, "--keep"] + (["--replace"] if os.path.exists(path) else [])

    def rec_backup(self):
        path = self._ask_backup_path()
        if not path:
            return

        def go():
            code = runner.run("recmode", self._dump_args(path) + ["--rebuild"], self.log)
            self._finish(code, "Backup and restart")
            if code == 0 and os.path.exists(path):
                self.log("Using this backup as the firmware to build from.")
                self.load_source(path)
                self.log("Next: unplug, turn the controller on, set your options, then Build and flash.")
                if self.source:
                    self.ui(lambda: self.show_page(TABS[self.family][0][0]))
        self.work("Recovery: backing up and restarting the firmware", go)

    def check_backup_file(self):
        path = filedialog.askopenfilename(title="Backup to check", filetypes=[("Backup", "*.bin")])
        if not path:
            return

        def go():
            with open(path, "rb") as fh:
                raw = fh.read()
            findings, plan = fw.check_backup(raw)
            self.log(f"Checking {os.path.basename(path)}")
            for ok, msg in findings:
                self.log(f"   [{' OK ' if ok else 'FAIL'}] {msg}")
            self.log("[ OK ] backup is usable" if plan is not None else
                     "[FAIL] backup is not usable; take a new one from the controller")
        self.work("Checking backup", go)

    def rec_dump_only(self):
        path = self._ask_backup_path()
        if path:
            self.work("Recovery: backing up", lambda: self._finish(
                runner.run("recmode", self._dump_args(path), self.log), "Backup"))

    def rec_info(self):
        self.work("Recovery: checking connection", lambda: self._finish(
            runner.run("recovery", ["info"], self.log), "Recovery check"))

    def newest_backup(self):
        """Newest full backup in the app's folder or remembered as the last firmware source."""
        found = []
        d = self.app_dir()
        for n in os.listdir(d):
            path = os.path.join(d, n)
            if n.lower().endswith(".bin") and os.path.isfile(path) and self.firmware_kind(path) == "backup":
                found.append((os.path.getmtime(path), path))
        last = self._app_state().get("last_source")
        if last and os.path.exists(last) and self.firmware_kind(last) == "backup":
            found.append((os.path.getmtime(last), last))
        return max(found)[1] if found else None

    def rec_repair_latest(self):
        path = self.newest_backup()
        if not path:
            messagebox.showinfo("Repair", "No backup found next to the app. Choose one with "
                                "\"Repair from a backup…\".")
            return
        self._repair(path)

    def rec_repair(self):
        path = filedialog.askopenfilename(title="Backup of this controller", initialdir=self.app_dir(),
                                          filetypes=[("Backup", "*.bin")])
        if path:
            self._repair(path)

    def _repair(self, path):
        when = datetime.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M")
        if messagebox.askyesno("Repair", f"Repair the controller from\n{os.path.basename(path)} ({when})?\n\n"
                               "The firmware and startup area are rewritten from this backup and checked. "
                               "Settings and pairings on the controller are kept."):
            self.work("Recovery: repairing", lambda: self._finish(
                runner.run("recmode", ["repair", "--backup", path, "--yes"], self.log), "Repair"))

    def rec_restore(self):
        path = filedialog.askopenfilename(filetypes=[("Backup", "*.bin")])
        if path and messagebox.askyesno("Restore", f"Rewrite the controller's flash from\n{path}?\n\n"
                                        "Only the parts that differ are rewritten, then checked."):
            self._restore(path)

    def _restore(self, path, extra=()):
        def go():
            code = runner.run("recovery", ["restore", path, *extra], self.log, stdin_text="restore\n")
            if code == 3 and not extra:             # bt_flash.OTHER_CONTROLLER: nothing written yet
                self.log("[WARN] stopped before writing: this backup is not from this controller")
                self.ui(lambda: self._restore_other(path))
                return
            self._finish(code, "Restore")
        self.work("Recovery: restoring backup", go)

    def _restore_other(self, path):
        if self.busy:                               # the first try is still closing
            self.root.after(100, lambda: self._restore_other(path))
            return
        if messagebox.askyesno("Restore", "This backup is from another controller. Nothing was written.\n\n"
                               "A backup from another model does not work, and one from another controller of the same "
                               "model gives both the same Bluetooth address. Choose Yes only if this is the right backup "
                               "and the wrong one was restored before.\n\nWrite it anyway?", default="no", icon="warning"):
            self._restore(path, ("--from-another-controller",))


def main():
    root = tk.Tk(className="nyxi-tool")
    try:
        root.iconphoto(True, tk.PhotoImage(file=os.path.join(os.path.dirname(__file__), "icon.png")))
    except tk.TclError:
        pass
    App(root)
    root.mainloop()
