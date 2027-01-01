"""Input validation, local-only address classification and CIDR arithmetic."""

import re
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_interface, ip_network
from urllib.parse import urlsplit

MY_IP = "My public IP"
Address = IPv4Address | IPv6Address
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
INVALID_TARGET = "Enter one IPv4 address, IPv6 address or domain name."


def as_ip(value: str) -> Address | None:
    try:
        return ip_address(value)
    except ValueError:
        return None


def normalize_target(value: str) -> str:
    """Extract only the host from a pasted web URL. Never retain its path or query."""
    value = value.strip()
    if not value or len(value) > 4096 or any(ord(c) < 32 or c == "\\" for c in value):
        raise ValueError(INVALID_TARGET)
    if "://" in value:
        try:
            url = urlsplit(value)
            if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
                raise ValueError
            _ = url.port  # Force validation of the optional port.
            value = url.hostname
        except ValueError:
            raise ValueError("Paste an HTTP or HTTPS URL without credentials.") from None
    if value.startswith("[") and value.endswith("]") and ":" in value:
        value = value[1:-1]
    if "%" in value or any(c.isspace() for c in value):
        raise ValueError(INVALID_TARGET)
    address = as_ip(value)
    if address is not None:
        return str(address)
    try:
        host = value.removesuffix(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ValueError(INVALID_TARGET) from None
    labels = host.split(".")
    if (
        len(host) > 253
        or not all(LABEL.fullmatch(part) for part in labels)
        or labels[-1].isdigit()
        or all(re.fullmatch("0x[0-9a-f]+|[0-9]+", part) for part in labels)
    ):
        raise ValueError(INVALID_TARGET)
    return host


# Conservative exclusions in addition to ipaddress.is_global, which differs
# between Python releases. Order matters for prefixes contained in larger ones.
_SPECIAL = tuple(
    (ip_network(prefix), name)
    for prefix, name in (
        ("0.0.0.0/32", "Unspecified"),
        ("0.0.0.0/8", "This network"),
        ("10.0.0.0/8", "Private"),
        ("100.64.0.0/10", "Shared (CGNAT)"),
        ("127.0.0.0/8", "Loopback"),
        ("169.254.0.0/16", "Link-local"),
        ("172.16.0.0/12", "Private"),
        ("192.0.2.0/24", "Documentation"),
        ("192.88.99.0/24", "Transition"),
        ("192.168.0.0/16", "Private"),
        ("198.18.0.0/15", "Benchmarking"),
        ("198.51.100.0/24", "Documentation"),
        ("203.0.113.0/24", "Documentation"),
        ("224.0.0.0/4", "Multicast"),
        ("255.255.255.255/32", "Limited broadcast"),
        ("240.0.0.0/4", "Reserved"),
        ("::/128", "Unspecified"),
        ("::1/128", "Loopback"),
        ("::ffff:0:0/96", "IPv4-mapped"),
        ("64:ff9b::/96", "Translation"),
        ("64:ff9b:1::/48", "Translation"),
        ("100::/64", "Discard-only"),
        ("2001:db8::/32", "Documentation"),
        ("3fff::/20", "Documentation"),
        ("2001:2::/48", "Benchmarking"),
        ("2002::/16", "Transition"),
        ("fc00::/7", "Unique local"),
        ("fe80::/10", "Link-local"),
        ("ff00::/8", "Multicast"),
    )
)


def classify(ip: Address) -> tuple[str, str | None]:
    """Return the scope and the matching special-purpose prefix, when known."""
    for network, label in _SPECIAL:
        if ip in network:
            return label, str(network)
    if ip.version == 4 and ip in ip_network("192.0.0.0/24") and str(ip) not in ("192.0.0.9", "192.0.0.10"):
        return "Protocol assignment", "192.0.0.0/24"
    if ip.version == 6 and ip not in ip_network("2000::/3"):
        return "Reserved", None
    return ("Public" if ip.is_global else "Special use"), None


def address_info(ip: Address) -> dict:
    scope, block = classify(ip)
    return {
        "query": str(ip),
        "type": f"IPv{ip.version}",
        "scope": scope,
        "block": block,
        "expanded": ip.exploded,
        "reverse": ip.reverse_pointer,
    }


def subnet_info(value: str, candidate: str = "") -> dict:
    """Calculate boundaries without iterating through (possibly 2**128) hosts."""
    value = value.strip()
    try:
        if (
            "%" in value
            or "/" not in value
            or not value.split("/", 1)[1].isascii()
            or not value.split("/", 1)[1].isdigit()
        ):
            raise ValueError
        interface = ip_interface(value)
    except ValueError:
        raise ValueError("Use CIDR notation such as 192.168.1.42/24 or 2001:db8::1/64.") from None
    net = interface.network
    first, last = net.network_address, net.broadcast_address
    # Match ipaddress.hosts(), including point-to-point and single-address networks.
    if net.num_addresses > 2:
        first += 1
        if net.version == 4:
            last -= 1
    result = {
        "ip": str(interface.ip),
        "network": str(net),
        "type": f"IPv{net.version}",
        "prefix": net.prefixlen,
        "hostBits": net.max_prefixlen - net.prefixlen,
        "netmask": str(net.netmask),
        "wildcard": str(net.hostmask),
        "first": str(first),
        "last": str(last),
        "broadcast": str(net.broadcast_address) if net.version == 4 and net.num_addresses > 2 else None,
        "addresses": net.num_addresses,
        "hosts": int(last) - int(first) + 1,
    }
    if candidate.strip():
        check = as_ip(candidate.strip())
        if check is None or check.version != net.version or "%" in candidate:
            raise ValueError(f"Use an IPv{net.version} address to test membership.")
        result.update(candidate=str(check), contains=check in net)
    return result
