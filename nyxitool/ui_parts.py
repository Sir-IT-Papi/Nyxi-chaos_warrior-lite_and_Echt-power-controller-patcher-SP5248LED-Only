"""Window parts shared by the controllers' pages: labels, colour squares, previews, the preset editor."""
import tkinter as tk
from tkinter import colorchooser, ttk

from . import features as F

FX_LABELS = {"static": "Static", "cycle": "Colour cycle", "puke": "Rainbow puke", "rainbow": "Rainbow",
             "rainbow_spin": "Rainbow spin", "breathe": "Breathe", "strobe": "Strobe", "spin": "Spin",
             "twinkle": "Twinkle", "fire": "Fire", "heartbeat": "Heartbeat", "comet": "Comet",
             "confetti": "Confetti"}
FX_HINTS = {
    "static": "Each LED shows colour 1.",
    "cycle": "Each LED steps through its own colours (set how many below), all LEDs in step. Example: "
             "LEDs 1-2 purple then blue, LEDs 3-4 red then green.",
    "puke": "Every LED starts at its own colour and wanders through the whole spectrum at its own speed "
            "and direction, changing its mind now and then. Ignores the colours.",
    "rainbow": "The whole ring goes through the spectrum together. Ignores the colours.",
    "rainbow_spin": "A rainbow turning round the ring. Ignores the colours.",
    "breathe": "Each LED's colour 1 fades in and out.",
    "strobe": "Short flashes of colour 1.",
    "spin": "The four colour-1s move round the ring, one LED per step.",
    "twinkle": "Colour 1 with white sparkles popping up at random.",
    "fire": "Colour 1 flickering like a candle; warm colours (red, orange) look best.",
    "heartbeat": "Two beats, then a pause, in colour 1.",
    "comet": "A bright head with a fading tail runs round the ring, in each LED's colour 1.",
    "confetti": "Every step each LED gets a new random colour. Ignores the colours.",
}
FX_KEYS = {v: k for k, v in FX_LABELS.items()}
SPEED_LABELS = {"very_slow": "very slow", "slow": "slow", "medium": "medium", "fast": "fast", "very_fast": "very fast"}
SPEED_KEYS = {v: k for k, v in SPEED_LABELS.items()}
FX_USES = {"cycle": "all", "puke": "none", "rainbow": "none", "rainbow_spin": "none", "confetti": "none"}
BLINK_LABELS = {"pulse": "Soft pulse (1 s)", "slow_pulse": "Soft pulse (2 s)", "fast": "Fast blink",
                "slow": "Slow blink", "solid": "Solid"}
BLINK_KEYS = {v: k for k, v in BLINK_LABELS.items()}


class Swatch(tk.Frame):
    """Clickable colour square."""

    def __init__(self, parent, get, set_, size=30, on_change=None):
        super().__init__(parent, width=size, height=size, bd=0, highlightthickness=2,
                         highlightbackground="#555", cursor="hand2")
        self.get, self.set_, self.on_change = get, set_, on_change
        self.bind("<Button-1>", self.pick)
        self.refresh()

    def refresh(self):
        self.config(bg="#" + self.get())

    def pick(self, _e=None):
        res = colorchooser.askcolor(color="#" + self.get(), parent=self)
        if res and res[1]:
            self.set_(res[1].lstrip("#").lower())
            self.refresh()
            if self.on_change:
                self.on_change()


class RingPreview(tk.Canvas):
    """Four LED dots in a row, recoloured by show(12 RGB values)."""

    def __init__(self, parent, size=12, gap=None):
        gap = gap if gap is not None else size // 2
        super().__init__(parent, width=4 * size + 5 * gap, height=size + 2 * gap, highlightthickness=0, bd=0)
        self.dots = [self.create_oval(gap + i * (size + gap), gap, gap + i * (size + gap) + size, gap + size,
                                      fill="#000000", outline="#555") for i in range(4)]

    def show(self, fr):
        for i, d in enumerate(self.dots):
            self.itemconfig(d, fill="#%02x%02x%02x" % tuple(fr[3 * i:3 * i + 3]))


