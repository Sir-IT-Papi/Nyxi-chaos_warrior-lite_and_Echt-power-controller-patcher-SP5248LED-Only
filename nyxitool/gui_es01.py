"""The ES01's pages. Its values live in es_cfg (see es01.py), apart from the other controllers' settings."""
import tkinter as tk
from tkinter import ttk

from . import es01, es01fx
from .features import BACK_TARGETS
from .ui_parts import BLINK_KEYS, BLINK_LABELS, FX_KEYS, FX_LABELS, PresetEditor, Swatch

MODES = {"generic": "Generic", "xbox": "Xbox", "switch": "Switch", "ps4": "PS4"}
BUTTONS = {"x": "Sync + X", "y": "Sync + Y", "a": "Sync + A", "b": "Sync + B", "alone": "Sync alone (2 seconds)"}
UNUSED = "not used"
SHAPES = {"round": "Round (recommended)", "stock": "Stock"}
DEAD = {"stock": "stock (about 10 %)", "8": "8 %", "4": "4 % (recommended)", "2": "2 %", "0": "none"}
FULL = {"stock": "stock (very early, about 68 %)", "80": "80 % of the travel (recommended)", "90": "90 % of the travel",
        "95": "95 % of the travel"}
IDLE = {"stock": "after 5 minutes (stock)", 10: "after 10 minutes", 15: "after 15 minutes", 30: "after 30 minutes",
        60: "after 60 minutes", 0: "never"}
BACK = {"stock": "Stock (KeyLinker / macros)", "none": "Off (does nothing)", **{k: t for k, t, _, _ in BACK_TARGETS}}
STEP_NAMES = ("green", "red", "orange", "yellow", "pink", "cyan", "blue", "purple")
ORDERS = {"grb": "normal", "rgb": "red and green swapped"}
NOTE = "ECHTPower ES01, firmware 1.17. Tested in an emulator of the chip, and most options also on a real controller."
ORIGINAL = (
    "\u2022 Hold the light button 3 seconds: lights on or off.\n"
    "\u2022 Light button + R3: steady, breathing, rainbow.\n"
    "\u2022 Light button + L3: next colour step; in rainbow, stop or start it.\n"
    "\u2022 Hold L3 + R3 for 3 seconds: colour menu. L3 = next colour, R3 = save.")


def key_of(labels, var, default):
    return next((k for k, t in labels.items() if t == var.get()), default)


