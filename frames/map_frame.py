"""Offline atlas, optional detailed tiles and external map link."""

import tkinter as tk
import webbrowser

from core.api_client import coordinates
from core.tiles import MAX_LATITUDE, TileStore

from . import ui
from .atlas import Atlas, StreetMap


class MapFrame(tk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.controller = master
        ui.paint(self, bg="bg")
        self.data = {}
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        bar = ui.box(self)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        self.atlas_btn = ui.Button(bar, "Offline atlas", self.show_atlas, kind="active", icon="map")
        self.atlas_btn.pack(side="left")
        self.street_btn = ui.Button(bar, "Load street map", self.show_street, kind="plain")
        self.street_btn.pack(side="left", padx=5)
        self.open_btn = ui.Button(bar, "Open in browser", self.open_map, icon="external")
        self.open_btn.pack(side="right")
        panel = ui.card(self, pad=0)
        panel.grid(row=1, column=0, sticky="nsew")
        panel.rowconfigure(0, weight=1)
        panel.columnconfigure(0, weight=1)
        self.map_widget = Atlas(panel, interactive=True)
        self.map_widget.grid(row=0, column=0, sticky="nsew")
        self.store = TileStore(master.data_manager.directory / "tiles")
        self.street = StreetMap(panel, master, self.store, self.tile_status)
        self.view = self.map_widget
        controls = ui.box(panel)
        controls.grid(row=1, column=0, sticky="ew", pady=8, padx=10)
        for icon, step in [("plus", 1), ("minus", -1)]:
            ui.Button(
                controls, "", lambda n=step: self.view.scale_view(n), width=34, height=34, icon=icon
            ).pack(side="left", padx=2)
        ui.Button(controls, "Reset", lambda: self.view.reset(), kind="plain", size=13).pack(
            side="left", padx=3
        )
        self.center_btn = ui.Button(
            controls, "Center", lambda: self.view.center(), icon="pin", kind="plain", size=13
        )
        self.center_btn.pack(side="left")
        self.credit = ui.Button(
            controls, "© OpenStreetMap contributors", self.credit_link, kind="link", size=12
        )
        self.tip = ui.label(controls, size=12, color="muted", anchor="e")
        self.tip.pack(side="right", padx=6)
        self.location = ui.label(self, size=18, bold=True)
        self.location.grid(row=2, column=0, sticky="w", pady=(15, 4))
        self.detail = ui.label(self, color="muted", size=13)
        self.detail.grid(row=3, column=0, sticky="w", pady=(0, 6))
        self.update_map({})

    def on_show(self):
        self.view.redraw()

    def sync_mode(self):
        offline = self.controller.prefs["offline"]
        point = coordinates(self.data)
        self.open_btn.set(disabled=offline or not point)
        self.street_btn.set(disabled=offline or not point or abs(point[0]) > MAX_LATITUDE)
        self.center_btn.set(disabled=not point)

    def update_map(self, data):
        self.data = data
        self.show_atlas()
        self.map_widget.set_data(data)
        point = coordinates(data)
        if point:
            place = ", ".join(filter(None, [data.get("city"), data.get("country")]))
            prefix = "Sample   ·   " if data["source"] == "Sample" else ""
            title = f"{prefix}{data['query']}   ·   {place or 'Approximate location'}"
            detail = f"{point[0]:.4f}, {point[1]:.4f}     •     IP coordinates are approximate. Street tiles use OpenStreetMap."
        else:
            title = "No location for this address" if data else "Explore the world map"
            detail = "A lookup with coordinates places a marker here. Drag to move or use + and − to zoom."
        self.location.configure(text=ui.shorten(title, 72))
        self.detail.configure(text=detail)
        self.sync_mode()

    def show_atlas(self):
        if self.street.running:
            self.controller.status("Street map closed.")
        self.street.stop()
        self.street.grid_remove()
        self.map_widget.grid()
        self.view = self.map_widget
        self.credit.pack_forget()
        self.atlas_btn.set(kind="active")
        self.street_btn.set(kind="plain")
        self.tip.configure(text="Drag to pan   ·   Scroll to zoom")

    def show_street(self):
        if self.street_btn.disabled or self.street.running:
            return
        self.map_widget.grid_remove()
        self.street.grid(row=0, column=0, sticky="nsew")
        self.view = self.street
        self.atlas_btn.set(kind="plain")
        self.street_btn.set(kind="active")
        self.credit.pack(side="right")
        self.tip.configure(text="")
        self.street.start(self.data)

    def tile_status(self, text):
        self.controller.status(text)

    def credit_link(self):
        if not self.controller.prefs["offline"]:
            webbrowser.open("https://www.openstreetmap.org/copyright")

    def open_map(self):
        point = coordinates(self.data)
        if point and not self.controller.prefs["offline"]:
            lat, lon = point
            webbrowser.open(f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=10/{lat}/{lon}")
