"""Single-target diagnostics using the system resolver and ping utility."""

import os
import re
import socket
import subprocess
import sys

from .address import as_ip, normalize_target


def resolve(host: str) -> list[str]:
    """Preserve resolver preference and remove duplicate address records."""
    records = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(record[4][0] for record in records))
    if not addresses:
        raise OSError("No addresses returned")
    return addresses


class NetworkUtils:
    @staticmethod
    def get_dns_records(domain: str) -> dict[str, list[str]]:
        host = normalize_target(domain)
        if as_ip(host) is not None:
            try:
                name, aliases, _ = socket.gethostbyaddr(host)
            except socket.herror:
                return {"PTR": []}
            return {"PTR": list(dict.fromkeys([name, *aliases]))}
        addresses = resolve(host)
        return {"A": [ip for ip in addresses if ":" not in ip], "AAAA": [ip for ip in addresses if ":" in ip]}

    @staticmethod
    def ping_host(host: str) -> float | None:
        """One echo request. A missing time is never inferred from process duration."""
        target = normalize_target(host)
        windows = sys.platform == "win32"
        if windows:
            binary = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "PING.EXE")
            args = [binary, "-n", "1", "-w", "2500", target]
        else:
            binary = "ping6" if sys.platform == "darwin" and ":" in target else "ping"
            args = [binary, "-c", "1", target]
        try:
            process = subprocess.run(
                args,
                capture_output=True,
                timeout=5,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                env={**os.environ, "LC_ALL": "C"},
            )
        except subprocess.TimeoutExpired:
            return None
        if process.returncode:
            return None
        # Works with localized Windows labels, decimal commas and time<1ms.
        match = re.search(rb"([=<])\s*(\d+(?:[.,]\d+)?)\s*ms\b", process.stdout, re.I)
        if not match:
            return None
        if match[1] == b"<":
            return 0.0
        return float(match[2].replace(b",", b"."))