class StickPreview(tk.Canvas):
    """Both stick rings, three LEDs each, coloured by show(18 RGB values)."""

    def __init__(self, parent, size=30):
        self.size, gap = size, size // 4
        super().__init__(parent, width=2 * size + 3 * gap, height=size + 2 * gap, highlightthickness=0, bd=0)
        self.dots, w = [], max(4, size // 6)
        for ring in range(2):
            x, y, m = gap + ring * (size + gap), gap, w / 2
            for i in range(3):
                self.dots.append(self.create_arc(x + m, y + m, x + size - m, y + size - m, start=90 - 120 * (i + 1) + 6, extent=108,
                                                 style="arc", width=w, outline="#000000"))

    def show(self, rgb):
        for i, d in enumerate(self.dots):
            self.itemconfig(d, outline="#%02x%02x%02x" % tuple(rgb[3 * i:3 * i + 3]))


class Es01Pages:
    ES_PAGES = (("e_modes", "Modes and names"), ("e_fixes", "Sticks and fixes"), ("e_lights", "Stick lights"),
                ("e_power", "Power and recovery"))

    def _es_only(self, opt, parent, make):
        before = set(parent.winfo_children())
        make()
        self.e_widgets.setdefault(opt, []).extend(w for w in parent.winfo_children() if w not in before)

    # ------------------------------------------------------------ modes
    def _page_e_modes(self, f):
        self.e_ps4_only = []            # rows that only make sense with PS4 mode
        self.page_header(f, "Modes and names", NOTE)
        f = self.scroll_area(f)
        self.ev = {k: tk.BooleanVar() for k in ("xbox_rumble_fix", "usb_keep", "motion_fast", "turbo_recovery", "stick_fit", "keep_pairings",
                                                "reconnect", "ps4", "ps4_lightbar", "turbo_off")}
        c = self.card(f, "Which button starts which mode", "Hold the button and press sync to pair in that mode. Each mode has one "
                      "button: choosing a mode that is in use swaps the two.")
        self._es_only("mode_buttons", c, lambda: self._es_buttons(c))
        c = self.card(f, "Paired devices")
        self._es_only("keep_pairings", c, lambda: (
            self._option(c, self.ev["keep_pairings"], "Remember one device per mode", "The original firmware remembers one device in "
                         "total. With this, every mode keeps its own. It also makes A and B available as mode buttons.",
                         command=self._es_modes_changed),
            self._option(c, self.ev["reconnect"], "Reconnect with Home + mode button", "With the controller off, press Home together "
                         "with the mode's button, in any order: the controller goes to that mode and its last device. Home alone "
                         "goes to the last device used. Any other button also wakes the controller and does the same as Home alone; "
                         "that is the original behaviour.")))
        c = self.card(f, "PS4 mode (new, off by default)")
        self._es_only("ps4", c, lambda: (
            self._option(c, self.ev["ps4"], "Add a PS4 controller as a fourth mode", "The controller appears as a DualShock 4 "
                         "\"Wireless Controller\": PlayStation icons, gyro, rumble and battery. For PCs, Steam and Android; PlayStation "
                         "consoles will not accept it. Pair it as a new device.", command=self._es_ps4_changed),
            self._option(c, self.ev["ps4_lightbar"], "Games can colour the stick lights", "In PS4 mode, both rings show the colour a "
                         "game gives the light bar.")))
        c = self.card(f, "Bluetooth names", f"Up to {es01.NAME_MAX} plain letters, digits or signs. Modes that are off keep the "
                      "original name. A renamed Switch mode still works as a Switch controller on PCs and phones; on a real "
                      "Switch it is untested. Pair again to see a new name.")
        self._es_only("names", c, lambda: self._es_names(c))

    def _es_buttons(self, c):
        g = ttk.Frame(c)
        g.pack(anchor="w")
        self.e_mode, self.e_mode_was, self.e_mode_row = {}, {}, {}
        for r, (k, t) in enumerate(BUTTONS.items()):
            lb = ttk.Label(g, text=t)
            lb.grid(row=r, column=0, sticky="w", padx=(0, 14), pady=4)
            v = self.e_mode[k] = tk.StringVar()
            cb = ttk.Combobox(g, textvariable=v, state="readonly", width=16, values=list(MODES.values()))
            cb.grid(row=r, column=1, sticky="w")
            cb.bind("<<ComboboxSelected>>", lambda _e, k=k: self._es_swap(k))
            self.e_mode_row[k] = (lb, cb)

    def _es_swap(self, k):
        """A mode has one button: choosing one that is in use swaps. With a device per mode, sync alone may repeat a mode."""
        new, keep = self.e_mode[k].get(), self.ev["keep_pairings"].get()
        for o, v in self.e_mode.items():
            if o != k and v.get() == new != UNUSED and not (keep and "alone" in (o, k)):
                v.set(self.e_mode_was[k])
        self.e_mode_was = {o: v.get() for o, v in self.e_mode.items()}

    def _es_ps4_changed(self):
        if self.ev["ps4"].get():
            self.ev["keep_pairings"].set(True)          # PS4 mode needs its own paired device
        self._es_modes_changed()

    def _es_modes_changed(self):
        """Offer the modes and buttons that the two options allow; give PS4 a button when it is turned on."""
        keep = self.ev["keep_pairings"].get()
        if not keep:
            self.ev["ps4"].set(False)
        ps4, m = self.ev["ps4"].get(), self.e_mode
        for v in m.values():
            if v.get() == MODES["ps4"] and not ps4:
                v.set(UNUSED)
        for k in ("a", "b"):                            # hidden without the option, so they may clash with X and Y
            if keep and m[k].get() in [m[o].get() for o in ("x", "y")]:
                m[k].set(UNUSED)
        if ps4 and MODES["ps4"] not in [v.get() for v in m.values()]:
            free = next((k for k in ("a", "b", "x", "y") if m[k].get() == UNUSED), "a")
            m[free].set(MODES["ps4"])
        if not keep:                                    # as in the original: X, Y and sync alone, three different modes
            left = [t for k, t in MODES.items() if k != "ps4"]
            for k in ("x", "y", "alone"):
                if m[k].get() not in left:
                    m[k].set("")
                else:
                    left.remove(m[k].get())
            for k in ("x", "y", "alone"):
                if not m[k].get():
                    m[k].set(left.pop(0))
        names = [t for k, t in MODES.items() if k != "ps4" or ps4]
        for k, (lb, cb) in self.e_mode_row.items():
            cb.config(values=names + ([UNUSED] if keep else []))
            for w in (lb, cb):
                w.grid() if keep or k not in ("a", "b") else w.grid_remove()
        for w in self.e_ps4_only:
            w.grid() if ps4 else w.grid_remove()
        self.e_mode_was = {k: v.get() for k, v in m.items()}

    def _es_names(self, c):
        g = ttk.Frame(c)
        g.pack(anchor="w")
        self.e_name, self.e_name_on = {}, {}
        for r, (k, t) in enumerate(MODES.items()):
            self.e_name[k], self.e_name_on[k] = tk.StringVar(), tk.BooleanVar()
            b, e = ttk.Checkbutton(g, text=t, variable=self.e_name_on[k]), ttk.Entry(g, textvariable=self.e_name[k], width=36)
            b.grid(row=r, column=0, sticky="w", padx=(0, 12), pady=3)
            e.grid(row=r, column=1)
            if k == "ps4":
                self.e_ps4_only += [b, e]

    # ------------------------------------------------------------ sticks and fixes
    def _page_e_fixes(self, f):
        self.page_header(f, "Sticks and fixes", NOTE)
        f = self.scroll_area(f)
        self.e_shape, self.e_dead, self.e_full = tk.StringVar(), tk.StringVar(), tk.StringVar()
        c = self.card(f, "Sticks")
        self._es_only("round", c, lambda: self._choice(
            c, "Shape", self.e_shape, SHAPES, "The original firmware stretches the circle by a quarter: a perfect circle shows "
            "about 12 % error in a tester. Round brings that to 0 %. On Linux, testers show about 7 % in Xbox and Generic mode even "
            "then: the PC adds its own dead zone there."))
        self._es_only("stick_fit", c, lambda: self._option(
            c, self.ev["stick_fit"], "Fit to each stick's own travel (recommended)", "The original firmware expects a certain travel from "
            "every stick. One that gets less far on one side never reaches the edge there, which testers show as a few % error. With "
            "this, the controller learns how far each stick really goes. Turn both sticks round the edge once after switching on."))
        self._es_only("sticks", c, lambda: (
            self._choice(c, "Dead zone", self.e_dead, DEAD, "How far a stick must move before anything happens. If a stick drifts "
                         "at rest, go one step up."),
            self._choice(c, "Full tilt at", self.e_full, FULL, "Where the game sees 100 %. Later gives finer control near the edge. "
                         "If a stick no longer reaches 100 %, go one step down. Both replace KeyLinker's values.")))
        c = self.card(f, "Buttons")
        self._es_only("back_buttons", c, lambda: self._es_back(c))
        self._es_only("turbo_off", c, lambda: self._option(
            c, self.ev["turbo_off"], "Turn off rapid-fire", "Turbo + a button no longer sets rapid-fire. Turbo still works for recovery "
            "mode."))
        c = self.card(f, "Fixes")
        self._es_only("xbox_rumble_fix", c, lambda: self._option(
            c, self.ev["xbox_rumble_fix"], "Fix Xbox-mode rumble on Linux", "The original firmware ignores the standard rumble "
            "commands, so rumble from the Linux driver and some games never arrived. Same bug and fix as on the Chaos."))
        self._es_only("usb_keep", c, lambda: self._option(
            c, self.ev["usb_keep"], "Stay connected on USB", "The original firmware restarts USB after about a tenth of a second when "
            "no program reads the controller. On Linux that looks like endless connecting and disconnecting. This stops it."))
        self._es_only("motion_fast", c, lambda: self._option(
            c, self.ev["motion_fast"], "Smoother motion controls", "Runs the motion sensor at 208 Hz instead of 52 Hz. Test: gyro aiming "
            "in a Switch game."))

    def _es_back(self, c):
        g = ttk.Frame(c)
        g.pack(anchor="w")
        self.e_back = [tk.StringVar(), tk.StringVar()]
        for k, var in enumerate(self.e_back):
            ttk.Label(g, text=f"Back button {k + 1}").grid(row=0, column=2 * k, padx=(0 if k == 0 else 24, 8), pady=3)
            ttk.Combobox(g, textvariable=var, state="readonly", width=26, values=list(BACK.values())).grid(row=0, column=2 * k + 1)
        ttk.Label(c, style="Hint.TLabel", wraplength=700, justify="left", text=(
            "Off or a fixed button turns macros off for that back button. If left and right are the wrong way round, swap the two "
            "settings.")).pack(anchor="w", pady=(4, 0))

    # ------------------------------------------------------------ lights
    def _page_e_lights(self, f):
        self.page_header(f, "Stick lights", "The original lights stay. You can change their colours, and replace any of the 8 colour "
                         "steps with your own colours per LED and an effect.")
        area = self.scroll_area(f)
        c = self.card(area, "Original lights")
        ttk.Label(c, text=ORIGINAL, justify="left").pack(anchor="w")
        self._es_only("palette", c, lambda: self._es_palette(c))
        c = self.card(area, "Custom steps", "A custom step takes the place of the original colour with that number. Choose it on the "
                      "controller with light button + L3, with the light on \"steady\" (light button + R3). With \"breathing\" it breathes "
                      "too; the original rainbow stays as it is. The previews run the same maths as the controller.")
        self._es_only("lights", c, lambda: self._es_steps(c))
        c = self.card(area, "Colour per mode", "Shows which mode the controller is in while it pairs or reconnects, and if you like while "
                      "it is connected (your steps and the original lights are then not shown).")
        self._es_only("lights", c, lambda: self._es_profile(c))
        c = self.card(area, "More")
        self._es_only("lights", c, lambda: self._es_more(c))

    def _li(self):
        return self.es_cfg["lights"]

    def _es_palette(self, c):
        g = ttk.Frame(c)
        g.pack(anchor="w", pady=(12, 0))
        self.e_pal = []
        for k in range(8):
            ttk.Label(g, text=str(k + 1), style="Sub.TLabel").grid(row=0, column=k, pady=(0, 3))
            s = Swatch(g, lambda k=k: self._li()["palette"][k], lambda v, k=k: self._li()["palette"].__setitem__(k, v), size=34)
            s.grid(row=1, column=k, padx=4)
            self.e_pal.append(s)

        def reset():
            self._li()["palette"][:] = list(es01.STEP_COLORS)
            self._es_refresh()
        ttk.Button(g, text="Original colours", command=reset).grid(row=1, column=8, padx=(16, 0))

    def _es_steps(self, c):
        g = ttk.Frame(c)
        g.pack(anchor="w")
        for col, t in enumerate(("Step", "Left stick", "Right stick", "Effect", "", "Preview")):
            ttk.Label(g, text=t, style="Sub.TLabel").grid(row=0, column=col, sticky="w", padx=6, pady=(0, 4))
        self.e_on, self.e_sw, self.e_fx, self.e_prev = [], [], [], []
        for k in range(8):
            v = tk.BooleanVar()
            ttk.Checkbutton(g, text=f"{k + 1}  {STEP_NAMES[k]}", variable=v, command=self._es_changed).grid(
                row=k + 1, column=0, sticky="w", padx=(0, 10), pady=3)
            self.e_on.append(v)
            row = []
            for side in range(2):
                box = ttk.Frame(g)
                box.grid(row=k + 1, column=1 + side, padx=6)
                for i in range(3):
                    x = 3 * side + i
                    s = Swatch(box, lambda k=k, x=x: self._li()["presets"]["leds"][k][x], lambda val, k=k, x=x: self._es_led(k, x, val),
                               size=24)
                    s.pack(side="left", padx=2)
                    row.append(s)
            self.e_sw.append(row)
            fv = tk.StringVar()
            cb = ttk.Combobox(g, textvariable=fv, values=list(FX_LABELS.values()), state="readonly", width=16)
            cb.grid(row=k + 1, column=3, padx=6)
            cb.bind("<<ComboboxSelected>>", lambda _e, k=k: self._es_effect(k))
            self.e_fx.append(fv)
            ttk.Button(g, text="Edit\u2026", command=lambda k=k: PresetEditor(self, k, EsPresets(self))).grid(row=k + 1, column=4, padx=6)
            p = StickPreview(g)
            p.grid(row=k + 1, column=5, padx=6)
            self.e_prev.append(p)

    def _es_profile(self, c):
        self.e_prof, self.e_conn, self.e_usb = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        self._option(c, self.e_prof, "Colour per mode", "")
        g = ttk.Frame(c)
        g.pack(anchor="w", pady=(4, 6))
        self.e_prof_sw = {}
        for r, (m, t) in enumerate(MODES.items()):
            row = [ttk.Label(g, text=t)]
            row[0].grid(row=r, column=0, sticky="w", padx=(0, 12), pady=3)
            self.e_prof_sw[m] = []
            for x in range(es01.LEDS):
                s = Swatch(g, lambda m=m, x=x: self._li()["profile"][m][x], lambda v, m=m, x=x: self._es_mode_led(m, x, v), size=26)
                s.grid(row=r, column=1 + x + x // 3, padx=3)
                self.e_prof_sw[m].append(s)
            ttk.Label(g, text="  ").grid(row=r, column=4)

            def same(m=m):
                p = self._li()["profile"]
                p[m] = [p[m][0]] * es01.LEDS
                self._es_refresh()
            b = ttk.Button(g, text="All like the first", command=same)
            b.grid(row=r, column=9, padx=(14, 0))
            if m == "ps4":
                self.e_ps4_only += row + [b] + self.e_prof_sw[m]
        row = ttk.Frame(c)
        row.pack(anchor="w")
        self.e_pblink, self.e_rblink = tk.StringVar(), tk.StringVar()
        for t, v in (("Pairing", self.e_pblink), ("Reconnecting", self.e_rblink)):
            ttk.Label(row, text=t).pack(side="left")
            ttk.Combobox(row, textvariable=v, values=list(BLINK_LABELS.values()), state="readonly", width=16).pack(side="left", padx=(8, 20))
        row = ttk.Frame(c)
        row.pack(anchor="w", pady=(8, 0))
        ttk.Checkbutton(row, text="Also while connected", variable=self.e_conn).pack(side="left")
        ttk.Checkbutton(row, text="Also on USB", variable=self.e_usb).pack(side="left", padx=20)

    def _es_more(self, c):
        self.e_low, self.e_bri, self.e_order = tk.BooleanVar(), tk.StringVar(), tk.StringVar()
        self._option(c, self.e_low, "Low-battery warning", "Below about 10 % (3.50 V) both rings pulse red for 1.5 seconds every 10 seconds, "
                     "in every mode. It stops while charging.")
        self._choice(c, "Brightness of custom steps and mode colours", self.e_bri, {b: f"{b} %" for b in es01.BRIGHTNESS},
                     "The original lights use full brightness. Less saves battery.")
        cb, _ = self._choice(c, "LED colours", self.e_order, ORDERS, "Change this only if red shows as green and green as red after "
                             "flashing.")
        cb.bind("<<ComboboxSelected>>", lambda _e: self._es_changed())

    def _es_led(self, k, x, v):
        self._li()["presets"]["leds"][k][x] = v
        self.e_on[k].set(True)
        self._es_changed()

    def _es_mode_led(self, m, x, v):
        self._li()["profile"][m][x] = v
        self.e_prof.set(True)

    def _es_effect(self, k):
        self._li()["presets"]["effect"][k] = FX_KEYS[self.e_fx[k].get()]
        self.e_on[k].set(True)
        self._es_changed()

    def _es_changed(self):
        self._li()["presets"]["enabled"] = [v.get() for v in self.e_on]
        self._es_refresh()

    def _es_refresh(self):
        li = self._li()
        for s in self.e_pal + sum(self.e_sw, []) + sum(self.e_prof_sw.values(), []):
            s.refresh()
        for k in range(8):
            self.e_fx[k].set(FX_LABELS[li["presets"]["effect"][k]])
        for (kind, _), ed in list(self.editors.items()):
            if kind == "es01":
                ed.refresh()

    def es_frame(self, k, t):
        """What step k shows at t ms, as RGB values."""
        li = self._li()
        if not li["presets"]["enabled"][k]:
            return list(bytes.fromhex(li["palette"][k])) * es01.LEDS
        b = es01fx.frame(es01.preset(li, k), t, 255, li["color_order"] == "rgb")
        if li["color_order"] == "rgb":
            return b
        return [b[3 * i + j] for i in range(es01.LEDS) for j in (1, 0, 2)]

    # ------------------------------------------------------------ power
    def _page_e_power(self, f):
        self.page_header(f, "Power and recovery", NOTE)
        f = self.scroll_area(f)
        self.e_idle = tk.StringVar()
        c = self.card(f, "Power")
        self._es_only("idle_minutes", c, lambda: self._choice(
            c, "Turn off when not used", self.e_idle, IDLE, "Replaces the time set in KeyLinker."))
        c = self.card(f, "Recovery")
        self._option(c, self.ev["turbo_recovery"], "Recovery mode with Turbo (recommended)", "Turn the controller off, hold Turbo and "
                     "plug it in: recovery mode, whatever the firmware does. The light button works too. Your way back if a build "
                     "misbehaves.")

    # ------------------------------------------------------------ settings <-> window
    def _load_es_ui(self):
        c = self.es_cfg = es01.normalize(self.es_cfg)
        for k, v in self.ev.items():
            v.set(bool(c[k]))
        self.e_shape.set(SHAPES[c["stick_shape"]])
        self.e_dead.set(DEAD[str(c["dead_zone"])])
        self.e_full.set(FULL[str(c["full_tilt"])])
        self.e_idle.set(IDLE[c["idle_minutes"]])
        for v, b in zip(self.e_back, c["back_buttons"]):
            v.set(BACK[b])
        self.e_ver.set(c["version"])
        for k, v in self.e_mode.items():
            v.set(MODES.get(c["mode_buttons"][k], UNUSED))
        self._es_modes_changed()
        for k in MODES:
            self.e_name[k].set(c["names"][k])
            self.e_name_on[k].set(c["names"]["on"][k])
        li, pr = c["lights"], c["lights"]["profile"]
        for k in range(8):
            self.e_on[k].set(li["presets"]["enabled"][k])
        self.e_prof.set(pr["enabled"])
        self.e_conn.set(pr["while_connected"])
        self.e_usb.set(pr["on_usb"])
        self.e_pblink.set(BLINK_LABELS[pr["pairing_blink"]])
        self.e_rblink.set(BLINK_LABELS[pr["reconnect_blink"]])
        self.e_low.set(li["low_battery"])
        self.e_bri.set(f"{li['brightness']} %")
        self.e_order.set(ORDERS[li["color_order"]])
        self._es_refresh()

    def _read_es_ui(self):
        c = self.es_cfg
        for k, v in self.ev.items():
            c[k] = v.get()
        c["stick_shape"] = key_of(SHAPES, self.e_shape, "round")
        c["dead_zone"], c["full_tilt"] = key_of(DEAD, self.e_dead, "stock"), key_of(FULL, self.e_full, "stock")
        c["idle_minutes"] = key_of(IDLE, self.e_idle, "stock")
        c["back_buttons"] = [key_of(BACK, v, "stock") for v in self.e_back]
        c["version"] = self.e_ver.get().strip()
        c["mode_buttons"] = {k: key_of(MODES, v, None) for k, v in self.e_mode.items()}
        c["names"] = {"on": {k: v.get() for k, v in self.e_name_on.items()}, **{k: v.get().strip() for k, v in self.e_name.items()}}
        li = c["lights"]
        li["presets"]["enabled"] = [v.get() for v in self.e_on]
        li["profile"].update(enabled=self.e_prof.get(), while_connected=self.e_conn.get(), on_usb=self.e_usb.get(),
                             pairing_blink=BLINK_KEYS[self.e_pblink.get()], reconnect_blink=BLINK_KEYS[self.e_rblink.get()])
        li["low_battery"] = self.e_low.get()
        li["brightness"] = int(self.e_bri.get().split()[0])
        li["color_order"] = key_of(ORDERS, self.e_order, "grb")
        es01.check(c)
        return c


class EsPresets:
    """What the preset editor needs to know about the ES01's steps."""
    kind, leds, title = "es01", es01.LEDS, "Step"
    led_names = ("Left 1", "Left 2", "Left 3", "Right 1", "Right 2", "Right 3")

    def __init__(self, app):
        self.app = app

    def pl(self):
        return self.app._li()["presets"]

    def base(self, k):
        return self.app._li()["palette"][k]

    def enable(self, k):
        self.app.e_on[k].set(True)

    def changed(self, k):
        self.app._es_changed()

    def preview(self, parent):
        return StickPreview(parent, size=84)

    @staticmethod
    def halves(leds):
        return leds[:1] * 3 + leds[3:4] * 3


