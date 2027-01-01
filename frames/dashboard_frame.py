"""Search, quick actions and profile cards for the current lookup."""

import sqlite3
import tkinter as tk

from core.address import MY_IP, normalize_target
from core.api_client import coordinates
from core.html_report import render_html
from core.reports import FIELDS, comparison, display, report, to_csv, to_json

from . import ui
from .atlas import Atlas


class DashboardFrame(tk.Frame):
    def __init__(self, master, api_client, data_manager):
        super().__init__(master)
        ui.paint(self, bg="bg")
        self.controller, self.api_client, self.data_manager = master, api_client, data_manager
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        search_row = ui.box(self)
        search_row.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        search_row.columnconfigure(0, weight=1)
        self.search = ui.Input(search_row, "Enter an IP address or domain", icon="search", height=46, size=16)
        self.search.grid(row=0, column=0, sticky="ew")
        self.search_entry = self.search.entry
        self.search_entry.bind("<Return>", self.on_search)
        self.search_entry.bind("<KP_Enter>", self.on_search)
        self.clear_btn = ui.Button(
            self.search, "", self.clear_input, icon="close", kind="plain", width=32, height=30
        )
        self.star_btn = ui.Button(
            self.search, "", self.favorite_input, icon="star", kind="plain", width=32, height=30
        )
        self.search.var.trace_add("write", self._show_clear)
        self.search_btn = ui.Button(
            search_row, "Search", self.on_search, width=106, height=46, kind="primary", size=15
        )
        self.search_btn.grid(row=0, column=1, padx=10)
        self.my_btn = ui.Button(
            search_row, "My public IP", lambda: master.open_target(MY_IP), icon="globe", height=46
        )
        self.my_btn.grid(row=0, column=2)
        self.page = ui.Scroll(self)
        self.page.grid(row=1, column=0, sticky="nsew")
        self.results = ui.box(self.page.content)
        self.results.pack(fill="x")
        self.recent = ui.box(self.page.content)
        self.recent.pack(fill="x", pady=(18, 0))
        self.fav_btn = self.auto = self.refresh_btn = None
        self.active_tab = "Overview"
        self.welcome()

    def _show_clear(self, *_):
        if self.search.get():
            self.clear_btn.pack(side="right", before=self.search.entry, padx=(0, 7))
            self.star_btn.pack(side="right", before=self.search.entry)
            self.sync_input_favorite()
        else:
            self.clear_btn.pack_forget()
            self.star_btn.pack_forget()
        data = self.controller.current_data
        if self.controller.refresh_seconds and data and self.search.get() != data["target"]:
            self.controller.set_auto_refresh(0)

    def clear_input(self):
        self.search.set("")
        self.search_entry.focus_set()

    def on_show(self):
        self.refresh_recent()

    def on_search(self, event=None):
        self.controller.perform_search(self.search.get())
        return "break"

    def sync_mode(self):
        offline = self.controller.prefs["offline"]
        self.my_btn.set(disabled=offline)
        self.search.placeholder.configure(
            text="Enter an IP address or localhost" if offline else "Enter an IP address or domain"
        )
        self.sync_refresh()

    def sync_refresh(self):
        if self.auto is not None:
            seconds = self.controller.refresh_seconds
            active = {0: "Off", 10: "10 sec", 60: "1 min", 300: "5 min"}[seconds]
            local = self.controller.current_data is None or self.controller.current_data["source"] in (
                "Local",
                "Sample",
            )
            self.auto.set(value=active, text=active, disabled=local or self.controller.prefs["offline"])
            self.refresh_btn.set(
                disabled=self.controller.current_data is None
                or self.controller.current_data["source"] == "Sample"
            )

    def reset_panel(self):
        self.fav_btn = self.auto = self.refresh_btn = None
        ui.clear(self.results)
        self.page.top()

    def welcome(self, error=""):
        self.reset_panel()
        if error:
            alert = ui.card(self.results, pad=14)
            alert.pack(fill="x", pady=(0, 14))
            ui.label(alert, error, color="danger", bold=True, wraplength=595).pack(side="left")
            ui.Button(alert, "", self.welcome, icon="close", width=32, height=28, kind="plain").pack(
                side="right"
            )
        hero = ui.card(self.results, bg="ocean", pad=0)
        hero.pack(fill="x")
        hero.columnconfigure(0, weight=4, uniform="hero")
        hero.columnconfigure(1, weight=5, uniform="hero")
        left = ui.box(hero)
        left.grid(row=0, column=0, sticky="ew", padx=(25, 0), pady=30)
        ui.label(left, "IP INTELLIGENCE", color="accent", bold=True, size=12).pack(anchor="w")
        ui.label(left, "Explore an address", size=25, bold=True).pack(anchor="w", pady=(7, 8))
        ui.label(
            left,
            "Find the network and approximate location of a public IP. Private IPs are analyzed locally.",
            color="muted",
            wraplength=252,
            size=15,
        ).pack(anchor="w")
        buttons = ui.box(left)
        buttons.pack(anchor="w", pady=(22, 0))
        ui.Button(buttons, "View sample", self.controller.show_sample, size=13, kind="active").pack(
            side="left"
        )
        ui.Button(
            buttons, "Try localhost", lambda: self.controller.open_target("localhost"), kind="plain", size=13
        ).pack(side="left", padx=(5, 0))
        Atlas(hero, height=244, open_map=lambda: self.controller.select_frame("Map")).grid(
            row=0, column=1, sticky="nsew", padx=(0, 14), pady=8
        )
        ui.label(self.results, "Quick tools", size=17, bold=True).pack(anchor="w", pady=(22, 12))
        actions = ui.box(self.results)
        actions.pack(fill="x")
        for i, (icon, title, caption, tab) in enumerate(
            [
                ("network", "Subnet calculator", "IPv4 and IPv6 ranges", "Subnet"),
                ("globe", "DNS lookup", "Host and address records", "DNS Lookup"),
                ("tools", "Ping check", "Measure a single reply", "Ping Check"),
            ]
        ):
            actions.columnconfigure(i, weight=1, uniform="cards")
            panel = ui.card(actions, pad=14)
            panel.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0 if i == 2 else 6))
            panel.columnconfigure(1, weight=1)
            ui.Icon(panel, icon, size=21).grid(
                row=0, column=0, padx=(0, 10), rowspan=2, sticky="nw", pady=(2, 0)
            )
            ui.label(panel, title, bold=True, size=15).grid(row=0, column=1, sticky="w")
            ui.label(panel, caption, color="muted", size=13).grid(row=1, column=1, sticky="w", pady=(4, 0))
            panel.configure(takefocus=True, cursor="hand2")
            for item in (panel, *panel.winfo_children()):
                item.bind("<Button-1>", lambda _, t=tab: self.open_tool(t))
            panel.bind("<Return>", lambda _, t=tab: self.open_tool(t))
            panel.bind("<space>", lambda _, t=tab: self.open_tool(t))
            panel.bind("<Enter>", lambda _, p=panel: ui.paint(p, highlightbackground="accent"))
            panel.bind("<Leave>", lambda _, p=panel: ui.paint(p, highlightbackground="line"))
            ui.paint(panel, highlightcolor="accent")

    def open_tool(self, tab):
        self.controller.select_frame("Tools")
        self.controller.frames["Tools"].select_tab(tab)

    def show_error(self, message):
        self.welcome(message)
        self.refresh_recent()

    def update_display(self, data):
        self.reset_panel()
        title = ui.box(self.results)
        title.pack(fill="x", pady=(0, 10))
        self.fav_btn = ui.Button(title, "Favorite", self.add_fav, icon="star", width=112, size=13)
        self.fav_btn.pack(side="right")
        ui.Button(title, "Save snapshot", self.save_snapshot, kind="normal", icon="save", size=13).pack(
            side="right", padx=6
        )
        address = ui.label(
            title,
            data["query"],
            size=25 if len(data["query"]) <= 24 else 18,
            mono=True,
            bold=True,
            cursor="hand2",
            wraplength=305,
        )
        address.pack(side="left")
        address.bind("<Button-1>", lambda _: self.controller.copy(data["query"], "IP address"))
        ui.Button(
            title,
            "",
            lambda: self.controller.copy(data["query"], "IP address"),
            icon="copy",
            kind="plain",
            width=33,
            height=32,
        ).pack(side="left", padx=5)
        self.sync_favorite()
        sub = ui.box(self.results)
        sub.pack(fill="x", pady=(0, 15))
        ui.label(sub, f"  {data['type']}  ", color="accent", bg="tint", size=13, bold=True, pady=3).pack(
            side="left"
        )
        source = data["source"]
        note = f"{data['scope']}   /   {source}"
        if source == "Sample":
            note = "Fictional sample   /   No live lookup"
        elif data["target"] != data["query"]:
            note += f"   /   {ui.shorten(data['target'], 32)}"
        if data.get("imported"):
            note = f"Imported   /   {note}"
        self.refresh_btn = ui.Button(
            sub, "Refresh", self.controller.refresh, icon="refresh", kind="plain", height=30, size=13
        )
        self.refresh_btn.pack(side="right")
        if source not in ("Local", "Sample"):
            choices = {"Off": 0, "10 sec": 10, "1 min": 60, "5 min": 300}
            self.auto = ui.Choice(
                sub,
                list(choices),
                "Off",
                lambda item: self.controller.set_auto_refresh(choices[item]),
                width=89,
                size=13,
                height=30,
            )
            self.auto.pack(side="right", padx=3)
            self.auto_label = ui.label(sub, "Auto", color="muted", size=13)
            self.auto_label.pack(side="right", padx=3)
        else:
            self.refresh_btn.set(disabled=source == "Sample")
        # Reserve room for refresh controls before laying out long domain names.
        self.source_note = ui.label(
            sub,
            note,
            color="warning" if source == "Sample" or data.get("imported") else "muted",
            size=13,
            wraplength=295,
        )
        self.source_note.pack(side="left", padx=10, fill="x", expand=True)
        self.source_note.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(120, e.width)))
        self.sync_refresh()
        if self.controller.previous_data:
            self.change_notice(self.controller.previous_data, data)
        self.tab = ui.box(self.results)
        self.tab.pack(fill="x")
        self.tab_buttons = {}
        for key in ("Overview", "Fields", "JSON"):
            btn = ui.Button(self.tab, key, lambda k=key: self.show_tab(k), kind="plain", size=13, height=34)
            btn.pack(side="left", padx=(0, 4))
            self.tab_buttons[key] = btn
        self.export_btn = ui.Button(
            self.tab,
            "Export",
            self.export_options,
            icon="export",
            width=108,
            size=13,
            align="left",
            arrow=True,
            height=34,
        )
        self.export_btn.pack(side="right")
        self.copy_btn = ui.Button(
            self.tab, "Copy JSON", self.copy_json, icon="copy", kind="plain", size=13, height=34
        )
        self.copy_btn.pack(side="right", padx=5)
        ui.Button(self.tab, "Clear", self.controller.clear_result, kind="plain", size=13, height=34).pack(
            side="right"
        )
        self.detail = ui.box(self.results)
        self.detail.pack(fill="x", pady=(12, 0))
        self.show_tab(self.active_tab)

    def change_notice(self, previous, data):
        changed = [r["field"] for r in comparison(previous, data) if r["changed"]]
        banner = ui.box(self.results, "tint", padx=12, pady=6)
        banner.pack(fill="x", pady=(0, 12))
        ui.Button(
            banner,
            "Review changes",
            lambda: self.controller.select_frame("Compare"),
            height=30,
            size=13,
            kind="link",
            icon="compare",
        ).pack(side="right")
        count = len(changed)
        caption = (
            "IP address changed"
            if "IP address" in changed
            else (f"{changed[0]} changed" if count == 1 else f"{count} fields changed")
        )
        ui.label(banner, f"{caption} since the previous result", color="accent", size=13, bold=True).pack(
            side="left"
        )

    def show_tab(self, name):
        self.active_tab = name
        data = self.controller.current_data
        ui.clear(self.detail)
        for key, btn in self.tab_buttons.items():
            btn.set(kind="active" if name == key else "plain")
        if name == "JSON":
            text = ui.textbox(self.detail, 15)
            text.pack(fill="both", expand=True)
            ui.put(text, to_json(data.get("raw", data)))
            return
        if name == "Fields":
            panel = ui.card(self.detail, pad=15)
            panel.pack(fill="x")
            ui.label(panel, "Click a value to copy it.", size=13, color="muted").pack(anchor="w")
            for key, title in {
                **FIELDS,
                "expanded": "Expanded IP",
                "reverse": "Reverse name",
                "fetchedAt": "Lookup time",
            }.items():
                if key in data:
                    self.field(panel, title, data[key])
            return
        self.detail.columnconfigure(0, weight=1, uniform="columns")
        self.detail.columnconfigure(1, weight=1, uniform="columns")
        network = ui.card(self.detail, pad=16)
        network.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        location = ui.card(self.detail, pad=16)
        location.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.card_title(network, "network", "Network")
        self.card_title(location, "pin", "Location", link=True)
        if data["source"] == "Local":
            fields = [
                ("Address", data["query"]),
                ("Scope", data["scope"]),
                ("Special range", data.get("block")),
                ("Expanded", data.get("expanded")),
                ("Reverse name", data.get("reverse")),
            ]
        else:
            fields = [
                ("ISP", data.get("isp")),
                ("Organization", data.get("org")),
                ("AS", data.get("as")),
                ("Time zone", data.get("timezone")),
                ("Postal code", data.get("zip")),
            ]
        if len(data["addresses"]) > 1:
            fields.append(("Resolved IPs", data["addresses"]))
        for title, value in fields:
            self.field(network, title, value)
        point = coordinates(data)
        if point:
            atlas = Atlas(location, height=141, open_map=lambda: self.controller.select_frame("Map"))
            atlas.pack(fill="x", pady=(3, 11))
            atlas.set_data(data)
            parts = list(dict.fromkeys(filter(None, [data.get("city"), data.get("regionName")])))
            place = self.with_code(", ".join(parts), data.get("region")) if parts else ""
            country = self.with_code(data.get("country"), data.get("countryCode"))
            place_label = ui.label(location, place or country, bold=True, size=16, wraplength=248)
            place_label.pack(anchor="w")
            if place:
                ui.label(location, country, color="muted", wraplength=248).pack(anchor="w", pady=(1, 4))
            ui.label(
                location, f"{point[0]:.4f}, {point[1]:.4f}   ·   Approximate", size=13, color="muted"
            ).pack(anchor="w")
        elif data["source"] == "Local":
            ui.label(location, "Local analysis", size=18, bold=True).pack(anchor="w", pady=(15, 5))
            message = (
                "Offline mode uses only local address information."
                if data["scope"] == "Public"
                else "This address is in a special-use range. It has no public IP location."
            )
            ui.label(
                location, message + " No geolocation request was sent.", color="muted", wraplength=251
            ).pack(anchor="w")
            ui.Button(
                location,
                "Calculate subnet",
                lambda: self.open_tool("Subnet"),
                kind="active",
                height=35,
                size=13,
                icon="network",
            ).pack(anchor="w", pady=(15, 0))
        else:
            for title, key in (("Country", "country"), ("Region", "regionName"), ("City", "city")):
                self.field(location, title, data.get(key))
            ui.label(location, "No coordinates were provided.", color="muted").pack(anchor="w", pady=12)

    @staticmethod
    def with_code(name, code):
        return f"{name} ({code})" if name and code else display(name or code)

    def card_title(self, panel, icon, text, link=False):
        row = ui.box(panel)
        row.pack(fill="x", pady=(0, 6))
        ui.Icon(row, icon).pack(side="left")
        ui.label(row, text, size=17, bold=True).pack(side="left", padx=9)
        if link:
            ui.Button(
                row, "Open map", lambda: self.controller.select_frame("Map"), kind="link", size=13, height=28
            ).pack(side="right")

    def field(self, parent, caption, value):
        ui.line(parent).pack(fill="x", pady=(6, 0))
        row = ui.box(parent)
        row.pack(fill="x", pady=(8, 3))
        row.columnconfigure(1, weight=1)
        ui.label(row, caption, color="muted", size=13).grid(row=0, column=0, sticky="nw", padx=(0, 10))
        data = ui.label(row, display(value), bold=True, wraplength=218, justify="right", cursor="hand2")
        data.grid(row=0, column=1, sticky="e")
        row.bind("<Configure>", lambda e: data.configure(wraplength=max(90, e.width - 108)))
        data.bind("<Button-1>", lambda _: self.controller.copy(display(value), caption))

    def refresh_recent(self):
        ui.clear(self.recent)
        items = self.data_manager.get_history()
        header = ui.box(self.recent)
        header.pack(fill="x")
        ui.label(header, "Recent lookups", size=17, bold=True).pack(side="left")
        ui.Button(
            header,
            "Manage history",
            lambda: self.controller.select_frame("Settings"),
            kind="link",
            size=13,
            height=30,
        ).pack(side="right")
        if not items:
            note = (
                "Your last successful searches will appear here."
                if self.controller.prefs["history"]
                else "History is paused."
            )
            ui.label(self.recent, note, color="muted", size=14).pack(anchor="w", pady=(6, 0))
        else:
            row = ui.box(self.recent)
            row.pack(fill="x", pady=(6, 0))
            for i, target in enumerate(items[:3]):
                row.columnconfigure(i, weight=1, uniform="recent")
                ui.Button(
                    row,
                    ui.shorten(target, 19),
                    lambda t=target: self.controller.open_target(t),
                    icon="recent",
                    size=13,
                    align="left",
                    width=180,
                ).grid(row=0, column=i, sticky="ew", padx=(0 if not i else 6, 0))
        self.sync_favorite()
        self.sync_input_favorite()

    def sync_input_favorite(self):
        try:
            target = normalize_target(self.search.get())
        except ValueError:
            self.star_btn.set(disabled=True)
            return
        saved = target in self.data_manager.get_favorites()
        self.star_btn.set(kind="active" if saved else "plain", disabled=False)

    def favorite_input(self):
        if self.search.get():
            self.add_fav(self.search.get())
        else:
            self.add_fav()

    def sync_favorite(self):
        if self.fav_btn is None:
            return
        data = self.controller.current_data
        active = data["target"] in self.data_manager.get_favorites()
        self.fav_btn.set(
            text="Favorited" if active else "Favorite",
            kind="active" if active else "normal",
            disabled=data["source"] == "Sample",
        )

    def add_fav(self, entered=None):
        data = self.controller.current_data
        if entered is None and data and data["source"] == "Sample":
            return
        try:
            target = (
                normalize_target(entered)
                if entered
                else (data["target"] if data else normalize_target(self.search.get()))
            )
            if target in self.data_manager.get_favorites():
                self.data_manager.remove_favorite(target)
                self.controller.status("Removed from favorites.")
            else:
                self.data_manager.add_favorite(target)
                self.controller.status("Saved to favorites.", "accent")
            self.controller.refresh_lists()
        except ValueError as error:
            self.controller.status(str(error), "danger")
        except sqlite3.Error:
            self.controller.status("Could not update favorites.", "danger")

    def save_snapshot(self):
        try:
            self.data_manager.save_snapshot(self.controller.current_data)
            self.controller.select_frame("Compare")
            if self.data_manager.warning:
                self.controller.status("Snapshot saved for this session only.", "warning")
            else:
                self.controller.status("Snapshot saved locally.", "accent")
        except sqlite3.Error:
            self.controller.status("Could not save the snapshot.", "danger")
        except ValueError:
            self.controller.status("This result is incomplete and cannot be saved.", "danger")

    def copy_json(self):
        data = self.controller.current_data
        if data:
            self.controller.copy(to_json(data.get("raw", data)), "API JSON" if data.get("raw") else "Result")

    def export_options(self):
        options = [
            ("Printable report (.html)", "html"),
            ("Full report (.json)", "json"),
            ("Full report (.csv)", "csv"),
            ("Redacted report (.html)", "redacted-html"),
            ("Redacted report (.json)", "redacted"),
            ("Copy redacted JSON", "copy"),
        ]
        if self.controller.current_data.get("raw"):
            options.append(("Original API data (.json)", "raw"))
        ui.popup(self.export_btn, [(text, lambda k=kind: self.export_file(k)) for text, kind in options])

    def export_file(self, kind="json"):
        data = self.controller.current_data
        if not data:
            self.controller.status("Look up an address before exporting.")
            return
        if kind in ("html", "redacted-html"):
            redact = kind == "redacted-html"
            self.controller.export(
                render_html(data, redacted=redact),
                "html",
                filename="ip-details-redacted" if redact else "ip-details",
            )
            return
        row = data["raw"] if kind == "raw" else report(data, redacted=kind in ("redacted", "copy"))
        if kind == "copy":
            self.controller.copy(to_json(row), "Redacted JSON")
        elif kind == "csv":
            self.controller.export(to_csv([row]), "csv")
        else:
            self.controller.export(
                to_json(row), filename="ip-details-redacted" if kind == "redacted" else "ip-details"
            )
