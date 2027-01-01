"""Address arithmetic and explicit, single-host connection diagnostics."""

import tkinter as tk
from datetime import datetime

from core.address import as_ip, normalize_target, subnet_info
from core.network_utils import NetworkUtils
from core.reports import display, to_csv, to_json

from . import ui


class PingTrend(tk.Canvas):
    """Render the selected host's manual checks in chronological order."""

    def __init__(self, parent):
        super().__init__(parent, height=92, width=1, bd=0, highlightthickness=0)
        ui.paint(self, bg="well")
        self.host, self.samples = "", []
        self.bind("<Configure>", self.redraw)

    def show(self, host, rows):
        self.host = host
        self.samples = [r["ms"] for r in reversed(rows) if r["host"] == host][-40:]
        self.redraw()

    def redraw(self, event=None):
        self.delete("all")
        width = self.winfo_width()
        if width < 2:
            return
        if not self.samples:
            self.create_text(
                width / 2,
                46,
                text="Run a ping to see the reply history for this host.",
                font=ui.font(13),
                fill=ui.C["muted"],
            )
            return
        times = [n for n in self.samples if n is not None]
        count = len(self.samples)
        peak = max(times, default=0)
        self.create_text(
            14,
            17,
            text=f"{ui.shorten(self.host, 26)}   ·   Timed replies   {len(times)} / {count}",
            font=ui.font(13, True),
            fill=ui.C["ink"],
            anchor="w",
        )
        summary = "×   No timed reply" if not times else "Peak   " + ("<1 ms" if peak < 1 else f"{peak:g} ms")
        if times and len(times) < count:
            summary += "     ×   No timed reply"
        self.create_text(width - 14, 17, text=summary, font=ui.font(12), fill=ui.C["muted"], anchor="e")
        self.create_line(14, 79, width - 14, 79, fill=ui.C["line"])
        pitch = min(25, (width - 28) / count)
        for i, value in enumerate(self.samples):
            x = 14 + pitch * (i + 0.5)
            if value is None:
                self.create_text(x, 73, text="×", font=ui.font(15, True), fill=ui.C["warning"])
            elif value == 0:
                self.create_oval(x - 3, 72, x + 3, 78, fill=ui.C["accent"], outline="")
            else:
                h = 4 + 39 * value / max(1, peak)
                self.create_rectangle(
                    x - pitch * 0.33, 79 - h, x + pitch * 0.33, 79, fill=ui.C["accent"], outline=""
                )


