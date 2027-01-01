"""Per-user storage. No network requests, UI callbacks or background writers."""

import json
import os
import sqlite3
import sys
from pathlib import Path

from .address import MY_IP, normalize_target
from .api_client import PROVIDERS, timestamp
from .snapshots import validated_snapshot


def user_directory() -> Path:
    override = os.environ.get("IP_DETAILS_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "IP-Details"


PREFERENCES = {
    "theme": ("Dark", "Light", "System"),
    "provider": PROVIDERS,
    "offline": (False, True),
    "history": (True, False),
    "topmost": (False, True),
}


class DataManager:
    def __init__(self, data_dir=None):
        self.directory = Path(data_dir) if data_dir is not None else user_directory()
        self.warning = ""
        self.path = self.directory / "details.sqlite3"
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.db = self._connect(self.path)
        except (sqlite3.Error, OSError):
            self.warning = "Local files unavailable. Changes will only last for this session."
            self.db = self._connect(":memory:")

    @staticmethod
    def _connect(path):
        db = sqlite3.connect(path, timeout=1)
        try:
            db.executescript("""
                PRAGMA secure_delete = ON;
                CREATE TABLE IF NOT EXISTS preferences (
                    name TEXT PRIMARY KEY, value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS targets (
                    seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, target TEXT NOT NULL,
                    UNIQUE(kind, target)
                );
                CREATE TABLE IF NOT EXISTS snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, saved TEXT NOT NULL, data TEXT NOT NULL
                );
            """)
        except sqlite3.Error:
            db.close()
            raise
        return db

    def close(self):
        self.db.close()

    def preferences(self) -> dict:
        result = {key: options[0] for key, options in PREFERENCES.items()}
        for key, value in self.db.execute("SELECT name, value FROM preferences"):
            try:
                choice = json.loads(value)
            except (ValueError, RecursionError):
                continue
            if key in PREFERENCES and choice in PREFERENCES[key]:
                result[key] = choice
        return result

    def set_preference(self, name, value):
        if name not in PREFERENCES or value not in PREFERENCES[name]:
            raise ValueError("Unknown preference")
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO preferences VALUES (?, ?)", (name, json.dumps(value)))

    def _list(self, kind):
        return [
            row[0]
            for row in self.db.execute("SELECT target FROM targets WHERE kind = ? ORDER BY seq DESC", (kind,))
        ]

    @staticmethod
    def _canonical(target):
        return MY_IP if target == MY_IP else normalize_target(target)

    def _add(self, kind, target):
        self.db.execute(
            "INSERT OR REPLACE INTO targets(kind, target) VALUES (?, ?)", (kind, self._canonical(target))
        )
        if kind == "history":
            self.db.execute("""DELETE FROM targets WHERE seq IN (
                SELECT seq FROM targets WHERE kind = 'history' ORDER BY seq DESC LIMIT -1 OFFSET 100
            )""")

    def get_history(self):
        return self._list("history")

    def get_favorites(self):
        return self._list("favorite")

    def add_to_history(self, target):
        if self.preferences()["history"]:
            with self.db:
                self._add("history", target)

    def add_favorite(self, target):
        with self.db:
            self._add("favorite", target)

    def remove_favorite(self, target):
        with self.db:
            self.db.execute("DELETE FROM targets WHERE kind = 'favorite' AND target = ?", (target,))

    def clear_favorites(self):
        with self.db:
            self.db.execute("DELETE FROM targets WHERE kind = 'favorite'")

    def clear_history(self):
        with self.db:
            self.db.execute("DELETE FROM targets WHERE kind = 'history'")

    def import_list(self, path, kind: str) -> tuple[int, int]:
        """Explicitly merge a legacy history.txt or favorites.txt, newest first."""
        if kind not in ("history", "favorite"):
            raise ValueError("Choose history or favorites.")
        with Path(path).open("rb") as file:
            raw = file.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            raise ValueError("The list is too large. Use a text file under 256 KB.")
        valid, skipped = {}, 0
        for line in raw.decode("utf-8-sig").splitlines():
            if line.strip():
                try:
                    valid[self._canonical(line.strip())] = None
                except ValueError:
                    skipped += 1
        existing = set(self._list(kind))
        with self.db:
            for item in reversed(valid):
                self._add(kind, item)
        return len(set(self._list(kind)) - existing), skipped

    def save_snapshot(self, data: dict) -> int:
        # Store the displayed fields only. Raw provider responses can contain
        # unrelated details, and should not silently become part of saved reports.
        record = validated_snapshot({k: v for k, v in data.items() if k != "raw"})
        with self.db:
            return self._insert_snapshot(record)

    def _insert_snapshot(self, record):
        cursor = self.db.execute(
            "INSERT INTO snapshots(saved, data) VALUES (?, ?)",
            (timestamp(), json.dumps(record, allow_nan=False)),
        )
        return cursor.lastrowid

    def import_snapshots(self, records: list[dict]) -> tuple[list[int], int]:
        """Import the entire selection atomically, reusing identical stored results."""

        def identity(item):
            return json.dumps({k: v for k, v in item.items() if k != "imported"}, sort_keys=True)

        matches = {identity(row["data"]): row["id"] for row in reversed(self.snapshots())}
        ids = []
        added = 0
        with self.db:
            for item in records:
                record = {**validated_snapshot(item), "imported": True}
                key = identity(record)
                if key not in matches:
                    matches[key] = self._insert_snapshot(record)
                    added += 1
                ids.append(matches[key])
        return ids, added

    def snapshots(self) -> list[dict]:
        result = []
        for index, saved, raw in self.db.execute("SELECT id, saved, data FROM snapshots ORDER BY id DESC"):
            try:
                data = validated_snapshot(json.loads(raw))
                if isinstance(saved, str) and saved.isprintable() and index > 0:
                    result.append({"id": index, "saved": saved, "data": data})
            except (ValueError, RecursionError, TypeError, OverflowError):
                continue
        return result

    def delete_snapshot(self, index: int):
        with self.db:
            self.db.execute("DELETE FROM snapshots WHERE id = ?", (index,))