class PresetEditor(tk.Toplevel):
    """Everything about one custom preset: colours per LED, effect, speed, smooth fading, preview."""

    def __new__(cls, app, k, src):
        if (src.kind, k) in app.editors:            # one window per preset
            app.editors[src.kind, k].lift()
            return app.editors[src.kind, k]
        return super().__new__(cls)

    def __init__(self, app, k, src):
        """src: which controller's presets (ChaosPresets below, EsPresets in gui_es01.py)"""
        if (src.kind, k) in app.editors:
            return
        super().__init__(app.root)
        self.app, self.k, self.src = app, k, src
        app.editors[src.kind, k] = self
        self.title(f"{src.title} {k + 1}")
        self.protocol("WM_DELETE_WINDOW", self.close)
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        top = ttk.Frame(body)
        top.pack(fill="x")
        ttk.Label(top, text="Effect").grid(row=0, column=0, sticky="w")
        self.fx_var = tk.StringVar()
        cb = ttk.Combobox(top, textvariable=self.fx_var, values=list(FX_LABELS.values()), state="readonly", width=20)
        cb.grid(row=0, column=1, sticky="w", padx=8, pady=3)
        cb.bind("<<ComboboxSelected>>", lambda e: self._set("effect", FX_KEYS[self.fx_var.get()]))
        ttk.Label(top, text="Speed").grid(row=1, column=0, sticky="w")
        self.speed_var = tk.StringVar()
        cb = ttk.Combobox(top, textvariable=self.speed_var, values=list(SPEED_LABELS.values()), state="readonly",
                          width=12)
        cb.grid(row=1, column=1, sticky="w", padx=8, pady=3)
        cb.bind("<<ComboboxSelected>>", lambda e: self._set("speed", SPEED_KEYS[self.speed_var.get()]))
        self.smooth_var = tk.BooleanVar()
        self.smooth_cb = ttk.Checkbutton(top, text="Smooth (fade between steps)", variable=self.smooth_var,
                                         command=lambda: self._set("smooth", self.smooth_var.get()))
        self.smooth_cb.grid(row=2, column=1, sticky="w", padx=8, pady=3)
        ttk.Label(top, text="Colours per LED").grid(row=3, column=0, sticky="w")
        self.count_var = tk.StringVar()
        self.count_sb = ttk.Spinbox(top, from_=1, to=4, width=4, textvariable=self.count_var, state="readonly",
                                    command=lambda: self._set("count", int(self.count_var.get())))
        self.count_sb.grid(row=3, column=1, sticky="w", padx=8, pady=3)
        self.hint = ttk.Label(body, style="Hint.TLabel", wraplength=520, justify="left")
        self.hint.pack(anchor="w", pady=(8, 8))

        grid = ttk.Frame(body)
        grid.pack(anchor="w")
        self.col_heads = []
        for c in range(4):
            h = ttk.Label(grid, text=f"Colour {c + 1}", style="Sub.TLabel")
            h.grid(row=0, column=1 + c, padx=6)
            self.col_heads.append(h)
        self.cells = []
        for l in range(src.leds):
            ttk.Label(grid, text=src.led_names[l]).grid(row=1 + l, column=0, sticky="w", padx=(0, 8), pady=3)
            row = []
            for c in range(4):
                if c == 0:
                    get = lambda l=l: self.src.pl()["leds"][self.k][l]
                    put = lambda v, l=l: self._colour(l, 0, v)
                else:
                    get = lambda l=l, c=c: self.src.pl()["extra"][self.k][l][c - 1]
                    put = lambda v, l=l, c=c: self._colour(l, c, v)
                sw = Swatch(grid, get, put, size=30)
                sw.grid(row=1 + l, column=1 + c, padx=6, pady=3)
                row.append(sw)
            self.cells.append(row)
        btns = ttk.Frame(body)
        btns.pack(anchor="w", pady=(10, 0))
        ttk.Button(btns, text="All LEDs like LED 1", command=self._all_like_1).pack(side="left")
        ttk.Button(btns, text="Halves alike", command=self._halves).pack(side="left", padx=8)
        ttk.Button(btns, text="Colour 1 from preset colour", command=self._from_palette).pack(side="left")
        pv = ttk.Frame(body)
        pv.pack(anchor="w", pady=(14, 0))
        ttk.Label(pv, text="Preview").pack(side="left", padx=(0, 12))
        self.preview = src.preview(pv)
        self.preview.pack(side="left")
        ttk.Button(body, text="Close", command=self.close).pack(anchor="e", pady=(14, 0))
        app.theme.paint(self)
        self.refresh()

    def _set(self, key, value):
        """Change one setting of this preset (key "enabled" just ticks it after a colour change)."""
        pl = self.src.pl()
        pl[key][self.k] = value
        pl["enabled"][self.k] = True
        self.src.enable(self.k)
        self.src.changed(self.k)

    def _colour(self, l, c, v):
        pl = self.src.pl()
        if c == 0:
            pl["leds"][self.k][l] = v
        else:
            pl["extra"][self.k][l][c - 1] = v
        self._set("enabled", True)

    def _all_like_1(self):
        pl = self.src.pl()
        for l in range(1, self.src.leds):
            pl["leds"][self.k][l] = pl["leds"][self.k][0]
            pl["extra"][self.k][l] = list(pl["extra"][self.k][0])
        self._set("enabled", True)

    def _halves(self):
        pl = self.src.pl()
        first = self.src.halves(list(range(self.src.leds)))      # which LED each one copies
        pl["leds"][self.k] = [pl["leds"][self.k][i] for i in first]
        pl["extra"][self.k] = [list(pl["extra"][self.k][i]) for i in first]
        self._set("enabled", True)

    def _from_palette(self):
        self.src.pl()["leds"][self.k] = [self.src.base(self.k)] * self.src.leds
        self._set("enabled", True)

    def refresh(self):
        pl = self.src.pl()
        fx = pl["effect"][self.k]
        self.fx_var.set(FX_LABELS[fx])
        self.speed_var.set(SPEED_LABELS[pl["speed"][self.k]])
        self.smooth_var.set(pl["smooth"][self.k])
        self.count_var.set(str(pl["count"][self.k]))
        self.smooth_cb.config(state="normal" if fx in F.FX_SMOOTH else "disabled")
        self.count_sb.config(state="readonly" if fx == "cycle" else "disabled")
        uses = FX_USES.get(fx, "first")
        shown = pl["count"][self.k] if uses == "all" else 0 if uses == "none" else 1
        self.hint.config(text=FX_HINTS[fx] + (" Speed and colours do not apply." if fx == "static" else ""))
        for c in range(4):
            for l in range(self.src.leds):
                (self.cells[l][c].grid if c < max(shown, 1) else self.cells[l][c].grid_remove)()
                self.cells[l][c].refresh()
            (self.col_heads[c].grid if c < max(shown, 1) else self.col_heads[c].grid_remove)()

    def close(self):
        self.app.editors.pop((self.src.kind, self.k), None)
        self.destroy()
