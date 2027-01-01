import subprocess
import unittest
from ipaddress import ip_address, ip_network
from types import SimpleNamespace
from unittest.mock import patch

from core.address import as_ip, classify, normalize_target, subnet_info
from core.network_utils import NetworkUtils, resolve


class TargetTests(unittest.TestCase):
    def test_domains_and_pasted_urls(self):
        for value, expected in (
            (" Example.COM. ", "example.com"),
            ("bücher.Example", "xn--bcher-kva.example"),
            ("https://Example.org:443/secret?q=private#sensitive", "example.org"),
            ("2001:0DB8::0001", "2001:db8::1"),
            ("[::1]", "::1"),
            ("https://[::1]:8000/", "::1"),
            ("localhost", "localhost"),
        ):
            with self.subTest(value=value):
                self.assertEqual(normalize_target(value), expected)

    def test_invalid_or_ambiguous_hosts(self):
        for bad in (
            "",
            " ",
            "bad host",
            "-n",
            "127.1",
            "127.0.0.01",
            "16909060",
            "0x7f000001",
            "1.2.3.999",
            "https://me:password@site.tld",
            "https://",
            "file:///tmp/local",
            "http://site.org:99999",
            "a..b",
            "1.1.1.1/32",
            "site.tld:443",
            "a_underscore.com",
            "a." * 150,
            "a" * 64 + ".com",
            "1.2.3.4 && whoami",
            "fe80::1%en0",
            "a\nb.com",
            r"example.org\path",
            "foo?token=private",
            "site.org/path",
            "0x7f.0.0.1",
        ):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                normalize_target(bad)
        self.assertIsNone(as_ip("a.com"))

    def test_scopes(self):
        cases = {
            "10.0.0.1": "Private",
            "172.31.255.255": "Private",
            "192.168.1.1": "Private",
            "100.64.0.0": "Shared (CGNAT)",
            "127.0.0.1": "Loopback",
            "169.254.1.1": "Link-local",
            "0.0.0.0": "Unspecified",
            "255.255.255.255": "Limited broadcast",
            "203.0.113.2": "Documentation",
            "198.18.0.1": "Benchmarking",
            "224.0.0.1": "Multicast",
            "192.0.0.8": "Protocol assignment",
            "192.0.0.9": "Public",
            "1.1.1.1": "Public",
            "::": "Unspecified",
            "::1": "Loopback",
            "fe80::1": "Link-local",
            "fd00::": "Unique local",
            "ff02::1": "Multicast",
            "3fff::5": "Documentation",
            "::ffff:192.168.1.2": "IPv4-mapped",
            "2001:db8::": "Documentation",
            "2606:4700:4700::1111": "Public",
        }
        for address, expected in cases.items():
            with self.subTest(address=address):
                scope, network = classify(ip_address(address))
                self.assertEqual(scope, expected)
                if network:
                    self.assertIn(ip_address(address), ip_network(network))


class NetworkMathTests(unittest.TestCase):
    def test_membership_and_prefix(self):
        result = subnet_info("192.168.30.70/26", "192.168.30.127")
        self.assertEqual(result["network"], "192.168.30.64/26")
        self.assertEqual(result["first"], "192.168.30.65")
        self.assertEqual(result["last"], "192.168.30.126")
        self.assertEqual(result["netmask"], "255.255.255.192")
        self.assertEqual(result["wildcard"], "0.0.0.63")
        self.assertEqual(result["broadcast"], "192.168.30.127")
        self.assertTrue(result["contains"])
        self.assertFalse(subnet_info("192.168.30.70/26", "192.168.30.128")["contains"])

    def test_special_prefixes_and_huge_ranges(self):
        for cidr, count in (
            ("192.0.2.1/31", 2),
            ("192.0.2.1/32", 1),
            ("::1/127", 2),
            ("::1/128", 1),
            ("::1/0", 2**128 - 1),
            ("2001:db8::1/64", 2**64 - 1),
        ):
            with self.subTest(cidr=cidr):
                data = subnet_info(cidr)
                self.assertIsNone(data["broadcast"])
                self.assertEqual(data["hosts"], count)
        self.assertEqual(subnet_info("0.0.0.0/0")["addresses"], 2**32)

    def test_small_ranges_match_standard_library(self):
        for ip, size in (("10.20.30.40", 32), ("::f0", 128)):
            for prefix in range(size - 8, size + 1):
                result = subnet_info(f"{ip}/{prefix}")
                hosts = list(ip_network(result["network"]).hosts())
                self.assertEqual(result["hosts"], len(hosts))
                self.assertEqual(result["first"], str(hosts[0]))
                self.assertEqual(result["last"], str(hosts[-1]))

    def test_invalid(self):
        for bad in ("", "::1", "10.0.0.1/33", "::/129", "192.0.2.1/a", "fe80::1%2/64", "a/b/c"):
            with self.subTest(cidr=bad), self.assertRaises(ValueError):
                subnet_info(bad)
        with self.assertRaises(ValueError):
            subnet_info("::1/64", "127.0.0.1")


class NetworkTests(unittest.TestCase):
    @patch("core.network_utils.socket.getaddrinfo")
    def test_records_and_order(self, lookup):
        lookup.return_value = [(0, 0, 0, "", (a, 0)) for a in ("::1", "127.0.0.1", "::1")]
        self.assertEqual(resolve("name.example"), ["::1", "127.0.0.1"])
        self.assertEqual(NetworkUtils.get_dns_records("name.example"), {"A": ["127.0.0.1"], "AAAA": ["::1"]})

    @patch("core.network_utils.socket.gethostbyaddr")
    def test_reverse(self, lookup):
        lookup.return_value = ("local.test", ["alias", "alias"], ["127.0.0.1"])
        self.assertEqual(NetworkUtils.get_dns_records("127.0.0.1"), {"PTR": ["local.test", "alias"]})

    @patch("core.network_utils.subprocess.run")
    def test_echo_results(self, run):
        for text, expected in (
            (b"time<1ms", 0),
            (b"time=23.7 ms", 23.7),
            (b"Zeit=4,2ms", 4.2),
            (b"Destination host unreachable", None),
        ):
            run.return_value = SimpleNamespace(returncode=0, stdout=text)
            self.assertEqual(NetworkUtils.ping_host("https://example.org/path"), expected)
            self.assertEqual(run.call_args.args[0][-1], "example.org")
            self.assertFalse(run.call_args.kwargs.get("shell", False))
            self.assertEqual(run.call_args.kwargs["timeout"], 5)
        run.side_effect = subprocess.TimeoutExpired("ping", 5)
        self.assertIsNone(NetworkUtils.ping_host("localhost"))

    @patch("core.network_utils.subprocess.run")
    def test_options_never_passed_as_hosts(self, run):
        for invalid in ("-t", "--help", "192.0.2.1 -n 900", "a;shutdown"):
            with self.assertRaises(ValueError):
                NetworkUtils.ping_host(invalid)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
