"""Review saved results and compare network or location fields offline."""

import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox

from core.reports import comparison, display, distance_km, report, to_csv, to_json
from core.snapshots import read_reports

from . import ui
from .atlas import Atlas


class CompareFrame(tk.Frame):
    def __init__(self, master):
        super().__init__(master)
        ui.paint(self, bg="bg")
        self.controller = master
        self.store = master.data_manager
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.controls = ui.box(self)
        self.controls.grid(row=0, column=0, sticky="ew")
        self.page = ui.Scroll(self)
        self.page.grid(row=1, column=0, sticky="nsew")
        self.saved = []
        self.choices = {}
        self.left = self.right = None
        self.only_changes = False
        self.show_map = False
        self.baseline = None

    def on_show(self, imported=None):
        latest = self.saved[0]["id"] if self.saved else None
        last_target = self.choices.get(0, {}).get("data", {}).get("target")
        self.saved = self.store.snapshots()
        self.choices = {s["id"]: s for s in self.saved}
        current = self.controller.current_data
        baseline = self.controller.previous_data
        if baseline:
            self.choices[-1] = {"data": baseline, "id": -1, "saved": "Previous result"}
        if current and self.choices:
            visible = report(current)
            visible.pop("cached", None)
            if baseline or not any(visible == s["data"] for s in self.saved):
                self.choices[0] = {"data": visible, "id": 0, "saved": "Current lookup"}
        ids = list(self.choices)
        new_change = baseline is not None and baseline is not self.baseline
        self.baseline = baseline
        if not ids:
            self.right = self.left = None
            self.empty()
            return
        if imported:
            self.only_changes = False
            if imported[0] != imported[-1]:
                self.left, self.right = imported
            elif 0 in ids:
                self.left, self.right = imported[0], 0
            else:
                self.right = imported[0]
                self.left = next((i for i in ids if i != self.right), self.right)
        elif new_change:
            self.left, self.right = -1, 0
            self.only_changes = True
        elif (
            latest != ids[0]
            or (0 in ids and current["target"] != last_target)
            or self.right not in ids
            or self.left not in ids
            or (self.left == self.right and len(ids) > 1)
        ):
            self.right = 0 if 0 in ids else ids[0]
            self.left = next((i for i in ids if i != self.right), self.right)
            self.only_changes = False
        self.render()

    def empty(self):
        ui.clear(self.controls)
        ui.clear(self.page.content)
        panel = ui.card(self.page.content, pad=30)
        panel.pack(fill="x")
        ui.Icon(panel, "compare", size=34).pack(anchor="w")
        ui.label(panel, "See what changed", size=23, bold=True).pack(anchor="w", pady=(13, 8))
        ui.label(
            panel,
            "Save a snapshot from the dashboard or import a full JSON report. "
            "Compare it with your next lookup or another report, even offline.",
            size=15,
            color="muted",
            wraplength=510,
        ).pack(anchor="w")
        actions = ui.box(panel)
        actions.pack(anchor="w", pady=(23, 0))
        ui.Button(
            actions,
            "Go to dashboard",
            lambda: self.controller.select_frame("Dashboard"),
            kind="primary",
            height=40,
        ).pack(side="left", padx=(0, 10))
        self.add_import_button(actions)

    def add_import_button(self, parent):
        self.import_button = ui.Button(
            parent, "Import JSON", self.import_file, kind="normal", size=13, height=32
        )
        self.import_button.pack(side="right")

    def import_file(self):
        path = filedialog.askopenfilename(
            parent=self,
            title="Import a full IP Details report or comparison",
            filetypes=[("JSON reports", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            records = read_reports(path)
            names = "\n".join(f"{row['query']}   /   {row['source']}" for row in records)
            if not messagebox.askyesno(
                "Import snapshots",
                f"{names}\n\nSave these results locally? Existing copies will be reused. "
                "The app will use the file without contacting a provider.",
                parent=self,
            ):
                return
            ids, added = self.store.import_snapshots(records)
            self.on_show(imported=ids)
            if self.store.warning:
                self.controller.status(
                    "Opened for this session only. Local storage is unavailable.", "warning"
                )
            elif not added:
                self.controller.status("Opened matching snapshots. No duplicates were saved.", "accent")
            else:
                self.controller.status(
                    f"Imported {added} new snapshot{'s' if added > 1 else ''} locally.", "accent"
                )
        except ValueError as exc:
            self.controller.status(str(exc), "danger")
        except (OSError, sqlite3.Error):
            self.controller.status("Could not read the report or write to local storage.", "danger")

    def select(self, side, item):
        if side == "left":
            if item == self.right:
                self.right = self.left
            self.left = item
        else:
            if item == self.left:
                self.left = self.right
            self.right = item
        self.render()

    def restore(self, item):
        data = self.choices[item]["data"]
        self.controller.cancel_search()
        self.controller.select_frame("Dashboard")
        self.controller.frames["Dashboard"].search.set("")
        self.controller.display_result(data)
        self.controller.status("Opened a saved snapshot. No new lookup was made.")

    def remove(self, item):
        if messagebox.askyesno("Delete snapshot", "Delete this local snapshot?", parent=self):
            try:
                self.store.delete_snapshot(item)
                self.on_show()
                self.controller.status("Snapshot deleted.")
            except sqlite3.Error:
                self.controller.status("Could not delete the snapshot.", "danger")

    def picker(self, side, index, title, column, single):
        panel = ui.card(self.controls, pad=12)
        panel.grid(
            row=0,
            column=column,
            columnspan=2 if single else 1,
            sticky="nsew",
            padx=(0, 0) if single else ((0, 6) if column == 0 else (6, 0)),
        )
        header = ui.box(panel)
        header.pack(fill="x")
        ui.label(header, title, size=13, color="muted", bold=True).pack(side="left")
        if index > 0:
            ui.Button(header, "Delete", lambda: self.remove(index), kind="danger", size=12, height=26).pack(
                side="right"
            )
            ui.Button(header, "Open", lambda: self.restore(index), kind="link", size=12, height=26).pack(
                side="right"
            )
        labels = {}
        for ident, row in self.choices.items():
            data = row["data"]
            origin = f"#{ident}" if ident > 0 else row["saved"]
            stamp = data.get("fetchedAt") or row["saved"]
            label = f"{origin}   ·   {data['query']}   ·   {stamp.replace('T', ' ')}"
            labels[label] = ident
        selected = self.choices[index]
        data = selected["data"]
        prefix = f"#{index}" if index > 0 else ("Before" if index == -1 else "Now")
        value = ui.shorten(f"{prefix}   ·   {data['query']}", 31)
        ui.Choice(
            panel,
            list(labels),
            value,
            lambda key: self.select(side, labels[key]),
            width=220,
            height=36,
            size=13,
            disabled=single,
        ).pack(fill="x", pady=(5, 7))
        stamp = (data.get("fetchedAt") or selected["saved"]).replace("T", " ").replace("Z", " UTC")
        prefix = "Imported   /   " if data.get("imported") else ""
        ui.label(panel, f"{prefix}{data['source']}   /   {stamp}", color="muted", size=12).pack(anchor="w")

    def render(self):
        ui.clear(self.controls)
        ui.clear(self.page.content)
        self.page.top()
        single = len(self.choices) == 1
        for column in (0, 1):
            self.controls.columnconfigure(column, weight=1, uniform="snapshots")
        self.picker("left", self.left, "Saved snapshot" if single else "A   /   Baseline", 0, single)
        if single:
            ui.label(
                self.controls,
                "Look up another address or refresh this one to compare two results.",
                color="muted",
            ).grid(row=1, column=0, columnspan=2, sticky="w", pady=15)
            actions = ui.box(self.controls)
            actions.grid(row=2, column=0, columnspan=2, sticky="w")
            ui.Button(actions, "New lookup", self.controller.focus_search, kind="primary").pack(
                side="left", padx=(0, 10)
            )
            self.add_import_button(actions)
            return
        self.picker("right", self.right, "B   /   Compare with", 1, False)
        before, after = self.choices[self.left]["data"], self.choices[self.right]["data"]
        self.rows = comparison(before, after)
        count = sum(row["changed"] for row in self.rows)
        distance = distance_km(before, after)
        bar = ui.box(self.controls)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=12)
        ui.label(
            bar, f"{count} of {len(self.rows)} fields differ", bold=True, color="accent" if count else "muted"
        ).pack(side="left")
        self.add_import_button(bar)
        ui.Button(
            bar,
            "Export CSV",
            lambda: self.controller.export(to_csv(self.rows), "csv", "comparison"),
            kind="plain",
            size=13,
        ).pack(side="right")
        ui.Button(bar, "Export JSON", self.export_json, kind="plain", size=13).pack(side="right")
        ui.Button(
            bar,
            "Changes only",
            self.toggle,
            kind="active" if self.only_changes else "normal",
            size=13,
            height=32,
        ).pack(side="right", padx=6)
        if distance is not None:
            location = ui.box(self.controls)
            location.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 10))
            ui.label(
                location,
                f"Approximate distance between markers    {distance:,.1f} km",
                size=13,
                color="muted",
            ).pack(side="left")
            ui.Button(
                location,
                "Hide map" if self.show_map else "Show map",
                self.toggle_map,
                icon="map",
                size=13,
                height=29,
                kind="link",
            ).pack(side="right")
            if self.show_map:
                atlas = Atlas(self.page.content, height=228)
                atlas.pack(fill="x", pady=(0, 10))
                atlas.set_pair(before, after)
        table = ui.card(self.page.content, pad=0)
        table.pack(fill="x")
        table.columnconfigure(0, weight=3, uniform="fields")
        table.columnconfigure(1, weight=5, uniform="fields")
        table.columnconfigure(2, weight=5, uniform="fields")
        if self.only_changes and not count:
            ui.label(table, "The selected fields match.", color="muted", padx=15, pady=15).grid(
                row=0, column=0, columnspan=3, sticky="ew"
            )
        for i, row in enumerate(self.rows):
            if self.only_changes and not row["changed"]:
                continue
            changed = row["changed"]
            for j, key in enumerate(("field", "before", "after")):
                cell = ui.label(
                    table,
                    display(row[key]),
                    size=13 if j == 0 else 14,
                    bold=changed and j == 2,
                    anchor="w",
                    wraplength=155,
                    padx=12,
                    pady=9,
                    bg="tint" if changed else "panel",
                    color="accent" if changed and j == 2 else ("ink" if j else "muted"),
                )
                cell.grid(row=i * 2, column=j, sticky="nsew")
                cell.bind("<Configure>", lambda e, c=cell: c.configure(wraplength=max(80, e.width - 26)))
            ui.line(table).grid(row=i * 2 + 1, column=0, columnspan=3, sticky="ew")

    def toggle(self):
        self.only_changes = not self.only_changes
        self.render()

    def toggle_map(self):
        self.show_map = not self.show_map
        self.render()

    def export_json(self):
        before, after = self.choices[self.left], self.choices[self.right]
        data = {
            "before": report(before["data"]),
            "after": report(after["data"]),
            "fields": self.rows,
            "approximateDistanceKm": distance_km(before["data"], after["data"]),
        }
        self.controller.export(to_json(data), "json", "comparison")
