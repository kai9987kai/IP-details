"""Drive the real Tk views with isolated files and a fake provider. No network."""

import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

try:
    import tkinter as tk
except ImportError:
    tk = None
else:
    from app import App
    from frames import ui

from core.address import MY_IP
from core.api_client import IPAPIClient, sample_data
from tests.test_api import provider_fixture


@unittest.skipIf(tk is None, "Tk is not installed")
class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.calls = []

        def fixture(url):
            self.calls.append(url)
            return provider_fixture(url.split("/")[-1] or "1.1.1.1")

        api = IPAPIClient(transport=fixture, resolver=lambda _: ["1.1.1.1", "1.0.0.1"])
        try:
            self.app = App(data_dir=self.directory, api_client=api)
        except tk.TclError as exc:
            if "display" in str(exc).lower():
                self.skipTest("No graphical display")
            raise
        self.addCleanup(self.app.destroy)
        self.app.geometry("1100x700+0+0")
        self.errors = []
        self.app.report_callback_exception = lambda _type, exc, tb: self.errors.append(exc)
        self.dashboard = self.app.frames["Dashboard"]
        self.tools = self.app.frames["Tools"]
        self.atlas = self.app.frames["Map"]
        self.store = self.app.data_manager
        self.app.update()

    def tearDown(self):
        self.app.update()
        if self.errors:
            raise self.errors[0]

    def drain(self):
        deadline = time.monotonic() + 4
        while self.app.jobs.active and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.01)
        self.app.update()
        self.assertEqual(self.app.jobs.active, {})

    def search(self, query):
        self.dashboard.search.set(query)
        self.dashboard.search_btn.invoke()
        self.drain()

    def assert_page(self, scroll):
        self.app.update()
        self.assertTrue(scroll.content.winfo_viewable())
        self.assertGreater(scroll.content.winfo_width(), 450)
        self.assertLessEqual(scroll.content.winfo_width(), scroll.canvas.winfo_width())
        self.assertTrue(scroll.content.winfo_children()[0].winfo_ismapped())

    def test_launch_without_network_and_all_views(self):
        self.assertIsNone(self.app.current_data)
        self.assert_page(self.dashboard.page)
        for name in ("Settings", "Tools", "Map", "Compare", "Dashboard"):
            self.app.sidebar_buttons[name].invoke()
            self.app.update()
            page = self.app.active_frame
            self.assertIs(page, self.app.frames[name])
            if hasattr(page, "page"):
                self.assert_page(page.page)
            if name == "Tools":
                self.assert_page(self.tools.range_page)
        self.assertFalse(self.calls)
        self.assertFalse((self.directory / "tiles").exists())

    def test_repeated_success_error_success_and_local(self):
        self.search("https://example.org/secret-path")
        self.assertEqual(self.dashboard.search.get(), "example.org")
        self.assertEqual(self.tools.ping.get(), "example.org")
        self.assertEqual(self.atlas.data["city"], "City")
        self.search("8.8.8.8")
        self.assertEqual(self.app.current_data["query"], "8.8.8.8")
        self.search("1.1.999.2")
        self.assertIsNone(self.app.current_data)
        self.assertFalse(self.atlas.data)
        self.assertTrue(self.atlas.street_btn.disabled)
        self.assertEqual(self.tools.dns.get(), "")
        self.search("::1")
        self.assertEqual(self.app.current_data["scope"], "Loopback")
        self.assertEqual(self.store.get_history(), ["::1", "8.8.8.8", "example.org"])
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(self.atlas.center_btn.disabled)
        self.assert_page(self.dashboard.page)

    def test_superseded_lookup_cannot_replace_view_or_history(self):
        started, resume = Event(), Event()

        def slow_reply(url):
            started.set()
            resume.wait(3)
            return provider_fixture()

        self.app.api_client.transport = slow_reply
        self.app.open_target("1.1.1.1")
        self.assertTrue(started.wait(2))
        try:
            self.search("::1")
            self.assertEqual(self.app.current_data["query"], "::1")
        finally:
            resume.set()
        # The late result reaches the queue, but its cancelled token prevents
        # it from replacing the active view or entering the history.
        job = self.app.jobs.results.get(timeout=2)
        self.app.jobs.results.put(job)
        self.app.jobs.poll()
        self.assertEqual(self.app.current_data["query"], "::1")
        self.assertEqual(self.store.get_history(), ["::1"])
        self.assertFalse(self.atlas.data.get("city"))

    def test_real_button_bindings_and_offline_persistence(self):
        button = self.app.sidebar_buttons["Tools"]
        button.event_generate("<ButtonPress-1>", x=10, y=10)
        button.event_generate("<ButtonRelease-1>", x=10, y=10)
        self.app.update()
        self.assertIs(self.app.active_frame, self.tools)
        self.app.mode.select("Offline")
        self.app.select_frame("Dashboard")
        self.app.show_sample()
        self.app.select_frame("Map")
        self.atlas.street_btn.invoke()
        self.assertFalse(self.atlas.street.running)
        self.assertTrue(self.store.preferences()["offline"])
        self.assertFalse(self.calls)

    def test_map_loads_only_on_request_and_stops_when_hidden(self):
        self.app.show_sample()
        self.app.select_frame("Map")
        self.app.update()
        street = self.atlas.street
        png = (Path(__file__).resolve().parents[1] / "assets" / "app.png").read_bytes()
        with patch.object(self.atlas.store, "get", return_value=png) as tiles:
            self.assertFalse(street.running)
            tiles.assert_not_called()
            self.atlas.street_btn.invoke()
            self.app.update()
            self.assertTrue(street.running)
            self.assertTrue(street.visible)
            deadline = time.monotonic() + 3
            while not street.images and time.monotonic() < deadline:
                self.app.update()
                time.sleep(0.01)
            self.assertTrue(street.images)
            self.assertTrue(set(street.images).issubset(street.visible))
            self.app.select_frame("Dashboard")
            self.assertFalse(street.running)
            self.assertIsNone(street.scheduled)
            self.assertNotIn("tile", self.app.jobs.active)

    def test_offline_blocks_remote_actions_before_worker_submission(self):
        self.dashboard.my_btn.invoke()
        self.drain()
        self.assertEqual(self.calls, ["https://ipwho.is/"])
        self.assertEqual(self.store.get_history(), [MY_IP])
        self.assertEqual(self.tools.ping.get(), "1.1.1.1")
        self.dashboard.auto.select("10 sec")
        self.assertTrue(self.app.timer)
        self.app.select_frame("Map")
        self.app.update()
        self.assertTrue(self.app.stop_auto.winfo_viewable())
        self.app.select_frame("Dashboard")
        self.app.mode.select("Offline")
        self.assertIsNone(self.app.timer)
        self.assertTrue(self.dashboard.my_btn.disabled)
        self.assertFalse(self.app.stop_auto.winfo_ismapped())
        self.assertTrue(self.tools.dns_button.disabled)
        self.assertTrue(self.tools.ping_button.disabled)
        self.assertTrue(self.atlas.open_btn.disabled)
        self.assertTrue(self.atlas.street_btn.disabled)
        with patch("frames.map_frame.webbrowser.open") as browser:
            self.atlas.open_map()
            browser.assert_not_called()
        self.search("1.1.1.1")
        self.assertEqual(self.app.current_data["source"], "Local")
        self.search("test.example")
        self.assertIsNone(self.app.current_data)
        self.assertEqual(len(self.calls), 1)

    def test_auto_refresh_keeps_view_and_pauses_for_edits(self):
        self.search("1.1.1.1")
        self.dashboard.show_tab("JSON")
        self.dashboard.auto.select("1 min")
        self.tools.cidr.set("192.0.2.1/31")
        self.app.refresh(automatic=True)
        self.drain()
        self.assertEqual(self.dashboard.active_tab, "JSON")
        self.assertEqual(self.tools.cidr.get(), "192.0.2.1/31")
        self.assertEqual(len(self.calls), 2)
        self.dashboard.search.set("different.example")
        self.assertEqual(self.app.refresh_seconds, 0)
        self.assertIsNone(self.app.timer)

    def test_live_change_without_writing_a_snapshot(self):
        self.app.open_target(MY_IP)
        self.drain()
        self.app.api_client.transport = lambda url: provider_fixture("8.8.8.8")
        self.app.refresh()
        self.drain()
        self.app.refresh()
        self.drain()
        self.assertEqual(self.app.previous_data["query"], "1.1.1.1")
        self.assertNotIn("raw", self.app.previous_data)
        self.app.select_frame("Compare")
        compare = self.app.frames["Compare"]
        self.assertEqual((compare.left, compare.right), (-1, 0))
        self.assertTrue(compare.only_changes)
        compare.toggle_map()
        self.assert_page(compare.page)
        self.assertTrue(compare.show_map)
        self.assertEqual(
            [r["field"] for r in compare.rows if r["changed"]], ["IP address", "Resolved addresses"]
        )
        self.assertFalse(self.store.snapshots())
        self.app.select_frame("Dashboard")
        self.app.clear_result()
        self.assertIsNone(self.app.previous_data)
        self.assertIsNone(self.app.current_data)
        self.assertEqual(self.dashboard.search.get(), "")
        self.app.select_frame("Compare")
        self.assertFalse(compare.choices)

    def test_settings_and_favorites(self):
        self.dashboard.search.set("EXAMPLE.ORG.")
        self.dashboard.star_btn.invoke()
        self.assertEqual(self.store.get_favorites(), ["example.org"])
        self.assertFalse(self.calls)
        self.app.select_frame("Settings")
        settings = self.app.frames["Settings"]
        self.assertEqual(settings.fav_list.get(0), "example.org")
        settings.controls["history"].select("Off")
        settings.load_item("example.org")
        self.drain()
        self.assertEqual(self.store.get_history(), [])
        self.assertEqual(self.app.current_data["target"], "example.org")
        self.dashboard.fav_btn.invoke()
        self.assertEqual(self.store.get_favorites(), [])
        settings.controls["history"].select("On")
        self.search("::1")
        with patch("tkinter.messagebox.askyesno", return_value=False):
            settings.clear_history()
        self.assertEqual(self.store.get_history(), ["::1"])
        with patch("tkinter.messagebox.askyesno", return_value=True):
            settings.clear_history()
        self.assertEqual(self.store.get_history(), [])

    def test_privacy_controls_survive_failed_storage(self):
        with patch.object(self.store, "set_preference", side_effect=sqlite3.OperationalError):
            self.app.set_preference("offline", True)
            self.app.set_preference("history", False)
        self.search("1.1.1.1")
        self.assertEqual(self.app.current_data["source"], "Local")
        self.assertFalse(self.calls)
        self.assertFalse(self.store.get_history())

    def test_snapshots_restore_compare_and_delete_without_network(self):
        self.app.show_sample()
        self.dashboard.save_snapshot()
        compare = self.app.frames["Compare"]
        self.assertEqual(len(compare.saved), 1)
        self.app.open_target("127.0.0.1")
        self.drain()
        self.dashboard.save_snapshot()
        self.assertEqual(len(compare.saved), 2)
        self.assertTrue(any(row["changed"] for row in compare.rows))
        self.assert_page(compare.page)
        compare.toggle()
        self.assertTrue(compare.only_changes)
        compare.restore(compare.left)
        self.app.update()
        self.assertEqual(self.app.current_data["source"], "Sample")
        self.app.select_frame("Compare")
        with patch("tkinter.messagebox.askyesno", return_value=True):
            compare.remove(compare.left)
        self.assertEqual(len(self.store.snapshots()), 1)
        self.assertFalse(self.calls)

    def test_short_window_themes_and_long_addresses(self):
        self.app.geometry("900x600")
        self.search("2001:db8:ffff:eeee:dddd:cccc:aaaa:bbbb")
        self.dashboard.show_tab("Fields")
        for mode in ("Light", "System", "Dark"):
            self.app.appearance_mode_optionemenu.select(mode)
            self.assert_page(self.dashboard.page)
            self.assertEqual(self.store.preferences()["theme"], mode)
        self.assertTrue(self.dashboard.page.scrollbar.winfo_ismapped())
        self.assertEqual(self.app.cget("bg"), ui.DARK["bg"])
        self.app.show_sample()
        self.assert_page(self.dashboard.page)
        self.assertTrue(self.dashboard.fav_btn.winfo_ismapped())
        self.assertTrue(self.dashboard.export_btn.winfo_ismapped())

    def test_import_full_and_comparison_reports_without_network_or_duplicate_writes(self):
        self.app.geometry("900x600")
        self.app.mode.select("Offline")
        self.app.select_frame("Compare")
        view = self.app.frames["Compare"]
        file = self.directory / "report.json"
        sample = sample_data()
        local = self.app.api_client.fetch_data("127.0.0.1", offline=True)
        file.write_text(json.dumps(sample), encoding="utf-8")
        with (
            patch("tkinter.filedialog.askopenfilename", return_value=str(file)),
            patch("tkinter.messagebox.askyesno", return_value=False) as confirm,
        ):
            view.import_button.invoke()
            self.assertFalse(self.store.snapshots())
            confirm.return_value = True
            view.import_button.invoke()
            self.assertEqual(len(view.saved), 1)
            self.assertEqual(view.left, view.right)
            file.write_text(json.dumps({"before": sample, "after": local, "fields": []}), encoding="utf-8")
            view.import_button.invoke()
            self.app.update()
            self.assertTrue(any(r["changed"] for r in view.rows))
            self.assertEqual(view.choices[view.left]["data"]["query"], sample["query"])
            self.assertEqual(view.choices[view.right]["data"]["query"], local["query"])
            for button in view.import_button.master.winfo_children():
                self.assertTrue(button.winfo_ismapped())
                self.assertEqual(button.winfo_width(), button.winfo_reqwidth())
            with patch.object(self.app, "export") as export:
                view.export_json()
                file.write_text(export.call_args.args[0], encoding="utf-8")
            view.import_button.invoke()
            self.assertEqual(len(view.saved), 2)
            self.assertIn("No duplicates", self.app.status_label.cget("text"))
            file.write_text('{"redacted":true}', encoding="utf-8")
            view.import_button.invoke()
            self.assertEqual(confirm.call_count, 4)
            self.assertEqual(len(self.store.snapshots()), 2)
            self.assertIn("full IP Details JSON", self.app.status_label.cget("text"))
        view.restore(view.right)
        self.assertIn("Imported", self.dashboard.source_note.cget("text"))
        self.assertEqual(self.app.current_data["query"], "127.0.0.1")
        self.assertFalse(self.calls)
        self.assertFalse(self.store.get_history())

    def test_long_host_cannot_hide_refresh_controls(self):
        self.app.geometry("900x600")
        self.search("w" * 55 + ".example")
        control = self.dashboard.auto
        self.assertTrue(control.winfo_viewable())
        self.assertEqual(control.winfo_width(), control.winfo_reqwidth())
        label, note = self.dashboard.auto_label, self.dashboard.source_note
        self.assertTrue(label.winfo_viewable())
        self.assertEqual(label.winfo_width(), label.winfo_reqwidth())
        self.assertLessEqual(note.winfo_x() + note.winfo_width(), label.winfo_x())
        self.assertGreater(note.winfo_height(), label.winfo_height())

    def test_diagnostics_and_calculator(self):
        self.app.select_frame("Tools")
        self.tools.select_tab("DNS Lookup")
        self.tools.dns.set("localhost")
        with patch("core.network_utils.resolve", return_value=["127.0.0.1", "::1"]):
            self.tools.run_dns()
            self.drain()
        self.assertIn("127.0.0.1", self.tools.dns_textbox.get("1.0", "end"))
        self.tools.select_tab("Ping Check")
        self.tools.ping.set("localhost")
        with patch("core.network_utils.NetworkUtils.ping_host", return_value=0):
            self.tools.run_ping()
            self.drain()
        self.assertEqual(self.tools.ping_result_lbl.cget("text"), "<1 ms")
        self.assertIn("localhost", self.tools.log[0])
        self.tools.clear_log()
        self.assertFalse(self.tools.log)
        self.tools.select_tab("Subnet")
        self.tools.cidr.set("::1/128")
        self.tools.candidate.set("::2")
        self.tools.calculate()
        self.assertFalse(self.tools.subnet["contains"])
        self.tools.cidr.set("not valid")
        self.tools.calculate()
        self.assertTrue(self.tools.copy_subnet.disabled)

    def test_json_csv_and_redacted_export(self):
        self.search("example.org")
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(self.directory / "result.json")):
            self.dashboard.export_file()
        self.assertEqual(json.loads((self.directory / "result.json").read_text())["query"], "1.1.1.1")
        with patch.object(self.app, "export") as export:
            self.dashboard.export_file("redacted")
            self.assertNotIn("1.1.1.1", export.call_args.args[0])
            self.dashboard.export_file("csv")
            self.assertIn("example.org", export.call_args.args[0])
        with patch.object(self.app, "copy") as copy:
            self.dashboard.copy_btn.invoke()
            self.assertEqual(json.loads(copy.call_args.args[0]), provider_fixture())

    def test_ping_trend_uses_only_manual_checks_for_the_selected_host(self):
        self.app.select_frame("Tools")
        self.tools.select_tab("Ping Check")
        with patch("core.network_utils.NetworkUtils.ping_host", side_effect=[0, 5, None, 10]) as ping:
            for host in ("localhost", "::1", "localhost", "localhost"):
                self.tools.ping.set(host)
                self.tools.run_ping()
                self.drain()
            self.assertEqual(ping.call_count, 4)
        self.assertEqual(self.tools.trend.samples, [0, None, 10])
        self.assertEqual(len(self.tools.readings), 4)
        with patch.object(self.app, "export") as export:
            self.tools.save_ping.invoke()
            text = export.call_args.args[0]
            self.assertIn("localhost,<1 ms,\r\n", text)
            self.assertIn("::1,5 ms,5", text)
        self.tools.clear_log()
        self.assertTrue(self.tools.save_ping.disabled)
        self.assertFalse(self.tools.trend.samples)

    def test_map_navigation_and_replacement(self):
        self.app.show_sample()
        self.app.select_frame("Map")
        self.app.update()
        atlas = self.atlas.map_widget
        self.assertGreater(len(atlas.find_all()), 150)
        atlas.center()
        self.assertAlmostEqual(atlas.lat, 38.7223)
        atlas.scale_view(1)
        self.assertGreater(atlas.zoom, 4)
        atlas.pan(100, 10)
        atlas.reset()
        self.assertEqual(atlas.zoom, 1)
        with patch("frames.map_frame.webbrowser.open") as browser:
            self.atlas.open_map()
            self.assertIn("38.7223", browser.call_args.args[0])
        self.app.open_target("::1")
        self.drain()
        self.assertTrue(self.atlas.open_btn.disabled)
        self.assertFalse(atlas.data.get("lat"))


if __name__ == "__main__":
    unittest.main()
