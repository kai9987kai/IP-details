import json
import unittest
from io import BytesIO
from threading import Event
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from core.address import MY_IP
from core.api_client import IPAPIClient, LookupFailure, _get_json, _NoRedirect, coordinates


def provider_fixture(ip="1.1.1.1"):
    return {
        "ip": ip,
        "success": True,
        "country": "Example Country",
        "country_code": "EX",
        "continent": "Europe",
        "region": "North",
        "region_code": "N",
        "city": "City",
        "latitude": 0,
        "longitude": "-5.5",
        "postal": "0010",
        "timezone": {"id": "UTC"},
        "connection": {"isp": "Example", "org": "Example Org", "asn": 64496},
    }


class LookupTests(unittest.TestCase):
    def setUp(self):
        self.now = 1
        self.http = Mock(return_value=provider_fixture())
        self.resolve = Mock(return_value=["1.1.1.1", "::1"])
        self.api = IPAPIClient(transport=self.http, resolver=self.resolve, clock=lambda: self.now)

    def test_contract_and_no_path_leak(self):
        result = self.api.fetch_data("https://test.example/path?secret=value")
        self.resolve.assert_called_once_with("test.example")
        self.http.assert_called_once_with("https://ipwho.is/1.1.1.1")
        self.assertNotIn("secret", json.dumps(result))
        expected = {
            "status": "success",
            "target": "test.example",
            "query": "1.1.1.1",
            "country": "Example Country",
            "countryCode": "EX",
            "city": "City",
            "regionName": "North",
            "region": "N",
            "zip": "0010",
            "timezone": "UTC",
            "isp": "Example",
            "org": "Example Org",
            "as": "AS64496",
            "lat": 0,
            "lon": -5.5,
            "type": "IPv4",
            "scope": "Public",
            "addresses": ["1.1.1.1", "::1"],
        }
        self.assertEqual({key: result[key] for key in expected}, expected)

    def test_self_lookup_uses_root_and_bypasses_cache(self):
        for _ in range(2):
            self.assertEqual(self.api.fetch_data(MY_IP)["target"], MY_IP)
        self.assertEqual(self.http.call_count, 2)
        self.assertEqual(self.http.call_args.args, ("https://ipwho.is/",))
        self.resolve.assert_not_called()

    def test_offline_is_a_hard_boundary(self):
        for value in ("8.8.8.8", "192.168.0.2", "2001:db8::12", "2606:4700:4700::1111"):
            result = self.api.fetch_data(value, offline=True)
            self.assertEqual(result["source"], "Local")
        for value in (MY_IP, "example.org", "bad host", ""):
            self.assertEqual(self.api.fetch_data(value, offline=True)["status"], "fail")
        self.http.assert_not_called()
        self.resolve.assert_not_called()
        for value in ("localhost", "app.localhost"):
            self.assertEqual(self.api.fetch_data(value, offline=True)["query"], "127.0.0.1")
        self.resolve.assert_not_called()

    def test_special_addresses_stay_local(self):
        for target in (
            "0.0.0.0",
            "::1",
            "127.0.0.1",
            "10.0.0.1",
            "100.64.0.9",
            "224.0.0.1",
            "192.0.2.7",
            "198.51.100.255",
            "203.0.113.7",
            "2001:db8::1",
            "3fff::1",
            "fd12:34::1",
            "::ffff:192.168.1.2",
        ):
            with self.subTest(target=target):
                self.assertEqual(self.api.fetch_data(target)["source"], "Local")
        self.resolve.return_value = ["192.168.0.7", "1.1.1.1"]
        self.assertEqual(self.api.fetch_data("printer.example")["query"], "192.168.0.7")
        self.http.assert_not_called()

    def test_ipv6_public(self):
        self.http.return_value = provider_fixture("2606:4700:4700::1111")
        self.assertEqual(self.api.fetch_data("2606:4700:4700::1111")["type"], "IPv6")
        self.http.assert_called_once_with("https://ipwho.is/2606:4700:4700::1111")

    def test_cache_is_bounded_independent_and_refreshable(self):
        first = self.api.fetch_data("test.example")
        first["raw"]["city"] = "Changed"
        next_result = self.api.fetch_data("1.1.1.1")
        self.assertTrue(next_result["cached"])
        self.assertEqual(next_result["target"], "1.1.1.1")
        self.assertEqual(next_result["addresses"], ["1.1.1.1"])
        self.assertEqual(next_result["raw"]["city"], "City")
        self.assertEqual(self.http.call_count, 1)
        self.assertFalse(self.api.fetch_data("1.1.1.1", refresh=True)["cached"])
        self.now += 300
        self.assertFalse(self.api.fetch_data("1.1.1.1")["cached"])
        self.api.clear_cache()
        self.assertFalse(self.api.fetch_data("1.1.1.1")["cached"])
        self.assertEqual(self.http.call_count, 4)
        self.http.side_effect = lambda url: provider_fixture(url.split("/")[-1])
        for i in range(1, 55):
            self.api.fetch_data(f"1.1.2.{i}")
        self.assertFalse(self.api.fetch_data("1.1.2.1")["cached"])

    def test_cancellation_after_dns_skips_https(self):
        cancel = Event()
        self.resolve.side_effect = lambda _: cancel.set() or ["1.1.1.1"]
        result = self.api.fetch_data("host.example", cancel=cancel)
        self.assertEqual(result["status"], "fail")
        self.http.assert_not_called()

    def test_cancelled_response_never_cached(self):
        cancel = Event()
        self.http.side_effect = lambda _: cancel.set() or provider_fixture()
        self.assertEqual(self.api.fetch_data("1.1.1.1", cancel=cancel)["status"], "fail")
        self.assertFalse(self.api.fetch_data("1.1.1.1")["cached"])

    def test_clearing_during_request_blocks_cache_write(self):
        self.http.side_effect = lambda _: self.api.clear_cache() or provider_fixture()
        self.api.fetch_data("1.1.1.1")
        self.assertFalse(self.api.fetch_data("1.1.1.1")["cached"])
        self.assertEqual(self.http.call_count, 2)

    def test_provider_failures_are_safe(self):
        for reply in (
            {"message": "secret", "success": False},
            {"error": {"info": "secret"}},
            {"ip": "127.0.0.1"},
            {"ip": "1.0.0.1"},
            {"ip": []},
            {"ip": "invalid"},
            {},
        ):
            self.http.return_value = reply
            result = self.api.fetch_data("1.1.1.1")
            self.assertEqual(result["status"], "fail")
            self.assertNotIn("secret", str(result))
        self.resolve.side_effect = OSError("private details")
        self.assertNotIn("private", str(self.api.fetch_data("dns.example")))
        self.http.side_effect = URLError("private details")
        self.assertNotIn("private", str(self.api.fetch_data("1.1.1.1")))

    def test_partial_reply_never_fabricates_location(self):
        self.http.return_value = {"ip": "1.1.1.1", "connection": [], "timezone": "bad", "latitude": 1}
        data = self.api.fetch_data("1.1.1.1")
        self.assertEqual(data["status"], "success")
        for field in ("lat", "lon", "timezone", "country", "isp", "org", "as"):
            self.assertIsNone(data[field])

    @patch.dict("os.environ", {"IPSTACK_ACCESS_KEY": "test-key+with&characters"})
    def test_ipstack_and_credentials(self):
        self.http.return_value = {
            "ip": "1.1.1.1",
            "country_name": "Example",
            "region_name": "South",
            "region_code": "S",
            "zip": "42",
            "connection": {"isp": "Example", "asn": 64496},
            "time_zone": {"id": "UTC"},
        }
        for name, path in ((MY_IP, "check"), ("1.1.1.1", "1.1.1.1")):
            data = self.api.fetch_data(name, provider="ipstack")
            self.assertEqual(data["source"], "ipstack")
            self.assertEqual((data["timezone"], data["as"], data["regionName"]), ("UTC", "AS64496", "South"))
            self.assertNotIn("test-key", str(data))
            url = self.http.call_args.args[0]
            self.assertEqual(url, f"https://api.ipstack.com/{path}?access_key=test-key%2Bwith%26characters")
        self.http.return_value = {"ip": "1.1.1.1", "echo": "test-key+with&characters"}
        data = self.api.fetch_data(MY_IP, provider="ipstack")
        self.assertEqual(data["status"], "fail")
        self.assertNotIn("test-key", str(data))
        self.http.return_value["echo"] = "test-key%2Bwith%26characters"
        self.assertEqual(self.api.fetch_data(MY_IP, provider="ipstack")["status"], "fail")

    @patch.dict("os.environ", {"IPSTACK_ACCESS_KEY": ""})
    def test_missing_key_no_fallback(self):
        self.assertIn("IPSTACK_ACCESS_KEY", self.api.fetch_data(MY_IP, provider="ipstack")["message"])
        self.assertEqual(self.api.fetch_data(MY_IP, provider="unrecognized")["status"], "fail")
        self.http.assert_not_called()

    def test_coordinates(self):
        self.assertEqual(coordinates({"lat": 0, "lon": 0}), (0, 0))
        self.assertEqual(coordinates({"lat": "-90", "lon": "180"}), (-90, 180))
        for lat, lon in ((False, 0), (0, []), ("nan", 0), (0, "inf"), (91, -30), (0, -181), (None, 1)):
            self.assertIsNone(coordinates({"lat": lat, "lon": lon}))


