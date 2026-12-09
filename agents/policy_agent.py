"""Preflight policy checks shared by every provider."""
import ipaddress
from urllib.parse import urlparse


def validate_target(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only absolute HTTP(S) targets are allowed")
    if parsed.username or parsed.password:
        raise ValueError("Credentials embedded in target URLs are not allowed")

    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local and internal hostnames are not allowed")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise ValueError("Non-public IP targets are not allowed")
