"""The app's look: colour themes for ttk, drawn by the app itself (no image files, no extra packages).

A theme is five colours; everything else (hover, borders, muted text ...) is mixed from them. Rounded buttons, fields,
cards and switches are small PNG images made in memory."""
import base64
import struct
import tkinter as tk
import zlib
from tkinter import ttk

# name: (dark?, window, side panel, card, text, accent)
THEMES = {
    "Midnight": (True, "#14181f", "#0f1217", "#1c222b", "#e6ebf2", "#57c8ff"),
    "Graphite": (True, "#1e1e1e", "#171717", "#282828", "#ececec", "#a8b3bd"),
    "Pure black": (True, "#000000", "#000000", "#101010", "#f2f2f2", "#3ea6ff"),
    "Indigo cube": (True, "#1d1a33", "#161328", "#29244a", "#ece9ff", "#9b8cff"),
    "Grape": (True, "#21162b", "#190f21", "#2e1f3c", "#f3e8fb", "#c77dff"),
    "Rose": (True, "#26161d", "#1d1016", "#351f29", "#fbe9ef", "#ff7ea8"),
    "Ember": (True, "#231714", "#1b110f", "#33211c", "#fbeae4", "#ff8552"),
    "Gold": (True, "#1f1b12", "#17140d", "#2d271a", "#f7f0dc", "#f2c14e"),
    "Forest": (True, "#141d17", "#0f1611", "#1e2a22", "#e4f1e7", "#6fcf8a"),
    "Ocean": (True, "#0f1f26", "#0b171d", "#172c36", "#e0f2f7", "#3fd0c9"),
    "Fjord": (True, "#272d3a", "#20252f", "#323a4a", "#e7ecf4", "#8fc1e3"),
    "Phosphor": (True, "#0a0f0a", "#060a06", "#111a11", "#b8f5b8", "#39e75f"),
    "Amber": (True, "#120d05", "#0c0803", "#1d1509", "#ffd48a", "#ffb000"),
    "High contrast": (True, "#000000", "#000000", "#000000", "#ffffff", "#ffe600"),
    "Daylight": (False, "#f3f5f8", "#e8ecf1", "#ffffff", "#1d232b", "#0b66c3"),
    "Paper": (False, "#f4ecdd", "#eae0cc", "#fdf8ee", "#33291b", "#9a4f12"),
    "Mint": (False, "#ebf5f0", "#dcebe3", "#fbfffd", "#17302a", "#0b7560"),
    "Lavender": (False, "#f1eef9", "#e5e0f3", "#fdfcff", "#29233f", "#6240b8"),
    "Blossom": (False, "#fbeff3", "#f3e1e8", "#fffafc", "#3a1f2a", "#b02a5e"),
}
DEFAULT = "Midnight"


def _rgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    """Colour a with the share t (0-1) of colour b."""
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(_rgb(a), _rgb(b)))


def luminance(c):
    f = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (x / 255 for x in _rgb(c))]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def _readable(c, on, text, least=4.5):
    """c, moved towards the text colour until it can be read on every colour in `on`."""
    for i in range(21):
        m = mix(c, text, i / 20)
        if min(contrast(m, x) for x in on) >= least:
            return m
    return text


def palette(name):
    dark, bg, side, card, text, accent = THEMES[name if name in THEMES else DEFAULT]
    strong = name == "High contrast"
    p = {"name": name, "dark": dark, "bg": bg, "side": side, "card": card, "text": text, "accent": accent}
    on = (bg, side, card)
    p["muted"] = _readable(mix(card, text, 0.62 if not strong else 0.9), on, text)
    p["border"] = mix(card, text, 0.16 if not strong else 0.8)
    p["field"] = mix(card, "#000000" if dark else bg, 0.28 if dark else 0.6)
    p["field_border"] = mix(card, text, 0.3 if not strong else 0.9)
    p["button"] = mix(card, text, 0.10)
    p["hover"] = mix(card, text, 0.18)
    p["press"] = mix(card, text, 0.06)
    p["off_text"] = mix(card, text, 0.42)
    p["on_accent"] = max(("#ffffff", "#0b0d10"), key=lambda c: contrast(c, accent))
    p["accent_hover"] = mix(accent, "#ffffff" if dark else "#000000", 0.16)
    p["accent_text"] = _readable(accent, on, text)
    p["nav_on"] = mix(side, accent, 0.24)
    p["nav_hover"] = mix(side, text, 0.09)
    p["good"] = _readable("#5fd07a" if dark else "#1c7a35", on, text)
    p["bad"] = _readable("#ff7b72" if dark else "#c02525", on, text)
    p["warn"] = _readable("#f0b84a" if dark else "#8a5a00", on, text)
    p["log"] = mix(bg, "#000000", 0.25) if dark else mix(card, bg, 0.4)
    return p


