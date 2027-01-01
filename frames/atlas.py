"""Local interactive atlas and optional visible-only tile rendering."""

import tkinter as tk
from collections import OrderedDict
from itertools import pairwise
from math import floor

from core.api_client import coordinates
from core.atlas import countries
from core.reports import arc_points
from core.tiles import project, unproject

from . import ui


class Atlas(tk.Canvas):
    def __init__(self, parent, *, height=200, interactive=False, open_map=None):
        super().__init__(parent, bd=0, highlightthickness=0, width=1, height=height, takefocus=interactive)
        ui.paint(self, bg="ocean")
        self.owns_wheel = interactive
        self.data = {}
        self.other = {}
        self.lat, self.lon, self.zoom = 12.0, 0.0, 1.0
        self.drag_start = None
        self.bind("<Configure>", self.redraw)
        if interactive:
            self.configure(cursor="fleur")
            self.bind("<ButtonPress-1>", self.begin_drag)
            self.bind("<B1-Motion>", self.drag)
            self.bind("<ButtonRelease-1>", self.finish_drag)
            self.bind("<MouseWheel>", lambda event: self.scale_view(1 if event.delta > 0 else -1, event))
            for key in ("<Button-4>", "<plus>", "<equal>"):
                self.bind(key, lambda event: self.scale_view(1))
            for key in ("<Button-5>", "<minus>"):
                self.bind(key, lambda event: self.scale_view(-1))
            self.bind("<Home>", lambda _: self.reset())
            for key, dx, dy in (("Left", 60, 0), ("Right", -60, 0), ("Up", 0, 60), ("Down", 0, -60)):
                self.bind(f"<{key}>", lambda _, x=dx, y=dy: self.pan(x, y))
        elif open_map:
            self.configure(cursor="hand2")
            self.bind("<Button-1>", lambda _: open_map())

    def set_data(self, data):
        self.data = data or {}
        self.other = {}
        self.reset()

    def set_pair(self, before, after):
        self.data, self.other = before, after
        self.reset()

    def reset(self):
        self.lat, self.lon, self.zoom = 12.0, 0.0, 1.0
        point = coordinates(self.data)
        if self.other or (point and point[0] < -59):
            self.lat = 0
        self.redraw()

    def center(self):
        point = coordinates(self.data)
        if point:
            self.lat, self.lon = point
            self.zoom = 4
            self.redraw()

    def begin_drag(self, event):
        self.focus_set()
        self.drag_start = (event.x, event.y)

    def drag(self, event):
        if self.drag_start:
            x, y = self.drag_start
            self.drag_start = (event.x, event.y)
            self.pan(event.x - x, event.y - y)

    def finish_drag(self, event):
        self.drag_start = None
        self.redraw()

    def unit(self):
        latitude_span = 214 if self.other else (190 if self.lat == 0 else 161)
        return max(0.01, min(self.winfo_width() / 374, self.winfo_height() / latitude_span) * self.zoom)

    def pan(self, dx, dy):
        self.lon = (self.lon - dx / self.unit() + 180) % 360 - 180
        self.lat = max(-90, min(90, self.lat + dy / self.unit()))
        self.redraw()

    def scale_view(self, steps, event=None):
        old_zoom = self.zoom
        self.zoom = max(1, min(14, self.zoom * 1.5**steps))
        if self.zoom == 1:
            self.reset()
        elif event:
            factor = 1 - self.zoom / old_zoom
            self.pan(
                factor * (event.x - self.winfo_width() / 2), factor * (event.y - self.winfo_height() / 2)
            )
        else:
            self.redraw()
        return "break"

    def redraw(self, event=None):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if min(w, h) < 8:
            return
        s = self.unit()
        cx, cy = w / 2 - self.lon * s, h / 2 + self.lat * s
        colors = ui.C
        step = 30 if self.zoom < 3 else 10
        for i in range(-540, 541, step):
            x = cx + i * s
            if 0 <= x <= w:
                self.create_line(x, 0, x, h, fill=colors["grid"])
        for i in range(-90, 91, step):
            y = cy - i * s
            self.create_line(0, y, w, y, fill=colors["grid"])
        point = coordinates(self.data)
        copies = (0,) if self.zoom == 1 and self.lon == 0 else (-360, 0, 360)
        names = []
        for shift in copies:
            origin = cx + shift * s
            if origin + 180 * s < 0 or origin - 180 * s > w:
                continue
            for code, name, x, y, rank, rings in countries():
                chosen = code == self.data.get("countryCode") and point
                color = colors["selected" if chosen else "land"]
                for ring in rings:
                    points = [(origin + a * s, cy - b * s) for a, b in ring]
                    self.create_polygon(points, fill=color, outline=colors["border"], width=0.7)
                if self.owns_wheel and self.zoom >= 1.4 and rank <= min(6, self.zoom + 0.5):
                    names.append((origin + x * s, cy - y * s, name))
        for x, y, name in names:
            self.create_text(x, y, text=name, fill=colors["ink"], font=ui.font(12))
        if point and coordinates(self.other):
            self.draw_pair(cx, cy, s)
        elif point:
            lat, lon = point
            for shift in copies:
                self.marker(cx + (lon + shift) * s, cy - lat * s)
        if self.owns_wheel:
            self.create_text(
                13,
                h - 10,
                text="Natural Earth   /   Offline atlas",
                anchor="sw",
                font=ui.font(12),
                fill=colors["muted"],
            )

    def draw_pair(self, cx, cy, scale):
        points = arc_points(self.data, self.other)
        for (lat1, lon1), (lat2, lon2) in pairwise(points):
            # Split at the date line instead of drawing across the whole map.
            if abs(lon1 - lon2) < 180:
                self.create_line(
                    cx + lon1 * scale,
                    cy - lat1 * scale,
                    cx + lon2 * scale,
                    cy - lat2 * scale,
                    fill=ui.C["accent"],
                    width=2,
                )
        for index, data in enumerate((self.data, self.other)):
            lat, lon = coordinates(data)
            x, y = cx + lon * scale, cy - lat * scale
            tone = ui.C["blue" if index == 0 else "accent"]
            # Offset the labels even when the reported locations coincide.
            dx = -17 if index == 0 else 17
            self.create_line(x, y, x + dx, y, width=2, fill=tone)
            self.create_oval(x - 4, y - 4, x + 4, y + 4, fill=tone, outline=ui.C["ocean"])
            self.create_oval(x + dx - 10, y - 10, x + dx + 10, y + 10, fill=tone, outline=ui.C["ocean"])
            self.create_text(x + dx, y, text="AB"[index], fill=ui.C["onAccent"], font=ui.font(12, True))

    def marker(self, x, y):
        colors = ui.C
        if not (-12 < x < self.winfo_width() + 12 and -12 < y < self.winfo_height() + 12):
            return
        if self.owns_wheel and self.data.get("city"):
            city = ui.shorten(self.data["city"], 26)
            half = ui.measure(city, 13, True) / 2 + 10
            label_x = min(self.winfo_width() - half - 5, max(half + 5, x))
            label_y = y - 32 if y > 55 else y + 32
            ui.rounded(
                self,
                label_x - half,
                label_y - 14,
                label_x + half,
                label_y + 14,
                6,
                colors["panel"],
                colors["accent"],
            )
            self.create_text(label_x, label_y, text=city, fill=colors["ink"], font=ui.font(13, True))
        for radius, fill, outline in [(14, "", "accent"), (9, "onAccent", "accent"), (5, "accent", "accent")]:
            self.create_oval(
                x - radius,
                y - radius,
                x + radius,
                y + radius,
                outline=colors[outline],
                fill=colors.get(fill, ""),
                width=1.5,
            )


