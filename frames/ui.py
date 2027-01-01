"""Small, keyboard-accessible Tk controls shared by the desktop views."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

DARK = {
    "bg": "#0c121c",
    "sidebar": "#101925",
    "panel": "#141f2e",
    "well": "#101a28",
    "line": "#27364a",
    "hover": "#21334a",
    "ink": "#f0f5fc",
    "muted": "#a3b3c8",
    "subtle": "#8396b0",
    "accent": "#56e1bc",
    "accentHover": "#7aeacf",
    "onAccent": "#062b26",
    "tint": "#143733",
    "blue": "#89b6ff",
    "danger": "#ff9292",
    "warning": "#f6cd82",
    "ocean": "#0d1c2a",
    "grid": "#182e40",
    "land": "#254960",
    "border": "#365e73",
    "selected": "#238674",
    "path": "#3ba08e",
}
LIGHT = {
    "bg": "#f4f7fa",
    "sidebar": "#eaf0f6",
    "panel": "#ffffff",
    "well": "#f6f9fc",
    "line": "#d8e1eb",
    "hover": "#e1eaf3",
    "ink": "#15283e",
    "muted": "#52677f",
    "subtle": "#5c7188",
    "accent": "#067765",
    "accentHover": "#086455",
    "onAccent": "#ffffff",
    "tint": "#d5f2eb",
    "blue": "#2c61b6",
    "danger": "#b62f42",
    "warning": "#884b0a",
    "ocean": "#e8f3f8",
    "grid": "#d8e8f1",
    "land": "#bad3df",
    "border": "#98becd",
    "selected": "#72c8b6",
    "path": "#3c9687",
}
C = DARK.copy()
UI = "Segoe UI" if sys.platform == "win32" else "Helvetica"
MONO = "Consolas" if sys.platform == "win32" else "Courier"


def font(size=14, bold=False, mono=False):
    family = MONO if mono else UI
    if sys.platform == "win32" and bold and not mono:
        return ("Segoe UI Semibold", -size)
    return (family, -size, "bold" if bold else "normal")


def measure(text, size=14, bold=False, mono=False):
    return tkfont.Font(font=font(size, bold, mono)).measure(text)


def shorten(text, n):
    text = str(text)
    return text if len(text) <= n else text[: n - 1] + "…"


def system_dark(root):
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            ) as key:
                return not winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
        except OSError:
            return True
    if sys.platform == "darwin":
        try:
            return bool(int(root.tk.call("tk::unsupported::MacWindowStyle", "isdark", root._w)))
        except tk.TclError:
            pass
    return sum(root.winfo_rgb(root.default_background)) < 98304


def set_theme(root, theme):
    if not hasattr(root, "default_background"):
        root.default_background = root.cget("bg")
    dark = theme == "Dark" or (theme == "System" and system_dark(root))
    C.update(DARK if dark else LIGHT)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        "Vertical.TScrollbar",
        troughcolor=C["bg"],
        background=C["line"],
        arrowcolor=C["muted"],
        bordercolor=C["bg"],
        lightcolor=C["line"],
        darkcolor=C["line"],
        arrowsize=11,
        gripcount=0,
    )
    style.map("Vertical.TScrollbar", background=[("active", C["hover"])])
    style.configure(
        "TProgressbar",
        troughcolor=C["well"],
        background=C["accent"],
        bordercolor=C["well"],
        lightcolor=C["accent"],
        darkcolor=C["accent"],
    )
    repaint(root)


def paint(widget, **roles):
    widget.roles = {**getattr(widget, "roles", {}), **roles}
    widget.configure(**{option: C[tone] for option, tone in widget.roles.items()})
    return widget


def repaint(widget):
    if hasattr(widget, "roles"):
        paint(widget)
    if hasattr(widget, "redraw"):
        widget.redraw()
    for child in widget.winfo_children():
        repaint(child)


def background(widget):
    return getattr(widget, "roles", {}).get("bg", "bg")


def box(parent, bg=None, **kwargs):
    return paint(tk.Frame(parent, bd=0, **kwargs), bg=bg or background(parent))


def card(parent, bg="panel", pad=18):
    panel = box(parent, bg, highlightthickness=1, padx=pad, pady=pad)
    return paint(panel, highlightbackground="line", highlightcolor="line")


def label(parent, text="", *, size=14, bold=False, mono=False, color="ink", bg=None, **kwargs):
    options = dict(font=font(size, bold, mono), bd=0, anchor="w", justify="left", padx=0, pady=0)
    return paint(tk.Label(parent, text=text, **{**options, **kwargs}), bg=bg or background(parent), fg=color)


def line(parent):
    return box(parent, "line", height=1)


def clear(widget):
    for child in widget.winfo_children():
        child.destroy()


def rounded(canvas, x1, y1, x2, y2, radius, fill, outline="", width=1):
    r = min(radius, (x2 - x1) / 2, (y2 - y1) / 2)
    canvas.create_polygon(
        x1 + r,
        y1,
        x2 - r,
        y1,
        x2,
        y1,
        x2,
        y1 + r,
        x2,
        y2 - r,
        x2,
        y2,
        x2 - r,
        y2,
        x1 + r,
        y2,
        x1,
        y2,
        x1,
        y2 - r,
        x1,
        y1 + r,
        x1,
        y1,
        x1 + r,
        y1,
        smooth=True,
        splinesteps=14,
        fill=fill,
        outline=outline,
        width=width,
    )


def draw_icon(c, name, x, y, size, color):
    """Draw simple scale-independent line icons on a 24-unit grid."""
    s = size / 24
    w = max(1.5, 1.8 * s)

    def points(*values):
        return [(x if i % 2 == 0 else y) + n * s for i, n in enumerate(values)]

    def path(*p):
        c.create_line(*points(*p), width=w, fill=color, capstyle="round", joinstyle="round")

    def circle(a, b, d, e):
        c.create_oval(*points(a, b, d, e), width=w, outline=color)

    if name == "dashboard":
        for i in (3, 14):
            for j in (3, 14):
                rounded(c, *points(i, j, i + 7, j + 7), 1.5, "", color, w)
    elif name == "globe":
        circle(2, 2, 22, 22)
        circle(8, 2, 16, 22)
        path(2, 12, 22, 12)
    elif name == "map":
        path(2, 5, 9, 2, 15, 5, 22, 2, 22, 19, 15, 22, 9, 19, 2, 22, 2, 5)
        path(9, 2, 9, 19)
        path(15, 5, 15, 22)
    elif name == "compare":
        path(3, 7, 20, 7, 16, 3)
        path(21, 17, 4, 17, 8, 21)
    elif name == "tools":
        path(2, 13, 7, 13, 10, 3, 14, 21, 17, 13, 22, 13)
    elif name == "settings":
        for a, b in ((5, 8), (12, 16), (19, 10)):
            path(2, a, b - 3, a)
            circle(b - 2.6, a - 2.6, b + 2.6, a + 2.6)
            path(b + 3, a, 22, a)
    elif name == "star":
        path(
            12,
            2,
            15.1,
            8.4,
            22,
            9.3,
            17,
            14.3,
            18.2,
            21.5,
            12,
            18,
            5.8,
            21.5,
            7,
            14.3,
            2,
            9.3,
            8.9,
            8.4,
            12,
            2,
        )
    elif name == "search":
        circle(3, 3, 17, 17)
        path(15, 15, 21, 21)
    elif name == "recent":
        circle(2, 2, 22, 22)
        path(12, 6, 12, 12, 16, 14)
    elif name == "copy":
        rounded(c, *points(8, 8, 21, 21), 2, "", color, w)
        path(5, 16, 3, 16, 3, 3, 16, 3, 16, 5)
    elif name == "save":
        path(5, 3, 19, 3, 19, 22, 12, 17, 5, 22, 5, 3)
    elif name == "export":
        path(12, 2, 12, 16)
        path(7, 11, 12, 16, 17, 11)
        path(3, 15, 3, 21, 21, 21, 21, 15)
    elif name == "refresh":
        c.create_arc(*points(3, 3, 21, 21), start=50, extent=290, width=w, outline=color, style="arc")
        path(15, 9, 21, 9, 21, 3)
    elif name == "pin":
        circle(5, 2, 19, 16)
        circle(10, 7, 14, 11)
        path(6, 13, 12, 22, 18, 13)
    elif name == "close":
        path(6, 6, 18, 18)
        path(18, 6, 6, 18)
    elif name == "check":
        path(4, 13, 9, 18, 20, 6)
    elif name == "right":
        path(9, 5, 16, 12, 9, 19)
    elif name == "down":
        path(6, 9, 12, 15, 18, 9)
    elif name == "plus":
        path(12, 5, 12, 19)
        path(5, 12, 19, 12)
    elif name == "minus":
        path(5, 12, 19, 12)
    elif name == "external":
        path(5, 19, 19, 5)
        path(7, 5, 19, 5, 19, 17)
    elif name == "network":
        for i, j in ((9, 2), (2, 16), (16, 16)):
            rounded(c, *points(i, j, i + 6, j + 6), 1, "", color, w)
        path(12, 8, 12, 12)
        path(5, 16, 5, 12, 19, 12, 19, 16)


class Icon(tk.Canvas):
    def __init__(self, parent, name, size=20, color="accent", **kwargs):
        super().__init__(parent, width=size, height=size, bd=0, highlightthickness=0, **kwargs)
        paint(self, bg=background(parent))
        self.name, self.size, self.color = name, size, color
        self.redraw()

    def redraw(self):
        self.delete("all")
        draw_icon(self, self.name, 0, 0, self.size, C[self.color])


class Button(tk.Canvas):
    def __init__(
        self,
        parent,
        text,
        command,
        *,
        icon=None,
        kind="normal",
        width=None,
        height=36,
        size=14,
        align="center",
        arrow=False,
        disabled=False,
    ):
        self.text, self.command, self.kind, self.icon = text, command, kind, icon
        self.hover = self.focused = False
        self.align, self.disabled, self.arrow = align, disabled, arrow
        self.font = font(size, True)
        self.icon_size = 19 if height >= 40 else 17
        width = width or measure(text, size, True) + 28 + (25 if icon else 0) + (18 if arrow else 0)
        super().__init__(parent, width=width, height=height, highlightthickness=0, bd=0, takefocus=True)
        paint(self, bg=background(parent))
        self.bind("<Configure>", self.redraw)
        self.bind("<Enter>", lambda e: self._state("hover", True))
        self.bind("<Leave>", lambda e: self._state("hover", False))
        self.bind("<FocusIn>", lambda e: self._state("focused", True))
        self.bind("<FocusOut>", lambda e: self._state("focused", False))
        self.bind("<ButtonRelease-1>", self._click)
        for key in ("<Return>", "<space>"):
            self.bind(key, self.invoke)
        self.redraw()

    def _state(self, name, value):
        setattr(self, name, value)
        self.redraw()

    def _click(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self, event=None):
        if not self.disabled:
            self.command()
        return "break"

    def set(self, **values):
        for key, value in values.items():
            setattr(self, key, value)
        self.redraw()

    def redraw(self, event=None):
        self.delete("all")
        self.configure(cursor="" if self.disabled else "hand2", takefocus=not self.disabled)
        width, height = self.winfo_width(), self.winfo_height()
        if width <= 2 or height <= 2:
            return
        base = background(self)
        style = {
            "primary": ("accent", "accentHover", "onAccent", ""),
            "normal": ("panel", "hover", "ink", "line"),
            "plain": (base, "hover", "muted", ""),
            "link": (base, "tint", "accent", ""),
            "active": ("tint", "tint", "accent", ""),
            "danger": (base, "hover", "danger", ""),
        }[self.kind]
        fill, hover, fg, outline = style
        if self.disabled:
            fill, fg, outline = "well", "subtle", "line"
        elif self.hover:
            fill = hover
        if self.focused:
            outline = "blue"
        rounded(self, 1, 1, width - 1, height - 1, 9, C[fill], C.get(outline, ""), 2 if self.focused else 1)
        x = 15 if self.align == "left" else width / 2
        mid = height / 2
        if self.icon:
            if self.align != "left":
                text_width = tkfont.Font(font=self.font).measure(self.text)
                x -= (self.icon_size + (text_width + 8 if self.text else 0)) / 2
            draw_icon(self, self.icon, x, mid - self.icon_size / 2, self.icon_size, C[fg])
            x += self.icon_size + 8
        if self.text:
            self.create_text(
                x,
                mid,
                text=self.text,
                anchor="w" if self.align == "left" or self.icon else "center",
                fill=C[fg],
                font=self.font,
            )
        if self.arrow:
            draw_icon(self, "down", width - 27, mid - 8, 16, C[fg])


def popup(parent, options):
    # On X11 tk_popup returns while the menu is still visible. Retain the
    # menu until its owner goes away or another menu is opened on that button.
    old = getattr(parent, "menu", None)
    if old is not None:
        old.destroy()
    menu = parent.menu = tk.Menu(
        parent,
        tearoff=False,
        font=font(),
        bg=C["panel"],
        fg=C["ink"],
        activebackground=C["tint"],
        activeforeground=C["accent"],
    )
    for title, command in options:
        menu.add_command(label=title, command=command)
    menu.tk_popup(parent.winfo_rootx(), parent.winfo_rooty() + parent.winfo_height())


class Choice(Button):
    def __init__(self, parent, values, value, command, **kwargs):
        self.values, self.value, self.changed = values, value, command
        super().__init__(parent, value, self.open, arrow=True, align="left", **kwargs)
        self.bind("<Down>", lambda _: self.open())

    def open(self):
        if not self.disabled:
            popup(self, [(item, lambda i=item: self.select(i)) for item in self.values])

    def select(self, value):
        self.set(text=value, value=value)
        self.changed(value)


class Input(tk.Frame):
    """Native editable entry with a hint, focus border and optional leading icon."""

    def __init__(self, parent, hint="", *, icon=None, height=42, size=15):
        super().__init__(parent, height=height, bd=0, highlightthickness=1)
        paint(self, bg="panel", highlightbackground="line", highlightcolor="accent")
        self.pack_propagate(False)
        if icon:
            Icon(self, icon, color="muted").pack(side="left", padx=(13, 0))
        self.var = tk.StringVar(self)
        self.entry = paint(
            tk.Entry(
                self,
                textvariable=self.var,
                font=font(size),
                bd=0,
                relief="flat",
                highlightthickness=0,
                width=1,
            ),
            fg="ink",
            bg="panel",
            insertbackground="accent",
            selectbackground="accent",
            selectforeground="onAccent",
        )
        self.entry.pack(side="left", fill="both", expand=True, padx=12, pady=5)
        self.placeholder = label(self.entry, hint, color="subtle", size=size, cursor="xterm")
        self.placeholder.bind("<Button-1>", lambda _: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda _: self._focus(True))
        self.entry.bind("<FocusOut>", lambda _: self._focus(False))
        self.entry.bind("<Control-a>", self.select_all)
        self.var.trace_add("write", lambda *_: self._hint())
        self._hint()

    def _focus(self, focused):
        paint(self, highlightbackground="accent" if focused else "line")
        self._hint()

    def _hint(self):
        if self.get() or self.entry.focus_get() == self.entry:
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=1, rely=0.5, anchor="w")

    def get(self):
        return self.var.get().strip()

    def set(self, value):
        self.var.set(value)
        self.entry.xview_moveto(0)

    def select_all(self, event=None):
        self.entry.focus_set()
        self.entry.select_range(0, "end")
        self.entry.icursor("end")
        return "break"


class Scroll(tk.Frame):
    """A page with a natural-height interior and an auto-hiding scrollbar."""

    def __init__(self, parent, height=1):
        super().__init__(parent)
        paint(self, bg=background(parent))
        self.canvas = paint(
            tk.Canvas(self, width=1, height=height, highlightthickness=0, bd=0, yscrollincrement=16),
            bg=background(self),
        )
        self.canvas.pack(fill="both", expand=True)
        self.scrollbar = ttk.Scrollbar(self, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.content = box(self.canvas)
        self.window = self.canvas.create_window(0, 0, window=self.content, anchor="nw")
        self.content.bind("<Configure>", self.resize)
        self.canvas.bind("<Configure>", self.resize)

    def resize(self, event=None):
        width = self.canvas.winfo_width()
        height = self.content.winfo_reqheight()
        # Keep the canvas mapped while its children finish measuring. Mutating
        # its grid during Configure can abort Tk's initial layout on Windows.
        if height > self.canvas.winfo_height():
            self.scrollbar.place(relx=1, rely=0, relheight=1, anchor="ne")
            width = max(1, width - self.scrollbar.winfo_reqwidth() - 5)
        else:
            self.scrollbar.place_forget()
            self.canvas.yview_moveto(0)
        self.canvas.itemconfigure(self.window, width=width)
        self.canvas.configure(scrollregion=(0, 0, width, height))

    def top(self):
        self.canvas.yview_moveto(0)


def wheel(event):
    target = event.widget
    while isinstance(target, tk.Misc):
        if isinstance(target, tk.Text) or getattr(target, "owns_wheel", False):
            return
        if isinstance(target, Scroll):
            delta = -1 if event.num == 4 or event.delta > 0 else 1
            target.canvas.yview_scroll(delta * 3, "units")
            return "break"
        target = target.master


def textbox(parent, height=12):
    text = paint(
        tk.Text(
            parent,
            width=1,
            height=height,
            font=font(14, mono=True),
            wrap="word",
            relief="flat",
            bd=0,
            padx=16,
            pady=14,
            spacing1=2,
            state="disabled",
        ),
        bg="well",
        fg="ink",
        selectbackground="accent",
        selectforeground="onAccent",
    )
    text.bind("<Control-a>", lambda _: (text.tag_add("sel", "1.0", "end-1c"), "break")[-1])
    return text


def put(textbox, content):
    textbox.configure(state="normal")
    textbox.delete("1.0", "end")
    textbox.insert("1.0", content)
    textbox.configure(state="disabled")
