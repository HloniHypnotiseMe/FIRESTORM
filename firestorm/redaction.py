"""Redaction helpers for provider-controlled metadata and error messages."""
import re
from collections.abc import Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SENSITIVE_KEYS = {
    "access_token",
    "api_key",
    "apikey",
    "auth",
    "authorization",
    "client_secret",
    "cookie",
    "key",
    "password",
    "passwd",
    "refresh_token",
    "secret",
    "session",
    "sig",
    "signature",
    "token",
}
_SENSITIVE_ASSIGNMENT = re.compile(
    r"(?i)(\\b(?:access[_-]?token|api[_-]?key|apikey|authorization|client[_-]?secret|"
    r"cookie|password|passwd|refresh[_-]?token|secret|session|signature|token)\\b"
    r"\\s*[:=]\\s*)([\"']?)([^\\s,;&\"']+)"
)
_BEARER = re.compile(r"(?i)\\b(Bearer\\s+)[A-Za-z0-9._~+/-]+=*")


def redact_url_secrets(url: str) -> str:
    """Remove credentials from URL user-info and common secret query parameters."""
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        return url

    netloc = parts.netloc
    if parts.username is not None or parts.password is not None:
        if hostname is None:
            return url
        host = f"[{hostname}]" if ":" in hostname else hostname
        netloc = f"{host}:{port}" if port is not None else host

    query = [
        (key, "[REDACTED]" if key.lower().replace("-", "_") in SENSITIVE_KEYS else value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, netloc, parts.path, urlencode(query), parts.fragment))


def redact_sensitive_text(value: str) -> str:
    """Redact common inline credential assignments and bearer tokens."""
    try:
        parts = urlsplit(value)
    except ValueError:
        parts = None
    if parts is not None and parts.scheme in {"http", "https"} and parts.netloc:
        value = redact_url_secrets(value)
    value = _BEARER.sub(r"\\1[REDACTED]", value)
    return _SENSITIVE_ASSIGNMENT.sub(r"\\1\\2[REDACTED]", value)


def redact_metadata(value):
    """Recursively redact secret-bearing metadata keys and string values."""
    if isinstance(value, Mapping):
        cleaned = {}
        for key, item in value.items():
            normalized_key = str(key).lower().replace("-", "_")
            cleaned[key] = "[REDACTED]" if normalized_key in SENSITIVE_KEYS else redact_metadata(item)
        return cleaned
    if isinstance(value, list):
        return [redact_metadata(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_metadata(item) for item in value)
    if isinstance(value, str):
        return redact_sensitive_text(value)
    return value


def sanitized_provider_error(provider: str, error: Exception) -> RuntimeError:
    """Build a safe provider error without echoing raw SDK exception details."""
    detail = redact_sensitive_text(str(error))
    return RuntimeError(f"{provider} request failed: {detail}")
