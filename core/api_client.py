"""Single-address HTTPS lookups with a consistent, backwards-compatible result."""

import json
import math
import os
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timezone
from http.client import HTTPException
from ipaddress import ip_address
from threading import Event, Lock
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import quote_plus, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import USER_AGENT
from .address import MY_IP, address_info, as_ip, normalize_target
from .network_utils import resolve

PROVIDERS = ("ipwho.is", "ipstack")
MAX_BODY = 128 * 1024


class LookupFailure(Exception):
    """Safe to show in the UI. Never include URLs, credentials or response text."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise LookupFailure("The provider redirected the request. No redirect was followed.")


def _get_json(url: str) -> dict:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=8) as response:
            body = response.read(MAX_BODY + 1)
    except HTTPError as error:
        error.close()
        if error.code == 429:
            raise LookupFailure("Provider rate limit reached. Try again later.") from None
        if error.code in (401, 403):
            raise LookupFailure("Access denied. Check your provider key and HTTPS plan.") from None
        raise LookupFailure(f"Provider returned HTTP {error.code}. Try again later.") from None
    except (OSError, HTTPException):
        raise LookupFailure("Could not reach the provider over HTTPS. Check your connection.") from None
    try:
        if len(body) > MAX_BODY:
            raise ValueError
        payload = json.loads(body.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError
        # Reject unpaired surrogates before they reach Tk or a UTF-8 export.
        json.dumps(payload, allow_nan=False, ensure_ascii=False).encode("utf-8")
        return payload
    except (ValueError, RecursionError):
        raise LookupFailure("The provider sent an invalid or oversized response.") from None


def coordinates(data: dict) -> tuple[float, float] | None:
    """Only accept a complete, finite coordinate pair. Zero is valid."""
    lat, lon = data.get("lat"), data.get("lon")
    if isinstance(lat, bool) or isinstance(lon, bool):
        return None
    try:
        lat, lon = float(lat), float(lon)
    except (ValueError, TypeError, OverflowError):
        return None
    if math.isfinite(lat) and math.isfinite(lon) and abs(lat) <= 90 and abs(lon) <= 180:
        return lat, lon
    return None


def _clean(value):
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return None
    text = " ".join(str(value).split())
    return "".join(c for c in text if c.isprintable())[:512] or None


def _normalize(reply: dict, provider: str, expected: str | None) -> dict:
    if reply.get("success") is False or "error" in reply:
        if provider == "ipstack":
            raise LookupFailure("ipstack rejected the request. Check the key, HTTPS plan and quota.")
        raise LookupFailure("The provider has no result for this address.")
    ip = as_ip(reply.get("ip")) if isinstance(reply.get("ip"), str) else None
    if ip is None or "%" in str(ip) or (expected is not None and str(ip) != expected):
        raise LookupFailure("The provider returned a missing or mismatched IP address.")
    info = address_info(ip)
    if info["scope"] != "Public":
        raise LookupFailure("The provider did not return a public IP address.")
    stack = provider == "ipstack"
    connection = reply.get("connection")
    connection = connection if isinstance(connection, dict) else {}
    zone = reply.get("time_zone" if stack else "timezone")
    zone = zone if isinstance(zone, dict) else {}
    point = coordinates({"lat": reply.get("latitude"), "lon": reply.get("longitude")})
    asn = _clean(connection.get("asn"))
    return {
        **info,
        "country": _clean(reply.get("country_name" if stack else "country")),
        "countryCode": _clean(reply.get("country_code")),
        "regionName": _clean(reply.get("region_name" if stack else "region")),
        "region": _clean(reply.get("region_code")),
        "city": _clean(reply.get("city")),
        "zip": _clean(reply.get("zip" if stack else "postal")),
        "lat": point[0] if point else None,
        "lon": point[1] if point else None,
        "timezone": _clean(zone.get("id")),
        "isp": _clean(connection.get("isp")),
        "org": _clean(connection.get("org")),
        "as": f"AS{asn}" if asn and asn.isdigit() else asn,
        "continent": _clean(reply.get("continent_name" if stack else "continent")),
        "source": provider,
        "raw": reply,
    }


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sample_data() -> dict:
    """A deliberately fictional record, kept separate from lookups and history."""
    return {
        **address_info(ip_address("203.0.113.42")),
        "status": "success",
        "source": "Sample",
        "target": "sample.example",
        "fetchedAt": None,
        "country": "Portugal",
        "countryCode": "PT",
        "continent": "Europe",
        "regionName": "Lisbon",
        "region": "11",
        "city": "Lisbon",
        "zip": "1100",
        "lat": 38.7223,
        "lon": -9.1393,
        "timezone": "Europe/Lisbon",
        "isp": "Example Networks",
        "org": "Example Studio",
        "as": "AS64496",
        "addresses": ["203.0.113.42"],
        "cached": False,
    }


class IPAPIClient:
    """Resolve names locally. Only the chosen public IP goes to the selected API."""

    def __init__(self, *, transport=_get_json, resolver=resolve, clock=monotonic):
        self.transport = transport
        self.resolver = resolver
        self.clock = clock
        self._cache = OrderedDict()
        self._lock = Lock()
        self._generation = 0

    def clear_cache(self):
        with self._lock:
            self._cache.clear()
            self._generation += 1

    def fetch_data(
        self, query: str, *, provider=PROVIDERS[0], offline=False, refresh=False, cancel: Event | None = None
    ) -> dict:
        try:
            target = MY_IP if query == MY_IP else normalize_target(query)
        except ValueError as error:
            return {"status": "fail", "message": str(error)}
        try:
            return self._fetch(target, provider, offline, refresh, cancel or Event())
        except LookupFailure as error:
            return {"status": "fail", "message": str(error)}
        except (OSError, ValueError, RecursionError, HTTPException):
            return {"status": "fail", "message": "Lookup failed. Check your connection and try again."}

    def _fetch(self, target, provider, offline, refresh, cancel):
        with self._lock:
            generation = self._generation
        if provider not in PROVIDERS:
            raise LookupFailure("Choose a supported provider.")
        addresses = []
        ip = None
        if target != MY_IP:
            ip = as_ip(target)
            if ip is not None:
                addresses = [str(ip)]
            elif target == "localhost" or target.endswith(".localhost"):
                addresses = ["127.0.0.1", "::1"]
                ip = ip_address(addresses[0])
            else:
                if offline:
                    raise LookupFailure("Offline mode is on. Enter a numeric address or localhost.")
                if cancel.is_set():
                    raise LookupFailure("Lookup cancelled.")
                try:
                    addresses = self.resolver(target)
                    ip = ip_address(addresses[0])
                except (OSError, IndexError, ValueError):
                    raise LookupFailure(
                        "Could not resolve that host. Check the name and connection."
                    ) from None
        elif offline:
            raise LookupFailure("My IP needs an online lookup. Turn off offline mode to continue.")
        if cancel.is_set():
            raise LookupFailure("Lookup cancelled.")

        if ip is not None:
            local = address_info(ip)
            if offline or local["scope"] != "Public":
                return {
                    **local,
                    "target": target,
                    "source": "Local",
                    "status": "success",
                    "addresses": addresses,
                    "cached": False,
                    "fetchedAt": timestamp(),
                }

        address = str(ip) if ip is not None else None
        cache_key = (provider, address)
        if address and not refresh:
            with self._lock:
                cached = self._cache.get(cache_key)
                if cached and self.clock() - cached[0] < 300:
                    return {**deepcopy(cached[1]), "cached": True, "target": target, "addresses": addresses}
        key = None
        if provider == "ipstack":
            key = os.environ.get("IPSTACK_ACCESS_KEY", "").strip()
            if not key:
                raise LookupFailure("Set IPSTACK_ACCESS_KEY or choose ipwho.is in Settings.")
            url = f"https://api.ipstack.com/{address or 'check'}?" + urlencode({"access_key": key})
        else:
            url = f"https://ipwho.is/{address or ''}"
        if cancel.is_set():
            raise LookupFailure("Lookup cancelled.")
        reply = self.transport(url)
        if not isinstance(reply, dict):
            raise LookupFailure("The provider returned an invalid response.")
        if key:
            raw = json.dumps(reply)
            if any(value in raw for value in (json.dumps(key)[1:-1], quote_plus(key), "access_key=")):
                raise LookupFailure("The provider echoed credentials. The response was discarded.")
        result = {**_normalize(reply, provider, address), "status": "success", "fetchedAt": timestamp()}
        with self._lock:
            if cancel.is_set():
                raise LookupFailure("Lookup cancelled.")
            if address and generation == self._generation:
                self._cache[cache_key] = self.clock(), deepcopy(result)
                self._cache.move_to_end(cache_key)
                if len(self._cache) > 48:
                    self._cache.popitem(last=False)
        return {**result, "cached": False, "target": target, "addresses": addresses or [result["query"]]}
