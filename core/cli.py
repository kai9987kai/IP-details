"""Use the same lookup and calculation engine without opening Tk or a database."""

import argparse
import sys

from . import VERSION
from .address import MY_IP, subnet_info
from .api_client import PROVIDERS, IPAPIClient
from .html_report import render_html
from .reports import report, to_csv, to_json


def main(argv=None):
    parser = argparse.ArgumentParser(description="IP Details desktop and command-line utilities")
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="action", required=True)
    lookup = sub.add_parser("lookup", help="Look up a single address or domain")
    target = lookup.add_mutually_exclusive_group(required=True)
    target.add_argument("target", nargs="?")
    target.add_argument("--me", action="store_true", help="Request this connection's public IP")
    lookup.add_argument("--offline", action="store_true", help="Numeric addresses or localhost only")
    lookup.add_argument("--provider", choices=PROVIDERS, default=PROVIDERS[0])
    lookup.add_argument("--redacted", action="store_true", help="Omit identifiers and precise location")
    subnet = sub.add_parser("subnet", help="Calculate CIDR boundaries locally")
    subnet.add_argument("network", help="An IP address with prefix length")
    subnet.add_argument("--contains", default="", metavar="IP")
    lookup.add_argument("--format", choices=("json", "csv", "html"), default="json")
    subnet.add_argument("--format", choices=("json", "csv"), default="json")
    args = parser.parse_args(argv)
    if args.action == "lookup":
        data = IPAPIClient().fetch_data(
            MY_IP if args.me else args.target, offline=args.offline, provider=args.provider
        )
        if data["status"] != "success":
            print(data["message"], file=sys.stderr)
            return 1
        result = report(data, redacted=args.redacted)
    else:
        try:
            result = subnet_info(args.network, args.contains)
        except ValueError as error:
            parser.error(str(error))
    if args.format == "html":
        text = render_html(result, redacted=args.redacted)
    else:
        text = to_csv([result]) if args.format == "csv" else to_json(result)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="")
    sys.stdout.write(text)
    return 0