class ToolsFrame(tk.Frame):
    def __init__(self, master):
        super().__init__(master)
        ui.paint(self, bg="bg")
        self.controller = master
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.current_target = ""
        self.readings = []
        self.subnet = None
        self.tabs, self.buttons = {}, {}
        bar = ui.box(self)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        for key, title, icon in [
            ("Subnet", "Subnet calculator", "network"),
            ("DNS Lookup", "DNS lookup", "globe"),
            ("Ping Check", "Ping check", "tools"),
        ]:
            tab = ui.card(self)
            tab.columnconfigure(0, weight=1)
            tab.rowconfigure(3, weight=1)
            self.tabs[key] = tab
            button = ui.Button(bar, title, lambda k=key: self.select_tab(k), icon=icon, kind="plain")
            button.pack(side="left", padx=(0, 6))
            self.buttons[key] = button
        self.build_dns_tab()
        self.build_ping_tab()
        self.build_subnet_tab()
        self.select_tab("Subnet")

    def select_tab(self, name):
        for key, tab in self.tabs.items():
            self.buttons[key].set(kind="active" if key == name else "plain")
            if key == name:
                tab.grid(row=1, column=0, sticky="nsew")
            else:
                tab.grid_remove()

    def on_show(self):
        self.sync_mode()

    def set_target(self, target):
        self.cancel()
        self.current_target = target
        self.dns.set(target)
        self.ping.set(target)
        self.copy_dns.set(disabled=True)
        self.trend.show(target, self.readings)
        ui.put(self.dns_textbox, "")
        self.ping_result_lbl.configure(text="Ready")
        ui.paint(self.ping_result_lbl, fg="muted")
        data = self.controller.current_data
        address = data.get("query") if data and target else target
        if address and as_ip(address):
            self.cidr.set(f"{address}/{'64' if ':' in address else '24'}")
            self.candidate.set("")
            self.calculate()
        elif not target:
            self.example("192.168.1.42/24")
        self.sync_mode()

    def sync_mode(self):
        offline = self.controller.prefs["offline"]
        self.dns_button.set(disabled=offline or "dns" in self.controller.jobs.active)
        self.ping_button.set(disabled=offline or "ping" in self.controller.jobs.active)
        self.dns_hint.configure(
            text="Go online to use the system resolver."
            if offline
            else "Use the system resolver for A and AAAA records, or enter an IP for a reverse lookup."
        )
        self.ping_hint.configure(
            text="Go online to run a ping check."
            if offline
            else "Send one echo request to a host you manage. Some hosts block replies."
        )

    def cancel(self):
        if "dns" in self.controller.jobs.active:
            ui.put(self.dns_textbox, "Lookup cancelled.")
        if "ping" in self.controller.jobs.active:
            self.ping_result_lbl.configure(text="Cancelled")
        for key in ("ping", "dns"):
            self.controller.jobs.cancel(key)
        self.sync_mode()

    @staticmethod
    def input_row(tab, hint, button_text, command):
        row = ui.box(tab)
        row.grid(row=1, column=0, sticky="ew", pady=(0, 16))
        row.columnconfigure(0, weight=1)
        field = ui.Input(row, hint)
        field.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        field.entry.bind("<Return>", lambda _: command())
        button = ui.Button(row, button_text, command, kind="primary", height=42)
        button.grid(row=0, column=1)
        return field, button

    def build_dns_tab(self):
        tab = self.tabs["DNS Lookup"]
        self.dns_hint = ui.label(tab, color="muted", wraplength=590)
        self.dns_hint.grid(row=0, column=0, sticky="w", pady=(0, 14))
        self.dns, self.dns_button = self.input_row(
            tab, "Host name or IP address", "Fetch records", self.run_dns
        )
        self.dns_entry = self.dns.entry
        self.dns_textbox = ui.textbox(tab)
        self.dns_textbox.grid(row=3, column=0, sticky="nsew")
        self.copy_dns = ui.Button(
            tab,
            "Copy report",
            lambda: self.controller.copy(self.dns_textbox.get("1.0", "end-1c"), "DNS report"),
            kind="plain",
            icon="copy",
            disabled=True,
        )
        self.copy_dns.grid(row=4, column=0, sticky="e", pady=(8, 0))

    def run_dns(self):
        if self.dns_button.disabled:
            return
        try:
            host = normalize_target(self.dns.get())
        except ValueError as exc:
            self._update_dns_text(str(exc))
            return
        self.dns.set(host)
        self.copy_dns.set(disabled=True)
        ui.put(self.dns_textbox, "Fetching records…")

        def show(records):
            lines = [host, ""]
            for kind, values in records.items():
                lines.extend([kind, *[f"    {v}" for v in values or ["No records found"]], ""])
            self._update_dns_text("\n".join(lines))

        self.controller.jobs.submit(
            "dns", lambda stop: NetworkUtils.get_dns_records(host), show, self._update_dns_text
        )
        self.sync_mode()

    def _update_dns_text(self, text):
        ui.put(self.dns_textbox, text)
        self.copy_dns.set(disabled=False)
        self.sync_mode()

    def build_ping_tab(self):
        tab = self.tabs["Ping Check"]
        self.ping_hint = ui.label(tab, color="muted", wraplength=590)
        self.ping_hint.grid(row=0, column=0, sticky="w", pady=(0, 14))
        self.ping, self.ping_button = self.input_row(tab, "Host name or IP address", "Ping", self.run_ping)
        self.ping_entry = self.ping.entry
        summary = ui.box(tab)
        summary.grid(row=2, column=0, sticky="ew")
        self.ping_result_lbl = ui.label(summary, "Ready", size=21, bold=True, color="muted", wraplength=560)
        self.ping_result_lbl.pack(pady=(0, 10))
        self.trend = PingTrend(summary)
        self.trend.pack(fill="x", pady=(0, 8))
        self.ping_log = ui.textbox(tab, height=3)
        self.ping_log.grid(row=3, column=0, sticky="nsew")
        actions = ui.box(tab)
        actions.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        ui.Button(actions, "Clear log", self.clear_log, kind="plain").pack(side="left")
        self.save_ping = ui.Button(actions, "Export log", self.export_log, icon="export", disabled=True)
        self.save_ping.pack(side="right")

    @property
    def log(self):
        return [f"{r['time'][11:19]}    {r['host']}    {r['result']}" for r in self.readings]

    def export_log(self):
        # A Windows "<1 ms" reply is censored. Keep the human-readable
        # result and leave the numeric column blank instead of reporting zero.
        rows = [{**r, "ms": r["ms"] or None} for r in self.readings]
        self.controller.export(to_csv(rows), "csv", "ping-checks")

    def clear_log(self):
        self.readings.clear()
        self.trend.show("", [])
        self.save_ping.set(disabled=True)
        self.ping_result_lbl.configure(text="Ready")
        ui.paint(self.ping_result_lbl, fg="muted")
        ui.put(self.ping_log, "")

    def run_ping(self):
        if self.ping_button.disabled:
            return
        try:
            host = normalize_target(self.ping.get())
        except ValueError as exc:
            self.ping_result_lbl.configure(text=str(exc))
            ui.paint(self.ping_result_lbl, fg="danger")
            return
        self.ping.set(host)
        self.trend.show(host, self.readings)
        self.ping_result_lbl.configure(text="Pinging…")
        ui.paint(self.ping_result_lbl, fg="muted")

        def show(message, ms=None):
            self.ping_result_lbl.configure(text=message)
            ui.paint(self.ping_result_lbl, fg="accent" if ms is not None else "warning")
            self.readings.insert(
                0,
                {
                    "time": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "host": host,
                    "result": message,
                    "ms": ms,
                },
            )
            del self.readings[100:]
            self.trend.show(host, self.readings)
            self.save_ping.set(disabled=False)
            ui.put(self.ping_log, "\n".join(self.log))
            self.sync_mode()

        def result(ms):
            if ms is None:
                show("No timed reply")
            else:
                show("<1 ms" if ms == 0 else f"{ms:g} ms", ms)

        self.controller.jobs.submit(
            "ping", lambda stop: NetworkUtils.ping_host(host), result, show, timeout=8
        )
        self.sync_mode()

    def build_subnet_tab(self):
        tab = self.tabs["Subnet"]
        ui.label(
            tab,
            "Edit the example prefix length to match your network. Add an IP to test membership locally.",
            color="muted",
            wraplength=590,
        ).grid(row=0, column=0, sticky="w", pady=(0, 14))
        row = ui.box(tab)
        row.grid(row=1, column=0, sticky="ew")
        row.columnconfigure(0, weight=3, uniform="inputs")
        row.columnconfigure(1, weight=2, uniform="inputs")
        self.cidr = ui.Input(row, "IP address / prefix")
        self.candidate = ui.Input(row, "Test IP (optional)")
        self.cidr.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.candidate.grid(row=0, column=1, sticky="ew", padx=(0, 10))
        for field in (self.cidr, self.candidate):
            field.entry.bind("<Return>", lambda _: self.calculate())
        ui.Button(row, "Calculate", self.calculate, kind="primary", height=42).grid(row=0, column=2)
        options = ui.box(tab)
        options.grid(row=2, column=0, sticky="ew", pady=(6, 10))
        for label, value in (("IPv4 example", "192.168.1.42/24"), ("IPv6 example", "2001:db8:abcd::f/64")):
            ui.Button(options, label, lambda v=value: self.example(v), kind="plain", size=13, height=30).pack(
                side="left"
            )
        self.copy_subnet = ui.Button(
            options,
            "Copy JSON",
            lambda: self.controller.copy(to_json(self.subnet)),
            kind="link",
            size=13,
            height=30,
            icon="copy",
        )
        self.copy_subnet.pack(side="right")
        self.range_page = ui.Scroll(tab)
        self.range_page.grid(row=3, column=0, sticky="nsew")
        self.example("192.168.1.42/24")

    def example(self, value):
        self.cidr.set(value)
        self.candidate.set("")
        self.calculate()

    def calculate(self):
        parent = self.range_page.content
        ui.clear(parent)
        self.range_page.top()
        try:
            data = self.subnet = subnet_info(self.cidr.get(), self.candidate.get())
        except ValueError as error:
            self.subnet = None
            self.copy_subnet.set(disabled=True)
            ui.label(parent, str(error), color="danger", wraplength=500).pack(anchor="w", pady=12)
            return
        self.copy_subnet.set(disabled=False)
        if "contains" in data:
            word = "inside" if data["contains"] else "outside"
            ui.label(
                parent,
                f"{data['candidate']} is {word} {data['network']}",
                size=16,
                bold=True,
                wraplength=554,
                color="accent" if data["contains"] else "warning",
            ).pack(anchor="w", pady=(0, 10))
        summary = ui.box(parent, "well", padx=14, pady=12)
        summary.pack(fill="x", pady=(0, 5))
        ui.label(summary, data["network"], mono=True, size=18, bold=True, wraplength=520).pack(anchor="w")
        ui.label(
            summary,
            f"{data['prefix']} network bits    /    {data['hostBits']} host bits",
            color="muted",
            size=13,
        ).pack(anchor="w", pady=(4, 8))
        strip = ui.box(summary, "line", height=7)
        strip.pack(fill="x")
        width = data["prefix"] / (data["prefix"] + data["hostBits"])
        ui.box(strip, "accent").place(relwidth=width, relheight=1)
        ui.box(strip, "blue").place(relx=width, relwidth=1 - width, relheight=1)
        for caption, key in (
            ("Total addresses", "addresses"),
            ("Host addresses", "hosts"),
            ("First host", "first"),
            ("Last host", "last"),
            ("Broadcast", "broadcast"),
            ("Netmask", "netmask"),
            ("Wildcard", "wildcard"),
        ):
            row = ui.box(parent)
            row.pack(fill="x", pady=5)
            ui.label(row, caption, color="muted", size=13, width=18).pack(side="left", anchor="n")
            value = f"{data[key]:,}" if key in ("addresses", "hosts") else display(data[key])
            ui.label(row, value, mono=True, size=15, wraplength=425).pack(side="left")
