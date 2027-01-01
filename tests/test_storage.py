import csv
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from core.address import MY_IP
from core.api_client import sample_data
from core.cli import main
from core.data_manager import DataManager, user_directory
from core.html_report import render_html
from core.reports import arc_points, comparison, distance_km, report, save_text, to_csv, to_json


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.db = DataManager(self.path)
        self.addCleanup(self.db.close)

    def test_directory_override(self):
        with patch.dict(os.environ, {"IP_DETAILS_HOME": str(self.path)}):
            self.assertEqual(user_directory(), self.path.resolve())

    def test_history_mru_limit_dedupe_and_pause(self):
        for i in range(110):
            self.db.add_to_history(f"host{i}.example")
        self.db.add_to_history("HOST33.Example.")
        items = self.db.get_history()
        self.assertEqual(len(items), 100)
        self.assertEqual(items[:2], ["host33.example", "host109.example"])
        self.assertNotIn("host0.example", items)
        self.db.set_preference("history", False)
        self.db.add_to_history("not-persisted.example")
        self.assertEqual(self.db.get_history(), items)
        self.db.clear_history()
        self.assertEqual(self.db.get_history(), [])

    def test_favorites_normalized_without_urls(self):
        self.db.add_favorite("http://example.com:8080/path?secret=true")
        self.db.add_favorite("EXAMPLE.COM.")
        self.db.add_favorite(MY_IP)
        self.assertEqual(self.db.get_favorites(), [MY_IP, "example.com"])
        self.db.remove_favorite(MY_IP)
        self.assertEqual(self.db.get_favorites(), ["example.com"])
        self.db.clear_favorites()
        self.assertEqual(self.db.get_favorites(), [])

    def test_legacy_merge_and_size_limit(self):
        file = self.path / "favorites.txt"
        text = "My public IP\nEXAMPLE.ORG.\nexample.org\ninvalid host\n::1\n"
        file.write_text(text, encoding="utf-8-sig")
        self.db.add_favorite("other.example")
        self.assertEqual(self.db.import_list(file, "favorite"), (3, 1))
        self.assertEqual(self.db.get_favorites(), [MY_IP, "example.org", "::1", "other.example"])
        self.assertEqual(file.read_text(encoding="utf-8-sig"), text)
        self.assertEqual(self.db.import_list(file, "history"), (3, 1))
        file.write_bytes(b"a" * (256 * 1024 + 1))
        with self.assertRaises(ValueError):
            self.db.import_list(file, "history")

    def test_reopen_snapshots_without_raw(self):
        data = {**sample_data(), "raw": {"secret": "do not store"}}
        index = self.db.save_snapshot(data)
        self.db.add_to_history("host.example")
        self.db.add_favorite("::1")
        self.db.set_preference("theme", "System")
        self.db.set_preference("offline", True)
        self.db.close()
        reopened = DataManager(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.preferences()["theme"], "System")
        self.assertTrue(reopened.preferences()["offline"])
        self.assertEqual(reopened.get_history(), ["host.example"])
        self.assertEqual(reopened.get_favorites(), ["::1"])
        self.assertNotIn("secret", str(reopened.snapshots()))
        self.assertEqual(reopened.snapshots()[0]["data"]["query"], data["query"])
        reopened.clear_history()
        self.assertEqual(len(reopened.snapshots()), 1)
        reopened.delete_snapshot(index)
        self.assertEqual(reopened.snapshots(), [])
        self.assertEqual(reopened.get_favorites(), ["::1"])

    def test_corrupt_rows_do_not_break_reopen(self):
        with self.db.db:
            self.db.db.execute("INSERT INTO preferences VALUES ('theme', 'garbage')")
            self.db.db.execute("INSERT INTO snapshots(saved, data) VALUES ('yesterday', '{bad')")
        self.assertEqual(self.db.preferences()["theme"], "Dark")
        self.assertEqual(self.db.snapshots(), [])
        with self.assertRaises(ValueError):
            self.db.save_snapshot({"status": "fail"})
        with self.assertRaises(ValueError):
            self.db.set_preference("provider", "unknown")

    def test_storage_fallback_does_not_overwrite_invalid_file(self):
        folder = self.path / "bad"
        folder.mkdir()
        bad = folder / "details.sqlite3"
        bad.write_bytes(b"not a database")
        fallback = DataManager(folder)
        self.addCleanup(fallback.close)
        self.assertTrue(fallback.warning)
        fallback.add_favorite("localhost")
        self.assertEqual(fallback.get_favorites(), ["localhost"])
        self.assertEqual(bad.read_bytes(), b"not a database")

    def test_safe_replace(self):
        file = self.path / "report.json"
        file.write_text("original")
        with (
            patch("core.reports.os.replace", side_effect=PermissionError),
            self.assertRaises(PermissionError),
        ):
            save_text(file, "new")
        self.assertEqual(file.read_text(), "original")
        self.assertFalse(list(self.path.glob(".ip-details-*")))
        save_text(file, "café")
        self.assertEqual(file.read_bytes(), "café".encode())