class TransportTests(unittest.TestCase):
    @patch("core.api_client.build_opener")
    def test_real_parser_and_size_limit(self, opener):
        for data in (
            b"null",
            b"\xff",
            b"{",
            b"[]",
            b'{"a": NaN}',
            b" " * 131073 + b"{}",
            rb'{"city":"\ud800"}',
        ):
            opener.return_value.open.return_value = BytesIO(data)
            with self.assertRaises(LookupFailure):
                _get_json("https://test.example")
        opener.return_value.open.return_value = BytesIO(b'{"success": true}')
        self.assertTrue(_get_json("https://test.example")["success"])
        self.assertEqual(opener.return_value.open.call_args.kwargs["timeout"], 8)

    @patch("core.api_client.build_opener")
    def test_http_error_codes_do_not_expose_url(self, opener):
        for code, expected in ((429, "limit"), (403, "denied"), (401, "denied"), (502, "502")):
            opener.return_value.open.side_effect = HTTPError(
                "https://x?access_key=SECRET", code, "SECRET", {}, None
            )
            with self.assertRaisesRegex(LookupFailure, expected) as error:
                _get_json("https://x")
            self.assertNotIn("SECRET", str(error.exception))

    def test_redirect_denied(self):
        with self.assertRaises(LookupFailure):
            _NoRedirect().redirect_request()


if __name__ == "__main__":
    unittest.main()