class StreetMap(Atlas):
    """Load visible tiles sequentially after the view settles. Never prefetch."""

    def __init__(self, parent, controller, store, status):
        self.controller, self.store, self.status = controller, store, status
        self.running = False
        self.images = OrderedDict()
        self.visible = {}
        self.scheduled = None
        self.failed = False
        super().__init__(parent, interactive=True)
        self.zoom = 10

    def start(self, data):
        self.data = data
        self.running = True
        self.failed = False
        self.reset()

    def stop(self):
        self.running = False
        self.controller.jobs.cancel("tile")
        if self.scheduled is not None:
            self.after_cancel(self.scheduled)
            self.scheduled = None

    def reset(self):
        self.lat, self.lon = coordinates(self.data) or (12, 0)
        self.zoom = 10
        self.redraw()

    center = reset

    def pan(self, dx, dy):
        x, y = project(self.lat, self.lon, self.zoom)
        self.lat, self.lon = unproject(x - dx, y - dy, self.zoom)
        self.redraw()

    def scale_view(self, steps, event=None):
        self.zoom = min(17, max(2, self.zoom + steps))
        self.redraw()
        return "break"

    def redraw(self, event=None):
        if not self.running:
            return
        self.delete("all")
        w, h, z = self.winfo_width(), self.winfo_height(), self.zoom
        if min(w, h) < 8:
            return
        x, y = project(self.lat, self.lon, z)
        left, top = round(x - w / 2), round(y - h / 2)
        self.visible.clear()
        for tx in range(floor(left / 256), floor((left + w - 1) / 256) + 1):
            for ty in range(max(0, floor(top / 256)), min(2**z, floor((top + h - 1) / 256) + 1)):
                key = z, tx % (2**z), ty
                a, b = tx * 256 - left, ty * 256 - top
                self.visible[key] = (a, b)
                if key in self.images:
                    self.create_image(a, b, anchor="nw", image=self.images[key])
                    self.images.move_to_end(key)
                else:
                    self.create_rectangle(a, b, a + 256, b + 256, outline=ui.C["grid"])
        px, py = project(*coordinates(self.data), z)
        for offset in (-1, 0, 1):
            self.marker(px - left + offset * 256 * 2**z, py - top)
        if self.scheduled is not None:
            self.after_cancel(self.scheduled)
        self.scheduled = self.after(220, self.request_next)

    def request_next(self):
        self.scheduled = None
        if (
            not self.running
            or self.failed
            or self.drag_start
            or not self.winfo_ismapped()
            or self.controller.prefs["offline"]
            or "tile" in self.controller.jobs.active
        ):
            return
        missing = [key for key in self.visible if key not in self.images]
        if not missing:
            self.status("Street map")
            return
        mid_x, mid_y = self.winfo_width() / 2, self.winfo_height() / 2
        key = min(
            missing,
            key=lambda k: (self.visible[k][0] + 128 - mid_x) ** 2 + (self.visible[k][1] + 128 - mid_y) ** 2,
        )
        self.status("Loading map…")
        store = self.store
        self.controller.jobs.submit(
            "tile",
            lambda stop: None if stop.is_set() else store.get(key),
            lambda data: self.received(key, data),
            self.unavailable,
        )

    def received(self, key, data):
        try:
            self.images[key] = tk.PhotoImage(master=self, data=data)
        except tk.TclError:
            self.unavailable()
            return
        while len(self.images) > max(64, len(self.visible)):
            self.images.popitem(last=False)
        self.redraw()
        if all(tile in self.images for tile in self.visible):
            self.status("Street map")

    def unavailable(self, error=None):
        self.failed = True
        self.status("Tiles unavailable. Switch to the offline atlas.")
