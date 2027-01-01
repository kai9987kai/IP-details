"""Provider, privacy, history and favorites management."""

import os
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from core.api_client import PROVIDERS

from . import ui


class SettingsFrame(tk.Frame):
    def __init__(self, master, data_manager):
        super().__init__(master)
        ui.paint(self, bg="bg")
        self.controller, self.data_manager = master, data_manager
        self.page = ui.Scroll(self)
        self.page.pack(fill="both", expand=True)
        page = self.page.content
        prefs = ui.card(page, pad=15)
        prefs.pack(fill="x")
        prefs.columnconfigure(0, weight=1)
        self.controls = {}
        key_status = "Key detected" if os.environ.get("IPSTACK_ACCESS_KEY", "").strip() else "No key detected"
        options = [
            (
                "provider",
                "Location provider",
                f"ipstack needs IPSTACK_ACCESS_KEY and HTTPS access. {key_status}.",
                PROVIDERS,
            ),
            (
                "history",
                "Save search history",
                "Remember up to 100 successful searches on this device.",
                ("On", "Off"),
            ),
            ("topmost", "Always on top", "Keep the window above other applications.", ("On", "Off")),
        ]
        for i, (name, title, hint, choices) in enumerate(options):
            if i:
                ui.line(prefs).grid(row=3 * i - 1, column=0, columnspan=2, sticky="ew", pady=10)
            ui.label(prefs, title, size=15, bold=True).grid(row=3 * i, column=0, sticky="w")
            ui.label(prefs, hint, color="muted", size=13, wraplength=455).grid(
                row=3 * i + 1, column=0, sticky="w", pady=(3, 0)
            )
            control = ui.Choice(
                prefs, choices, choices[0], lambda v, n=name: self.change(n, v), width=127, size=13
            )
            control.grid(row=3 * i, column=1, rowspan=2, sticky="e")
            self.controls[name] = control
        self.sync_preferences()
        title_bar = ui.box(page)
        title_bar.pack(fill="x", pady=(14, 8))
        ui.label(title_bar, "Saved searches", size=17, bold=True).pack(side="left")
        self.refresh_btn = ui.Button(
            title_bar, "Refresh lists", self.refresh_lists, icon="refresh", kind="plain", height=31, size=13
        )
        self.refresh_btn.pack(side="right")
        lists = ui.box(page)
        lists.pack(fill="x")
        for col in (0, 1):
            lists.columnconfigure(col, weight=1, uniform="lists")
        self.history_list = self.build_list(lists, "Search history", 0)
        self.fav_list = self.build_list(lists, "Favorites", 1)
        footer = ui.card(page, pad=14)
        footer.pack(fill="x", pady=(16, 0))
        ui.label(footer, "Local data", size=15, bold=True).pack(anchor="w")
        ui.label(
            footer,
            data_manager.warning or str(data_manager.directory),
            color="muted",
            size=13,
            wraplength=550,
        ).pack(anchor="w", pady=(3, 8))
        ui.label(
            footer,
            "History stores the entered host. Snapshots are separate and can be deleted in Compare. "
            "Offline mode blocks new network requests, including map tiles.",
            color="muted",
            size=13,
            wraplength=572,
        ).pack(anchor="w")
        actions = ui.box(footer)
        actions.pack(fill="x", pady=(7, 0))
        ui.Button(actions, "Clear cache", self.clear_cache, kind="normal", size=13).pack(side="left")
        ui.Button(actions, "About & shortcuts", master.about, kind="plain", size=13).pack(side="right")

    def build_list(self, parent, title, col):
        frame = ui.card(parent, pad=12)
        frame.grid(row=0, column=col, sticky="nsew", padx=(6, 0) if col else (0, 6))
        frame.columnconfigure(0, weight=1)
        top = ui.box(frame)
        top.grid(row=0, column=0, columnspan=2, sticky="ew")
        ui.label(top, title, bold=True, size=15).pack(side="left")
        ui.Button(
            top,
            "Clear all",
            self.clear_favorites if col else self.clear_history,
            kind="danger",
            size=12,
            height=28,
        ).pack(side="right")
        items = ui.paint(
            tk.Listbox(
                frame,
                height=6,
                width=10,
                borderwidth=0,
                highlightthickness=1,
                font=ui.font(14),
                activestyle="none",
                exportselection=False,
                selectborderwidth=0,
            ),
            bg="well",
            fg="ink",
            selectbackground="tint",
            selectforeground="accent",
            highlightbackground="line",
            highlightcolor="accent",
        )
        items.grid(row=1, column=0, sticky="nsew", pady=8)
        bar = ttk.Scrollbar(frame, command=items.yview)
        bar.grid(row=1, column=1, sticky="ns", pady=8)
        items.owns_wheel = True
        items.configure(yscrollcommand=bar.set)
        for key in ("<Double-Button-1>", "<Return>"):
            items.bind(key, lambda _: self.open_selected(items))
        actions = ui.box(frame)
        actions.grid(row=2, column=0, columnspan=2, sticky="ew")
        ui.Button(actions, "Look up", lambda: self.open_selected(items), height=30, size=12).pack(side="left")
        if col:
            ui.Button(actions, "Remove", self.remove_selected, height=30, size=12, kind="plain").pack(
                side="left"
            )
        ui.Button(
            actions,
            "Import",
            lambda: self.import_list("favorite" if col else "history"),
            height=30,
            size=12,
            kind="link",
        ).pack(side="right")
        return items

    def on_show(self):
        self.sync_preferences()
        self.refresh_lists()

    def change(self, name, value):
        self.controller.set_preference(name, value if name == "provider" else value == "On")

    def sync_preferences(self):
        for name, button in self.controls.items():
            value = self.controller.prefs[name]
            if name != "provider":
                value = "On" if value else "Off"
            button.set(value=value, text=value)

    def refresh_lists(self):
        for widget, values in (
            (self.history_list, self.data_manager.get_history()),
            (self.fav_list, self.data_manager.get_favorites()),
        ):
            widget.delete(0, "end")
            if values:
                widget.insert("end", *values)

    def open_selected(self, items):
        if items.curselection():
            self.load_item(items.get(items.curselection()[0]))
        else:
            self.controller.status("Select a saved search first.")

    def load_item(self, item):
        self.controller.open_target(item)

    def update_lists(self, action, message):
        try:
            action()
            self.controller.refresh_lists()
            self.controller.status(message)
        except sqlite3.Error:
            self.controller.status("Could not update local storage.", "danger")

    def clear_history(self):
        if messagebox.askyesno("Clear history", "Clear all saved search history?", parent=self):
            self.update_lists(self.data_manager.clear_history, "History cleared.")

    def clear_favorites(self):
        if messagebox.askyesno("Clear favorites", "Remove all favorites?", parent=self):
            self.update_lists(self.data_manager.clear_favorites, "Favorites cleared.")

    def remove_selected(self):
        if self.fav_list.curselection():
            self.remove_fav(self.fav_list.get(self.fav_list.curselection()[0]))
        else:
            self.controller.status("Select a favorite to remove.")

    def remove_fav(self, item):
        self.update_lists(lambda: self.data_manager.remove_favorite(item), "Favorite removed.")

    def import_list(self, kind):
        path = filedialog.askopenfilename(
            parent=self,
            title="Import a list of hosts, one per line",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if path:
            try:
                added, skipped = self.data_manager.import_list(path, kind)
                self.controller.refresh_lists()
                self.controller.status(f"Imported {added} new entries. Skipped {skipped} invalid lines.")
            except (ValueError, OSError, sqlite3.Error):
                self.controller.status("Could not import. Choose a UTF-8 text file up to 256 KB.", "danger")

    def clear_cache(self):
        self.controller.api_client.clear_cache()
        atlas = self.controller.frames["Map"]
        atlas.street.images.clear()
        try:
            atlas.store.clear()
            self.controller.status("Cached lookups and map tiles cleared.")
        except OSError:
            self.controller.status("Some cached map tiles could not be removed.", "warning")
