"""Main window, lookup lifecycle and shared actions."""

import sqlite3
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from core import VERSION
from core.address import MY_IP, normalize_target
from core.api_client import IPAPIClient, sample_data
from core.data_manager import DataManager
from core.jobs import Jobs
from core.reports import comparison, report, save_text

from . import ui
from .compare_frame import CompareFrame
from .dashboard_frame import DashboardFrame
from .map_frame import MapFrame
from .settings_frame import SettingsFrame
from .tools_frame import ToolsFrame

VIEWS = {
    "Dashboard": "dashboard",
    "Map": "map",
    "Compare": "compare",
    "Tools": "tools",
    "Settings": "settings",
}


class Brand(tk.Canvas):
    def __init__(self, parent):
        super().__init__(parent, width=166, height=42, highlightthickness=0, bd=0)
        ui.paint(self, bg="sidebar")
        self.redraw()

    def redraw(self):
        self.delete("all")
        ui.rounded(self, 1, 3, 37, 39, 11, ui.C["accent"])
        ui.draw_icon(self, "globe", 6, 8, 26, ui.C["onAccent"])
        self.create_text(49, 20, text="IP Details", anchor="w", fill=ui.C["ink"], font=ui.font(22, True))


class App(tk.Tk):
    def __init__(self, *, data_dir=None, api_client=None):
        super().__init__()
        self.withdraw()
        self.title("IP Details  ·  IP Intelligence Suite")
        self.app_icon = tk.PhotoImage(
            master=self, file=str(Path(__file__).resolve().parents[1] / "assets" / "app.png")
        )
        self.iconphoto(True, self.app_icon)
        self.minsize(900, 600)
        w, h = (
            min(1180, max(900, self.winfo_screenwidth() - 96)),
            min(800, max(600, self.winfo_screenheight() - 104)),
        )
        self.geometry(f"{w}x{h}")
        self.data_manager = DataManager(data_dir)
        self.prefs = self.data_manager.preferences()
        self.api_client = api_client or IPAPIClient()
        self.current_data = None
        self.previous_data = None
        self.active_frame = None
        self.jobs = Jobs()
        self.closed = False
        self.timer = None
        self.poll_id = None
        self.refresh_seconds = 0
        self.attributes("-topmost", self.prefs["topmost"])
        ui.set_theme(self, self.prefs["theme"])
        ui.paint(self, bg="bg")
        self.rowconfigure(1, weight=1)
        self.columnconfigure(1, weight=1)
        self.create_sidebar()
        self.create_header()
        self.create_status()
        self.frames = {
            "Dashboard": DashboardFrame(self, self.api_client, self.data_manager),
            "Map": MapFrame(self),
            "Compare": CompareFrame(self),
            "Tools": ToolsFrame(self),
            "Settings": SettingsFrame(self, self.data_manager),
        }
        self.refresh_lists()
        self.select_frame("Dashboard")
        self.sync_mode()
        self.bind_keys()
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.status(self.data_manager.warning or "Ready", "warning" if self.data_manager.warning else "muted")
        self.poll_id = self.after(45, self._poll)
        self.deiconify()

    def create_sidebar(self):
        side = self.sidebar_frame = ui.box(self, "sidebar", width=200)
        side.grid(row=0, column=0, rowspan=3, sticky="nsew")
        side.grid_propagate(False)
        side.columnconfigure(0, weight=1)
        side.rowconfigure(9, weight=1)
        Brand(side).grid(row=0, column=0, padx=19, pady=(23, 30), sticky="w")
        ui.label(side, "WORKSPACE", size=11, color="subtle", bold=True).grid(
            row=1, column=0, sticky="w", padx=26, pady=(0, 9)
        )
        self.sidebar_buttons = {}
        for i, (name, icon) in enumerate(VIEWS.items(), start=2):
            button = ui.Button(
                side,
                name,
                lambda n=name: self.select_frame(n),
                icon=icon,
                align="left",
                width=168,
                height=42,
                size=15,
                kind="plain",
            )
            button.grid(row=i, column=0, sticky="ew", padx=13, pady=2)
            self.sidebar_buttons[name] = button
        ui.line(side).grid(row=7, column=0, sticky="ew", padx=22, pady=20)
        ui.label(side, "FAVORITES", size=11, color="subtle", bold=True).grid(
            row=8, column=0, sticky="w", padx=26
        )
        self.quick_favorites = ui.box(side)
        self.quick_favorites.grid(row=9, column=0, sticky="new", padx=13, pady=8)
        ui.label(side, "Appearance", color="muted", size=13).grid(row=10, column=0, sticky="w", padx=21)
        theme = self.appearance_mode_optionemenu = ui.Choice(
            side,
            ["Dark", "Light", "System"],
            self.prefs["theme"],
            self.change_appearance_mode_event,
            height=37,
            width=158,
        )
        theme.grid(row=11, column=0, padx=19, pady=(7, 18), sticky="ew")

    def create_header(self):
        row = ui.box(self)
        row.grid(row=0, column=1, padx=28, pady=(21, 17), sticky="ew")
        self.page_title = ui.label(row, size=27, bold=True)
        self.page_title.pack(side="left")
        self.mode = ui.Choice(
            row,
            ["Online", "Offline"],
            "Online",
            lambda value: self.set_preference("offline", value == "Offline"),
            width=112,
            height=35,
            icon="globe",
            size=13,
        )
        self.mode.pack(side="right")
        self.provider_label = ui.label(row, color="muted", size=13)
        self.provider_label.pack(side="right", padx=14)
        self.stop_auto = ui.Button(
            row,
            "Stop refresh",
            lambda: self.set_auto_refresh(0),
            icon="close",
            kind="active",
            size=13,
            width=159,
            height=35,
        )

    def create_status(self):
        row = ui.box(self)
        row.grid(row=2, column=1, sticky="ew", padx=28, pady=(8, 9))
        row.columnconfigure(0, weight=1)
        self.status_label = ui.label(row, size=13, color="muted", width=1)
        self.status_label.grid(row=0, column=0, sticky="ew")
        self.progress = ttk.Progressbar(row, length=92, mode="indeterminate")
        self.cancel_button = ui.Button(row, "Cancel", self.cancel_search, kind="plain", height=28, size=13)
        ui.Button(row, "Shortcuts", self.about, size=12, kind="plain", height=28).grid(row=0, column=3)

    def bind_keys(self):
        self.bind("<Control-l>", lambda _: self.focus_search())
        self.bind("<Control-d>", lambda _: self.frames["Dashboard"].favorite_input())
        self.bind("<Control-s>", lambda _: self.frames["Dashboard"].export_file())
        self.bind("<Escape>", lambda _: self.cancel_search())
        self.bind("<F5>", lambda _: self.refresh())
        self.bind("<F1>", lambda _: self.about())
        for i, view in enumerate(VIEWS, start=1):
            self.bind(f"<Control-Key-{i}>", lambda _, n=view: self.select_frame(n))
        for key in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(key, ui.wheel, add="+")

    def about(self):
        messagebox.showinfo(
            "About IP Details",
            f"IP Intelligence Suite  ·  {VERSION}\n"
            "Kai Piper  ·  GPL-3.0\n\n"
            "Ctrl+L     Focus lookup\nCtrl+1–5  Switch view\n"
            "Ctrl+D     Toggle favorite\nCtrl+S     Export result\n"
            "F5            Refresh result\nEsc          Cancel lookup\n"
            "F1            Show shortcuts\n\n"
            "Map    Drag, use arrow keys, + / − or Home\n\n"
            "github.com/kai9987kai/IP-details",
            parent=self,
        )

    def select_frame(self, name):
        for key, button in self.sidebar_buttons.items():
            button.set(kind="active" if key == name else "plain")
        if self.active_frame is not None:
            if self.active_frame == self.frames["Map"] and name != "Map":
                self.active_frame.show_atlas()
            self.active_frame.grid_remove()
        self.page_title.configure(text=name)
        self.active_frame = self.frames[name]
        self.active_frame.grid(row=1, column=1, sticky="nsew", padx=28)
        self.active_frame.on_show()

    def change_appearance_mode_event(self, theme):
        self.set_preference("theme", theme)

    def set_preference(self, name, value):
        saved = True
        try:
            self.data_manager.set_preference(name, value)
        except sqlite3.Error:
            # Privacy choices must take effect even on a read-only volume.
            saved = False
        self.prefs[name] = value
        if name == "theme":
            ui.set_theme(self, value)
        if name == "topmost":
            self.attributes("-topmost", value)
        if name in ("offline", "provider"):
            self.cancel_search()
            self.api_client.clear_cache()
            self.frames["Map"].show_atlas()
            if self.prefs["offline"]:
                self.frames["Tools"].cancel()
                self.status("Offline mode blocks new network requests. Requests already sent may finish.")
            else:
                self.status(f"Online lookups use {self.prefs['provider']}.")
        self.sync_mode()
        self.frames["Settings"].sync_preferences()
        self.frames["Dashboard"].refresh_recent()
        if not saved:
            self.status(
                "Setting applied for this session only. Could not write local preferences.", "warning"
            )

    def sync_mode(self):
        offline = self.prefs["offline"]
        mode = "Offline" if offline else "Online"
        self.mode.set(text=mode, value=mode, kind="active" if offline else "normal")
        self.provider_label.configure(
            text="Local only" if offline else f"Provider   {self.prefs['provider']}"
        )
        self.appearance_mode_optionemenu.set(text=self.prefs["theme"], value=self.prefs["theme"])
        for name in ("Dashboard", "Map", "Tools"):
            self.frames[name].sync_mode()

    def refresh_lists(self):
        ui.clear(self.quick_favorites)
        favorites = self.data_manager.get_favorites()
        for target in favorites[:3]:
            ui.Button(
                self.quick_favorites,
                ui.shorten(target, 16),
                lambda t=target: self.open_target(t),
                icon="star",
                width=168,
                height=31,
                align="left",
                size=13,
                kind="plain",
            ).pack(fill="x")
        if not favorites:
            ui.label(
                self.quick_favorites, "Star a lookup to keep\nit close at hand.", color="subtle", size=13
            ).pack(anchor="w", padx=13, pady=(3, 0))
        self.frames["Dashboard"].refresh_recent()
        if self.active_frame == self.frames["Settings"]:
            self.active_frame.refresh_lists()

    def status(self, text, tone="muted"):
        self.status_label.configure(text=ui.shorten(text, 102))
        ui.paint(self.status_label, fg=tone)

    def focus_search(self):
        self.select_frame("Dashboard")
        self.frames["Dashboard"].search.select_all()
        return "break"

    def open_target(self, target):
        self.select_frame("Dashboard")
        self.frames["Dashboard"].search.set("" if target == MY_IP else target)
        self.perform_search(target)

    def show_sample(self):
        self.cancel_search()
        self.frames["Dashboard"].search.set("")
        self.display_result(sample_data())
        self.frames["Dashboard"].refresh_recent()
        self.status("Fictional sample. No network request was made.")

    def perform_search(self, query, *, refresh=False, automatic=False):
        self.jobs.cancel("lookup")
        if not automatic:
            self.set_auto_refresh(0)
        if query != MY_IP:
            try:
                query = normalize_target(query)
            except ValueError as error:
                self.search_error(str(error))
                return
            if not automatic:
                self.frames["Dashboard"].search.set(query)
        self.busy(True)
        self.status(f"Looking up {ui.shorten(query, 48)}…")
        options = {"provider": self.prefs["provider"], "offline": self.prefs["offline"], "refresh": refresh}
        client = self.api_client
        self.jobs.submit(
            "lookup",
            lambda stop: client.fetch_data(query, cancel=stop, **options),
            lambda data: self.handle_search_result(query, data),
            self.search_error,
        )

    def busy(self, active):
        if active:
            self.progress.grid(row=0, column=1, padx=6)
            self.progress.start(12)
            self.cancel_button.grid(row=0, column=2)
        else:
            self.progress.stop()
            self.progress.grid_remove()
            self.cancel_button.grid_remove()

    def cancel_search(self):
        if "lookup" in self.jobs.active:
            self.jobs.cancel("lookup")
            self.busy(False)
            self.status("Lookup cancelled.")
        self.set_auto_refresh(0)

    def clear_result(self, message=""):
        self.cancel_search()
        self.busy(False)
        self.current_data = None
        self.previous_data = None
        dashboard = self.frames["Dashboard"]
        if not message:
            dashboard.clear_input()
        dashboard.show_error(message)
        self.frames["Map"].update_map({})
        self.frames["Tools"].set_target("")
        if self.active_frame == self.frames["Compare"]:
            self.active_frame.on_show()
        self.status(message or "Result cleared.", "danger" if message else "muted")

    def search_error(self, message):
        self.clear_result(message)

    def handle_search_result(self, query, data):
        if data.get("status") != "success":
            self.search_error(data.get("message", "Lookup failed."))
            return
        self.busy(False)
        self.display_result(data, track_changes=True)
        source = "Local analysis" if data["source"] == "Local" else data["source"]
        suffix = "  ·  Cached for up to 5 minutes" if data.get("cached") else ""
        self.status(f"{source}  ·  {data['fetchedAt'].replace('T', ' ').replace('Z', ' UTC')}{suffix}")
        try:
            if self.prefs["history"]:
                self.data_manager.add_to_history(query)
            self.refresh_lists()
        except sqlite3.Error:
            self.status("Lookup succeeded, but history could not be saved.", "warning")
        if self.refresh_seconds:
            self.set_auto_refresh(0 if data["source"] == "Local" else self.refresh_seconds)

    def display_result(self, data, *, track_changes=False):
        previous = self.current_data
        self.current_data = data
        same = previous and previous["target"] == data["target"] and previous["source"] == data["source"]
        # Keep one in-memory baseline across identical refreshes. Raw payloads
        # and new timestamps alone do not constitute a network change.
        if not same or not track_changes:
            self.previous_data = None
        elif any(row["changed"] for row in comparison(previous, data)):
            self.previous_data = report(previous)
        if not same:
            self.frames["Dashboard"].active_tab = "Overview"
        self.frames["Dashboard"].update_display(data)
        if not same or any(
            data.get(key) != previous.get(key) for key in ("lat", "lon", "city", "query", "countryCode")
        ):
            self.frames["Map"].update_map(data)
        target = data["target"] if data["target"] != MY_IP else data["query"]
        if not same or previous["query"] != data["query"]:
            self.frames["Tools"].set_target(target if data["source"] != "Sample" else "")
        if self.active_frame == self.frames["Compare"]:
            self.active_frame.on_show()

    def refresh(self, automatic=False):
        if self.current_data and self.current_data["source"] != "Sample" and "lookup" not in self.jobs.active:
            self.perform_search(self.current_data["target"], refresh=True, automatic=automatic)

    def set_auto_refresh(self, seconds):
        if (
            self.prefs["offline"]
            or not self.current_data
            or self.current_data.get("source") in ("Sample", "Local")
        ):
            seconds = 0
        changed = seconds != self.refresh_seconds
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        self.refresh_seconds = seconds
        if seconds:
            self.stop_auto.set(text=f"Stop refresh · {seconds}s")
            self.stop_auto.pack(side="right")
            if changed:
                self.status(f"Auto-refresh uses one provider request every {seconds} seconds.", "warning")
            self.timer = self.after(seconds * 1000, lambda: self.refresh(automatic=True))
        else:
            self.stop_auto.pack_forget()
            if changed:
                self.status("Auto-refresh stopped.")
        self.frames["Dashboard"].sync_refresh()

    def copy(self, text, what="Result"):
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.status(f"{what} copied.", "accent")
        except tk.TclError:
            self.status("Clipboard unavailable. Try exporting instead.", "danger")

    def export(self, content, extension="json", filename="ip-details"):
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export report",
            initialfile=f"{filename}.{extension}",
            defaultextension=f".{extension}",
            filetypes=[(extension.upper(), f"*.{extension}"), ("All files", "*.*")],
        )
        if path:
            try:
                save_text(path, content)
                self.status(f"Saved {path}", "accent")
            except (OSError, UnicodeError):
                self.status("Could not write the file. Check the folder and free space.", "danger")

    def _poll(self):
        try:
            self.jobs.poll()
        finally:
            if not self.closed:
                self.poll_id = self.after(45, self._poll)

    def destroy(self):
        if self.closed:
            return
        self.closed = True
        self.jobs.cancel_all()
        for job in (self.timer, self.poll_id):
            if job is not None:
                self.after_cancel(job)
        self.frames["Map"].street.stop()
        self.data_manager.close()
        super().destroy()