# ---------------------------------------------------------------- small images
def _png(w, h, pixel):
    """PNG (base64) from pixel(x, y) -> (r, g, b, a)."""
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            raw += bytes(pixel(x, y))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return base64.b64encode(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def _inside(x, y, x0, y0, x1, y1, r):
    cx, cy = min(max(x, x0 + r), x1 - r), min(max(y, y0 + r), y1 - r)
    return x0 <= x <= x1 and y0 <= y <= y1 and (x - cx) ** 2 + (y - cy) ** 2 <= r * r


SAMPLES = [(i / 4 + 0.125, j / 4 + 0.125) for i in range(4) for j in range(4)]


def _layers(w, h, shapes, stretch=None):
    """Image with shapes drawn over each other; a shape is (colour, function(x, y) -> inside?).

    stretch=(w, h) repeats the middle column and row up to that size. Tk fills a widget by repeating the
    middle of the image, one draw per tile: with a middle of 2 x 2 pixels a large card took seconds."""
    shapes = [(_rgb(c), f) for c, f in shapes]

    def pixel(x, y):
        r = g = b = n = 0
        for dx, dy in SAMPLES:
            for c, f in reversed(shapes):
                if f(x + dx, y + dy):
                    r, g, b, n = r + c[0], g + c[1], b + c[2], n + 1
                    break
        return (r // n, g // n, b // n, n * 255 // 16) if n else (0, 0, 0, 0)
    if not stretch:
        return _png(w, h, pixel)
    small = [[pixel(x, y) for x in range(w)] for y in range(h)]
    pick = lambda i, n, full: i if i < n // 2 else n // 2 if i < full - n // 2 else i - full + n
    xs = [pick(x, w, stretch[0]) for x in range(stretch[0])]
    ys = [pick(y, h, stretch[1]) for y in range(stretch[1])]
    return _png(stretch[0], stretch[1], lambda x, y: small[ys[y]][xs[x]])


def _box(fill, line=None, size=20, r=6, stretch=(120, 40)):
    """Rounded square to stretch: every row in the middle is the same."""
    s = [(line or fill, lambda x, y: _inside(x, y, 0, 0, size, size, r))]
    if line:
        s.append((fill, lambda x, y: _inside(x, y, 1, 1, size - 1, size - 1, r - 1)))
    return _layers(size, size, s, stretch)


def _segment(x, y, x0, y0, x1, y1, half):
    dx, dy = x1 - x0, y1 - y0
    t = max(0, min(1, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
    return (x - x0 - t * dx) ** 2 + (y - y0 - t * dy) ** 2 <= half * half


def _switch(track, knob, on, line=None):
    w, h = 38, 20
    s = [(line or track, lambda x, y: _inside(x, y, 0, 0, 34, h, 10))]
    if line:
        s.append((track, lambda x, y: _inside(x, y, 1, 1, 33, h - 1, 9)))
    cx = 24 if on else 10
    s.append((knob, lambda x, y: (x - cx) ** 2 + (y - 10) ** 2 <= 49))
    return _layers(w, h, s)


def _radio(ring, fill, dot=None):
    s = [(ring, lambda x, y: (x - 9) ** 2 + (y - 9) ** 2 <= 81), (fill, lambda x, y: (x - 9) ** 2 + (y - 9) ** 2 <= 59)]
    if dot:
        s.append((dot, lambda x, y: (x - 9) ** 2 + (y - 9) ** 2 <= 20))
    return _layers(24, 18, s)


def _arrow(colour, up=False):
    y0, y1 = (9.5, 6) if up else (6.5, 10)
    return _layers(16, 16, [(colour, lambda x, y: _segment(x, y, 4.5, y0, 8, y1, 0.9)
                             or _segment(x, y, 8, y1, 11.5, y0, 0.9))])


class Theme:
    """Applies one of the themes to a window. Images are kept here, or Tk would lose them."""
    PARTS = {"": "bg", "Card.": "card", "Side.": "side"}

    def __init__(self, root):
        self.root, self.style = root, ttk.Style(root)
        self.images, self.made = {}, {}
        self.p = palette(DEFAULT)

    def _image(self, key, data):
        self.images[key] = tk.PhotoImage(master=self.root, data=data)
        return self.images[key]

    def use(self, name):
        name = name if name in THEMES else DEFAULT
        self.p = palette(name)
        if name not in self.made:
            self._create(name)
        self.style.theme_use(self.made[name])
        self.root.configure(background=self.p["bg"])
        self.root.option_add("*tearOff", 0)
        return self.p

    def _create(self, name):
        p, s, tid = self.p, self.style, "nyxi-" + name.lower().replace(" ", "-")
        s.theme_create(tid, parent="clam")
        before = s.theme_use()
        s.theme_use(tid)
        img = lambda k, d: self._image(f"{tid}-{k}", d)

        def boxes(elem, normal, *states, border=7, padding=1, sticky="nsew"):
            s.element_create(elem, "image", normal, *states, border=border, sticky=sticky, padding=padding,
                             width=2 * border, height=2 * border)      # least size; without it the image size counts

        edge = p["border"] if name != "High contrast" else p["text"]
        boxes("Nyxi.button", img("b", _box(p["button"], edge)), ("disabled", img("bd", _box(p["press"], p["press"]))),
              ("pressed", img("bp", _box(p["press"], edge))), ("active", img("bh", _box(p["hover"], edge))),
              ("focus", img("bf", _box(p["button"], p["accent"]))))
        boxes("Accent.button", img("a", _box(p["accent"])), ("disabled", img("ad", _box(p["press"], p["press"]))),
              ("pressed", img("ap", _box(p["accent"]))), ("active", img("ah", _box(p["accent_hover"]))),
              ("focus", img("af", _box(p["accent"], p["text"]))))
        boxes("Nav.button", img("n", _box(p["side"])), ("active", img("nh", _box(p["nav_hover"]))),
              ("focus", img("nf", _box(p["side"], p["border"]))))
        boxes("NavOn.button", img("no", _box(p["nav_on"], p["nav_on"] if name != "High contrast" else p["accent"])))
        field = img("f", _box(p["field"], p["field_border"]))
        focus, off = img("ff", _box(p["field"], p["accent"])), img("fd", _box(p["card"], p["border"]))
        for e in ("Entry", "Combobox", "Spinbox"):
            boxes(f"Nyxi{e}.field", field, ("disabled", off), ("focus", focus), ("hover", focus))
        arrow, arrow_off = img("ar", _arrow(p["muted"])), img("ard", _arrow(p["off_text"]))
        s.element_create("Nyxi.Combobox.downarrow", "image", arrow, ("disabled", arrow_off), sticky="")
        s.element_create("Nyxi.spinup", "image", img("su", _arrow(p["muted"], True)), sticky="")
        s.element_create("Nyxi.spindown", "image", img("sd", _arrow(p["muted"])), sticky="")
        line = p["field_border"]
        s.element_create("Nyxi.check", "image", img("c0", _switch(p["field"], p["muted"], False, line)),
                         ("disabled", "selected", img("c1d", _switch(p["hover"], p["off_text"], True))),
                         ("disabled", img("c0d", _switch(p["card"], p["off_text"], False, p["border"]))),
                         ("selected", img("c1", _switch(p["accent"], p["on_accent"], True))),
                         ("active", img("c0h", _switch(p["field"], p["text"], False, p["accent"]))), sticky="")
        s.element_create("Nyxi.radio", "image", img("r0", _radio(line, p["field"])),
                         ("disabled", img("r0d", _radio(p["border"], p["card"]))),
                         ("selected", img("r1", _radio(p["accent"], p["accent"], p["on_accent"]))),
                         ("active", img("r0h", _radio(p["accent"], p["field"]))), sticky="")
        boxes("Nyxi.card", img("card", _box(p["card"], edge, size=26, r=10, stretch=(420, 220))), border=12)
        boxes("Nyxi.thumb", img("t", _box(p["hover"], size=10, r=4, stretch=(12, 80))), ("active", img("th", _box(p["muted"], size=10, r=4, stretch=(12, 80)))),
              border=4)

        s.configure(".", background=p["bg"], foreground=p["text"], fieldbackground=p["field"], troughcolor=p["bg"],
                    selectbackground=p["accent"], selectforeground=p["on_accent"], insertcolor=p["text"],
                    bordercolor=p["border"], lightcolor=p["border"], darkcolor=p["border"], borderwidth=0,
                    focuscolor=p["accent"])
        s.map(".", foreground=[("disabled", p["off_text"])])
        s.layout("TButton", [("Nyxi.button", {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        s.configure("TButton", padding=(12, 5), anchor="center", background=p["card"])
        for n in ("Accent", "Nav", "NavOn"):
            s.layout(n + ".TButton", [(n + ".button", {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        s.configure("Accent.TButton", foreground=p["on_accent"], padding=(16, 6))
        s.map("Accent.TButton", foreground=[("disabled", p["off_text"]), ("!disabled", p["on_accent"])])
        s.configure("Nav.TButton", anchor="w", padding=(12, 6), background=p["side"])
        s.configure("NavOn.TButton", anchor="w", padding=(12, 6), background=p["side"],
                    foreground=_readable(p["accent_text"], (p["nav_on"],), p["text"]))
        for e, inner in (("Entry", "Entry.textarea"), ("Combobox", "Combobox.textarea"), ("Spinbox", "Spinbox.textarea")):
            kids = [(f"{e}.padding", {"expand": "1", "sticky": "nsew", "children": [(inner, {"sticky": "nsew"})]})]
            if e == "Combobox":
                kids.insert(0, ("Nyxi.Combobox.downarrow", {"side": "right", "sticky": ""}))
            if e == "Spinbox":
                kids.insert(0, ("null", {"side": "right", "sticky": "", "children": [
                    ("Nyxi.spinup", {"side": "top", "sticky": "e"}), ("Nyxi.spindown", {"side": "bottom", "sticky": "e"})]}))
            s.layout("T" + e, [(f"Nyxi{e}.field", {"sticky": "nsew", "children": kids})])
            s.configure("T" + e, padding=(8, 5), foreground=p["text"], background=p["card"], arrowcolor=p["muted"])
            s.map("T" + e, foreground=[("disabled", p["off_text"])], fieldbackground=[("disabled", p["card"])],
                  selectbackground=[("readonly", p["field"]), ("!readonly", p["accent"])],
                  selectforeground=[("disabled", p["off_text"]), ("readonly", p["text"]), ("!readonly", p["on_accent"])])
        for w, e in (("TCheckbutton", "Nyxi.check"), ("TRadiobutton", "Nyxi.radio")):
            part = w[1:]
            s.layout(w, [(f"{part}.padding", {"sticky": "nsew", "children": [
                (e, {"side": "left", "sticky": ""}), (f"{part}.label", {"side": "left", "sticky": "nsew"})]})])
            s.configure(w, padding=(0, 3))
        s.layout("Card.Outer.TFrame", [("Nyxi.card", {"sticky": "nsew"})])
        s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Nyxi.thumb", {"expand": "1", "sticky": "nsew"})]})])
        s.configure("Vertical.TScrollbar", troughcolor=p["bg"], background=p["bg"], width=10, relief="flat")
        s.configure("TSeparator", background=p["border"])
        for part, key in self.PARTS.items():
            back = p[key]
            for w in ("TFrame", "TLabel", "TCheckbutton", "TRadiobutton"):
                s.configure(part + w, background=back, foreground=p["text"])
                s.map(part + w, background=[], foreground=[("disabled", p["off_text"])])
            for n, col in (("Title", "text"), ("Head", "text"), ("Brand", "text"), ("Sub", "muted"), ("Hint", "muted"),
                           ("Section", "accent_text"), ("Good", "good"), ("Bad", "bad"), ("Warn", "warn"), ("Help", "accent_text")):
                s.configure(f"{part}{n}.TLabel", background=back, foreground=p[col])
                s.map(f"{part}{n}.TLabel", foreground=[("disabled", p["off_text"])])
        s.theme_use(before)
        self.made[name] = tid
        self._fonts(tid)

    def _fonts(self, tid):
        s, before = self.style, self.style.theme_use()
        s.theme_use(tid)
        for part in self.PARTS:
            for n, f in (("Title", ("TkDefaultFont", 18, "bold")), ("Brand", ("TkDefaultFont", 14, "bold")),
                         ("Head", ("TkDefaultFont", 11, "bold")), ("Section", ("TkDefaultFont", 8, "bold")),
                         ("Help", ("TkDefaultFont", 9, "bold"))):
                s.configure(f"{part}{n}.TLabel", font=f)
        s.theme_use(before)

    # ------------------------------------------------------------ widgets
    def paint(self, widget, part=""):
        """Give a widget and everything in it the right background: window, side panel or card."""
        kids = widget.winfo_children()
        part = getattr(widget, "theme_part", part)
        if isinstance(widget, (ttk.Frame, ttk.Label, ttk.Checkbutton, ttk.Radiobutton)):
            name = str(widget.cget("style")) or widget.winfo_class()
            for known in ("Card.", "Side."):
                if name.startswith(known) and name != "Card.Outer.TFrame":
                    name = name[len(known):]
            if name != "Card.Outer.TFrame":
                widget.configure(style=part + name)
        elif isinstance(widget, ttk.Combobox):
            self._popdown(widget)
        elif isinstance(widget, tk.Text):
            widget.configure(background=self.p["log"], foreground=self.p["text"], insertbackground=self.p["text"],
                             selectbackground=self.p["accent"], selectforeground=self.p["on_accent"])
        elif isinstance(widget, tk.Canvas) and getattr(widget, "theme_back", True):
            widget.configure(background=self.p[self.PARTS[part]])
        elif isinstance(widget, tk.Toplevel):
            widget.configure(background=self.p["bg"])
        for w in kids:
            self.paint(w, part)

    def _popdown(self, box):
        p = self.p
        try:
            top = self.root.tk.call("ttk::combobox::PopdownWindow", box)
            self.root.tk.call(f"{top}.f.l", "configure", "-background", p["field"], "-foreground", p["text"],
                              "-selectbackground", p["accent"], "-selectforeground", p["on_accent"], "-borderwidth", 0,
                              "-highlightthickness", 1, "-highlightbackground", p["field_border"],
                              "-highlightcolor", p["field_border"])
        except tk.TclError:
            pass


class Tip:
    """Help text in a small window while the pointer (or the keyboard focus) is on a widget."""

    def __init__(self, widget, text, theme):
        self.widget, self.text, self.theme, self.win, self.job = widget, text, theme, None, None
        widget.bind("<Enter>", self.later, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<Button-1>", self.show, add="+")
        widget.bind("<Destroy>", self.hide, add="+")

    def later(self, _e=None):
        self.cancel()
        self.job = self.widget.after(250, self.show)

    def cancel(self):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None

    def show(self, _e=None):
        self.cancel()
        if self.win:
            return
        p = self.theme.p
        w = self.win = tk.Toplevel(self.widget)
        w.wm_overrideredirect(True)
        w.attributes("-topmost", True)
        text = self.text() if callable(self.text) else self.text
        tk.Label(w, text=text, justify="left", wraplength=420, background=p["card"], foreground=p["text"], padx=12, pady=9,
                 highlightthickness=1, highlightbackground=p["accent"], font="TkDefaultFont").pack()
        w.update_idletasks()
        x = min(self.widget.winfo_rootx() + 22, w.winfo_screenwidth() - w.winfo_reqwidth() - 8)
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        if y + w.winfo_reqheight() > w.winfo_screenheight() - 8:
            y = self.widget.winfo_rooty() - w.winfo_reqheight() - 4
        w.wm_geometry(f"+{max(4, x)}+{max(4, y)}")

    def hide(self, _e=None):
        self.cancel()
        if self.win:
            self.win.destroy()
            self.win = None
