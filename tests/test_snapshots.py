"""Check portable lookup reports, their provenance and all-or-nothing imports."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.address import MY_IP
from core.api_client import IPAPIClient, sample_data
from core.data_manager import DataManager
from core.html_report import render_html
from core.reports import comparison, distance_km, report, to_json
from core.snapshots import MAX_FILE, read_reports
from tests.test_api import provider_fixture


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "transfer.json"
        self.db = DataManager(folder.name)
        self.addCleanup(self.db.close)
        self.api = IPAPIClient(
            transport=lambda url: provider_fixture(),
            resolver=lambda _: ["1.1.1.1", "2606:4700:4700::1111"],
        )
        self.sample = sample_data()
        self.local = self.api.fetch_data("localhost", offline=True)

    def test_reports_reopen_offline_from_desktop_and_cli_encodings(self):
        for record in (
            self.sample,
            self.local,
            self.api.fetch_data("2001:db8::42", offline=True),
            self.api.fetch_data("1.1.1.1", offline=True),
            self.api.fetch_data(MY_IP),
            self.api.fetch_data("café.example"),
        ):
            for encoding in ("utf-8", "utf-8-sig", "utf-16"):
                with self.subTest(source=record["source"], target=record["target"], encoding=encoding):
                    self.path.write_text(to_json(report(record)), encoding=encoding)
                    original = self.path.read_bytes()
                    with patch("socket.getaddrinfo", side_effect=AssertionError):
                        result = read_reports(self.path)
                    self.assertEqual(self.path.read_bytes(), original)
                    self.assertTrue(result[0].pop("imported"))
                    self.assertEqual(result, [{k: v for k, v in report(record).items() if k != "cached"}])

    def test_fictional_example_matches_recomputed_fields_and_distance(self):
        example = Path(__file__).resolve().parents[1] / "docs" / "sample-comparison.json"
        data = json.loads(example.read_text(encoding="utf-8"))
        before, after = read_reports(example)
        self.assertEqual((before["source"], after["source"]), ("Sample", "Sample"))
        self.assertEqual(data["fields"], comparison(before, after))
        self.assertEqual(data["approximateDistanceKm"], distance_km(before, after))

    def test_deduplication_preserves_existing_local_record_and_pair_order(self):
        first = self.db.save_snapshot(self.local)
        self.path.write_text(to_json({"before": self.sample, "after": self.local}), encoding="utf-8")
        pair = read_reports(self.path)
        ids, added = self.db.import_snapshots(pair)
        self.assertEqual(added, 1)
        self.assertEqual(ids[1], first)
        self.assertEqual(self.db.import_snapshots(pair), (ids, 0))
        imported, existing = self.db.snapshots()
        self.assertEqual(imported["id"], ids[0])
        self.assertTrue(imported["data"]["imported"])
        self.assertNotIn("imported", existing["data"])
        self.assertFalse(self.db.get_history())
        self.assertFalse(self.db.get_favorites())
        for redacted in (False, True):
            html = render_html(imported["data"], redacted=redacted)
            self.assertIn("Imported", html)
            self.assertEqual("203.0.113.42" in html, not redacted)

    def test_invalid_second_record_and_sql_failure_roll_back_first(self):
        with self.assertRaises(ValueError):
            self.db.import_snapshots([self.local, {"status": "success"}])
        self.assertEqual(self.db.snapshots(), [])
        self.db.db.execute(
            "CREATE TRIGGER reject_second BEFORE INSERT ON snapshots "
            "WHEN (SELECT COUNT(*) FROM snapshots) > 0 "
            "BEGIN SELECT RAISE(ABORT, 'Simulated write failure'); END;"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.import_snapshots([self.local, self.sample])
        self.assertEqual(self.db.snapshots(), [])

    def test_reject_invalid_reports_before_any_writes(self):
        for row in [
            report(self.sample, redacted=True),
            provider_fixture(),
            {"before": self.sample, "after": None},
            {"before": [], "after": self.local},
            [],
            None,
            *(
                {**self.sample, **changes}
                for changes in (
                    {"target": "https://example.org/private?q=sensitive"},
                    {"query": 1234},
                    {"lat": 90.1},
                    {"lon": None},
                    {"lat": True},
                    {"lon": float("nan")},
                    {"addresses": []},
                    {"addresses": ["203.0.113.42", ["::1"]]},
                    {"source": "ipstack"},
                    {"scope": "Public"},
                    {"country": "\ud800"},
                    {"raw": {"private": "secret"}},
                    {"isp": "field\x00text"},
                    {"imported": "false"},
                )
            ),
            {**self.local, "fetchedAt": "bad"},
            {**self.local, "target": "::1"},
            {**self.local, "source": []},
        ]:
            with self.subTest(row=row):
                self.path.write_text(json.dumps(row), encoding="utf-8")
                with self.assertRaises(ValueError):
                    read_reports(self.path)
        self.assertEqual(self.db.snapshots(), [])

    def test_reject_ambiguous_broken_and_overlarge_files(self):
        for raw in (
            b'{"before":0,"before":'
            + to_json(self.sample).encode()
            + b',"after":'
            + to_json(self.local).encode()
            + b"}",
            b"[[" * 2000,
            b"\x80\x80",
            b" " * (MAX_FILE + 1),
        ):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                read_reports(self.path)

    def test_partially_written_rows_cannot_break_view(self):
        self.db.save_snapshot(self.local)
        for row in (
            {"status": "success", "query": "no remaining fields"},
            {**self.sample, "addresses": 3},
            {**self.local, "fetchedAt": 42},
        ):
            self.db.db.execute(
                "INSERT INTO snapshots(saved,data) VALUES (?,?)", ("yesterday", json.dumps(row))
            )
        result = self.db.snapshots()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["data"]["target"], "localhost")
