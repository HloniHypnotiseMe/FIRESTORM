"""Preflight policy checks shared by every provider."""
import ipaddress
import socket
from urllib.parse import urlparse


def validate_target(url: str, max_url_length: int = 2048) -> None:
    """Reject malformed, credentialed, local, and non-public HTTP(S) targets.

    DNS answers are checked before handing the URL to any provider. This is a
    preflight control, not connection pinning: remote providers may resolve the
    hostname independently, so deployments must still apply network egress
    controls and redirect validation at the provider boundary.
    """
    if not isinstance(url, str) or not url:
        raise ValueError("Target URL must be a non-empty string")
    if len(url) > max_url_length:
        raise ValueError(f"Target URL exceeds configured limit of {max_url_length} characters")

    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Target URL contains an invalid port or authority") from exc

    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only absolute HTTP(S) targets are allowed")
    if parsed.username or parsed.password:
        raise ValueError("Credentials embedded in target URLs are not allowed")

    host = parsed.hostname.rstrip(".").lower()
    if not host or host == "localhost" or host.endswith(
        (".localhost", ".local", ".internal", ".test", ".invalid")
    ):
        raise ValueError("Local and reserved hostnames are not allowed")

    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if not literal_ip.is_global or literal_ip.is_multicast:
            raise ValueError("Non-public IP targets are not allowed")
        return

    try:
        addresses = socket.getaddrinfo(
            host,
            port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except (socket.gaierror, OSError) as exc:
        raise ValueError(f"Target hostname could not be resolved: {host}") from exc

    if not addresses:
        raise ValueError(f"Target hostname returned no addresses: {host}")

    for address_info in addresses:
        address = address_info[4][0].split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise ValueError("DNS returned an invalid IP address") from exc
        if not ip.is_global or ip.is_multicast:
            raise ValueError("Target hostname resolves to a non-public IP address")
