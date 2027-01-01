"""Validate portable reports before displaying or storing them. No network access."""

import json
from datetime import datetime
from pathlib import Path

from .address import MY_IP, address_info, as_ip, normalize_target
from .api_client import PROVIDERS, coordinates
from .reports import FIELDS

MAX_FILE = 512 * 1024
INVALID = "Choose a full IP Details JSON report or comparison. Redacted and raw exports cannot be imported."
ALLOWED = set(FIELDS) | {"status", "expanded", "reverse", "fetchedAt", "cached", "imported"}


def _address(value):
    if isinstance(value, str) and "%" not in value:
        ip = as_ip(value)
        if ip is not None and str(ip) == value:
            return ip
    raise ValueError(INVALID)


def validated_snapshot(data: dict) -> dict:
    """Accept only normalized fields. URLs, credentials and raw payloads stay out."""
    if not isinstance(data, dict) or data.get("status") != "success" or data.keys() - ALLOWED:
        raise ValueError(INVALID)
    for key, value in data.items():
        if key in ("addresses", "lat", "lon", "cached", "imported") or value is None:
            continue
        if not isinstance(value, str) or len(value) > 520 or not value.isprintable():
            raise ValueError(INVALID)
    for flag in ("cached", "imported"):
        if flag in data and type(data[flag]) is not bool:
            raise ValueError(INVALID)
    ip = _address(data.get("query"))
    if any(data.get(k) != v for k, v in address_info(ip).items()):
        raise ValueError(INVALID)
    target = data.get("target")
    if not target or (target != MY_IP and normalize_target(target) != target):
        raise ValueError(INVALID)
    if as_ip(target) is not None and target != str(ip):
        raise ValueError(INVALID)
    addresses = data.get("addresses")
    if not isinstance(addresses, list) or not addresses or addresses[0] != str(ip):
        raise ValueError(INVALID)
    for value in addresses:
        _address(value)
    source = data.get("source")
    if source not in (*PROVIDERS, "Local", "Sample"):
        raise ValueError(INVALID)
    if source in PROVIDERS and data["scope"] != "Public":
        raise ValueError(INVALID)
    if source == "Sample":
        if str(ip) != "203.0.113.42" or target != "sample.example" or data.get("fetchedAt") is not None:
            raise ValueError(INVALID)
    else:
        stamp = data.get("fetchedAt")
        if not stamp or len(stamp) != 20:
            raise ValueError(INVALID)
        datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
    has_point = data.get("lat") is not None or data.get("lon") is not None
    if has_point and (
        source == "Local"
        or coordinates(data) is None
        or any(type(data.get(key)) not in (int, float) for key in ("lat", "lon"))
    ):
        raise ValueError(INVALID)
    return {key: value for key, value in data.items() if key != "cached"}


def _unique_keys(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(INVALID)
        result[name] = value
    return result


def read_reports(path: Path | str) -> list[dict]:
    """Return one full export or both sides in their original order. Ignore computed differences."""
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ValueError("Choose a JSON file no larger than 512 KB.")
    try:
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        record = json.loads(raw.decode(encoding), object_pairs_hook=_unique_keys)
        if isinstance(record, dict) and "before" in record and "after" in record:
            records = [record["before"], record["after"]]
        else:
            records = [record]
        return [{**validated_snapshot(item), "imported": True} for item in records]
    except (ValueError, RecursionError, OverflowError):
        raise ValueError(INVALID) from None