class ReportTests(unittest.TestCase):
    def test_html_escapes_text_and_has_no_remote_assets(self):
        row = {
            **sample_data(),
            "city": "<script>alert(1)</script>",
            "org": "A & B",
            "raw": {"unknown": "hidden"},
        }
        html = render_html(row)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("A &amp; B", html)
        self.assertIn("<svg", html)
        self.assertIn("Natural Earth", html)
        self.assertIn("default-src 'none'", html)
        for forbidden in ("hidden", "<script>", "src=", "https://", "http://"):
            self.assertNotIn(forbidden, html)

    def test_redacted_html_has_no_marker_or_identifiers(self):
        html = render_html(sample_data(), redacted=True)
        self.assertIn("Redacted summary", html)
        self.assertIn("Portugal", html)
        for forbidden in ("203.0.113", "Lisbon", "sample.example", "<svg", "38.7223", "AS64496"):
            self.assertNotIn(forbidden, html)

    def test_map_arc_at_date_line_and_antipodes(self):
        a, b = {"lat": 0, "lon": 179}, {"lat": 0, "lon": -179}
        points = arc_points(a, b)
        self.assertAlmostEqual(points[0][1], 179)
        self.assertAlmostEqual(points[-1][1], -179)
        self.assertAlmostEqual(abs(points[len(points) // 2][1]), 180)
        self.assertFalse(arc_points(a, a))
        self.assertFalse(arc_points(a, {"lat": 0, "lon": -1}))
        self.assertFalse(arc_points({}, b))

    def test_shared_report_is_allowlisted(self):
        data = {**sample_data(), "unknown": "private", "raw": {"nested": "private"}}
        shared = to_json(report(data, redacted=True))
        for field in ("203.0.113", "sample.example", "Lisbon", "private", "64496", "38.7223"):
            self.assertNotIn(field, shared)
        self.assertIn("Portugal", shared)
        self.assertNotIn("raw", report(data))

    def test_csv_is_quoted_and_does_not_activate_formulas(self):
        row = {
            "city": "São Paulo, Brasil",
            "org": "=cmd()",
            "isp": "  +123",
            "comment": "\tmalformed",
            "lat": -40.1234,
            "line": "one\ntwo",
        }
        result = next(csv.DictReader(StringIO(to_csv([row]))))
        for key in ("org", "isp", "comment"):
            self.assertEqual(result[key][0], "'")
        self.assertEqual(result["lat"], "-40.1234")
        for key in ("city", "line"):
            self.assertEqual(result[key], row[key])

    def test_compare_stable_fields_only(self):
        a = {**sample_data(), "addresses": ["::1", "127.0.0.1"]}
        b = {
            **a,
            "addresses": list(reversed(a["addresses"])),
            "cached": True,
            "fetchedAt": "now",
            "isp": "Other network",
        }
        self.assertEqual([r["field"] for r in comparison(a, b) if r["changed"]], ["ISP"])
        self.assertEqual(distance_km(a, b), 0)
        self.assertIsNone(distance_km({}, a))
        self.assertAlmostEqual(distance_km({"lat": 0, "lon": 179}, {"lat": 0, "lon": -179}), 222.4)
        self.assertAlmostEqual(distance_km({"lat": 90, "lon": 0}, {"lat": -90, "lon": 0}), 20015.1)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(args)
        return status, out.getvalue(), err.getvalue()

    def test_cli_local_success_and_failure(self):
        status, text, err = self.run_cli("lookup", "127.0.0.1", "--offline")
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(json.loads(text)["scope"], "Loopback")
        status, text, err = self.run_cli("lookup", "--me", "--offline")
        self.assertEqual((status, text), (1, ""))
        self.assertIn("online", err)
        self.assertNotIn("127.0.0.1", self.run_cli("lookup", "127.0.0.1", "--redacted")[1])

    def test_cli_cidr_csv(self):
        status, data, _ = self.run_cli("subnet", "::1/128", "--contains", "::1", "--format", "csv")
        self.assertEqual(status, 0)
        self.assertEqual(next(csv.DictReader(StringIO(data)))["contains"], "True")

    def test_cli_html(self):
        status, text, err = self.run_cli("lookup", "192.0.2.1", "--format", "html", "--redacted", "--offline")
        self.assertEqual((status, err), (0, ""))
        self.assertIn("Redacted summary", text)
        self.assertNotIn("192.0.2.1", text)


if __name__ == "__main__":
    unittest.main()
