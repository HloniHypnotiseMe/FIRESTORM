"""Preflight policy checks."""
from urllib.parse import urlparse


def validate_target(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only absolute HTTP(S) targets are allowed")
    if parsed.username or parsed.password:
        raise ValueError("Credentials embedded in target URLs are not allowed")
