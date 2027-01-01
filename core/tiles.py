"""Mercator projection and demand-driven cache for visible OpenStreetMap tiles."""

import json
import os
import re
from email.utils import parsedate_to_datetime
from math import asinh, atan, degrees, pi, radians, sinh, tan
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from time import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from . import USER_AGENT

MAX_LATITUDE = 85.05112878
WEEK = 7 * 86400
PNG = b"\x89PNG\r\n\x1a\n"
MAX_TILE = 512 * 1024


def project(lat, lon, zoom):
    size = 256 * (2**zoom)
    lat = min(MAX_LATITUDE, max(-MAX_LATITUDE, lat))
    return (lon + 180) * size / 360, (1 - asinh(tan(radians(lat))) / pi) * size / 2


def unproject(x, y, zoom):
    size = 256 * (2**zoom)
    y = min(size, max(0, y))
    return degrees(atan(sinh(pi * (1 - 2 * y / size)))), (x % size) * 360 / size - 180


def _expiry(headers, now):
    control = headers.get("Cache-Control", "")
    match = re.search(r"(?:^|,)\s*max-age\s*=\s*(\d+)", control, re.I)
    if match:
        return now + min(int(match[1]), 365 * 86400)
    if headers.get("Expires"):
        try:
            return parsedate_to_datetime(headers["Expires"]).timestamp()
        except (ValueError, TypeError, OverflowError):
            pass
    return now + WEEK


def _valid(data):
    return (
        len(data) <= MAX_TILE
        and data.startswith(PNG)
        and data[12:24] == b"IHDR\x00\x00\x01\x00\x00\x00\x01\x00"
    )


def _write(path, data):
    name = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            name = Path(temp.name)
            temp.write(data)
        os.replace(name, path)
    finally:
        if name:
            name.unlink(missing_ok=True)


class TileStore:
    """One tile per request. The UI requests only the currently visible viewport."""

    def __init__(self, directory: Path, opener=urlopen, clock=time):
        self.directory = directory
        self.open = opener
        self.clock = clock
        self._generation = 0
        self._lock = Lock()

    def get(self, tile):
        z, x, y = tile
        if not (1 <= z <= 17 and 0 <= x < 2**z and 0 <= y < 2**z):
            raise ValueError("Outside the tile grid")
        with self._lock:
            generation = self._generation
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / f"{z}-{x}-{y}.png"
        meta = path.with_suffix(".json")
        now = self.clock()
        data, info = None, {}
        try:
            with path.open("rb") as file:
                data = file.read(MAX_TILE + 1)
            if _valid(data):
                info = json.loads(meta.read_text(encoding="utf-8"))
                if info["expires"] > now:
                    return data
            else:
                data = None
        except (OSError, KeyError, ValueError, TypeError):
            info = {}
        headers = {"User-Agent": USER_AGENT, "Accept": "image/png"}
        if info.get("etag"):
            headers["If-None-Match"] = info["etag"]
        if info.get("modified"):
            headers["If-Modified-Since"] = info["modified"]
        request = Request(f"https://tile.openstreetmap.org/{z}/{x}/{y}.png", headers=headers)
        downloaded = False
        try:
            with self.open(request, timeout=6) as response:
                data = response.read(MAX_TILE + 1)
                headers = response.headers
                if not _valid(data):
                    raise ValueError("Invalid map tile")
                downloaded = True
        except HTTPError as exc:
            exc.close()
            if exc.code != 304 or data is None:
                raise
            headers = exc.headers
        details = {
            "expires": _expiry(headers, now),
            "etag": headers.get("ETag", info.get("etag")),
            "modified": headers.get("Last-Modified", info.get("modified")),
        }
        with self._lock:
            if generation == self._generation:
                if "no-store" in headers.get("Cache-Control", "").lower():
                    path.unlink(missing_ok=True)
                    meta.unlink(missing_ok=True)
                else:
                    if downloaded:
                        _write(path, data)
                    _write(meta, json.dumps(details).encode("utf-8"))
        return data

    def clear(self):
        with self._lock:
            self._generation += 1
            for file in self.directory.glob("*"):
                if re.fullmatch(r"\d+-\d+-\d+\.(png|json)", file.name):
                    file.unlink(missing_ok=True)
