"""Shared display, comparison and export functions. All calculations are local."""

import csv
import json
import os
from io import StringIO
from math import acos, asin, atan2, cos, degrees, hypot, radians, sin, sqrt
from pathlib import Path
from tempfile import NamedTemporaryFile

from .api_client import coordinates

FIELDS = {
    "target": "Input",
    "query": "IP address",
    "type": "IP version",
    "scope": "Address scope",
    "block": "Special range",
    "addresses": "Resolved addresses",
    "isp": "ISP",
    "org": "Organization",
    "as": "Autonomous system",
    "continent": "Continent",
    "country": "Country",
    "countryCode": "Country code",
    "regionName": "Region",
    "region": "Region code",
    "city": "City",
    "zip": "Postal code",
    "timezone": "Time zone",
    "lat": "Latitude",
    "lon": "Longitude",
    "source": "Source",
}


def display(value):
    if isinstance(value, list):
        return ", ".join(map(str, value)) or "—"
    return "—" if value is None or value == "" else str(value)


def comparison(before: dict, after: dict) -> list[dict]:
    rows = []
    for key, label in FIELDS.items():
        left, right = before.get(key), after.get(key)
        if left is None and right is None:
            continue
        # Address order can rotate. The actual chosen IP is compared separately.
        changed = set(left or []) != set(right or []) if key == "addresses" else left != right
        rows.append({"field": label, "before": left, "after": right, "changed": changed})
    return rows


def distance_km(before: dict, after: dict) -> float | None:
    a, b = coordinates(before), coordinates(after)
    if not a or not b:
        return None
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return round(12742.0 * asin(sqrt(min(1, h))), 1)


def arc_points(before: dict, after: dict) -> list[tuple[float, float]]:
    """Interpolate the short great-circle arc, omitting ambiguous antipodes."""
    start, end = coordinates(before), coordinates(after)
    if not start or not end:
        return []

    def vector(point):
        lat, lon = map(radians, point)
        return cos(lat) * cos(lon), cos(lat) * sin(lon), sin(lat)

    a, b = vector(start), vector(end)
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    if abs(dot) > 1 - 1e-12:
        return []
    angle = acos(dot)
    points = []
    for i in range(65):
        t = i / 64
        x, y, z = (sin((1 - t) * angle) * u + sin(t * angle) * v for u, v in zip(a, b, strict=True))
        points.append((degrees(atan2(z, hypot(x, y))), degrees(atan2(y, x))))
    return points


def report(data: dict, *, redacted=False) -> dict:
    if redacted:
        # Allowlist by design. No raw JSON, target, address, time, ASN or fine location.
        return {
            "redacted": True,
            **({"imported": True} if data.get("imported") else {}),
            **{
                key: data.get(key)
                for key in ("source", "type", "scope", "continent", "country", "countryCode")
            },
        }
    return {key: value for key, value in data.items() if key != "raw"}


def to_json(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _cell(value):
    if not isinstance(value, str):
        return display(value) if isinstance(value, list) else value
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def to_csv(rows: list[dict]) -> str:
    if not rows:
        return ""
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    for row in rows:
        writer.writerow({key: _cell(value) for key, value in row.items()})
    return output.getvalue()


def save_text(path: str | Path, content: str):
    """Replace only after the new file has been written in the same directory."""
    dest = Path(path)
    temp = None
    try:
        with NamedTemporaryFile(
            "w", encoding="utf-8", newline="", dir=dest.parent, prefix=".ip-details-", delete=False
        ) as file:
            temp = Path(file.name)
            file.write(content)
        os.replace(temp, dest)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
