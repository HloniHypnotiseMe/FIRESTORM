"""Redaction helpers for provider-controlled metadata and error messages."""
import re
from collections.abc import Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SENSITIVE_KEYS = {
    "access_token", "api_key", "apikey", "auth", "authorization",
    "client_secret", "cookie", "key", "password", "passwd",
    "refresh_token", "secret", "session", "sig", "signature", "token",
}
_SENSITIVE_ASSIGNMENT = re.compile(
    r"(?i)(\b(?:access[_-]?token|api[_-]?key|apikey|auth|authorization|client[_-]?secret|"
    r"cookie|key|password|passwd|refresh[_-]?token|secret|session|sig|signature|token)\b"
    r"\s*[:=]\s*)([\"']?)([^\s,;&\"']+)"
)
_BEARER = re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._~+/-]+=*")
_BASIC = re.compile(r"(?i)\b(Basic\s+)[A-Za-z0-9+/]+=*")
_URL = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def _normalized_key(key: object) -> str:
    value = re.sub(r"([a-z0-9])([A-Z])", r"\\1_\\2", str(key))
    value = re.sub(r"[-\\s]+", "_", value.lower())
    return re.sub(r"_+", "_", value).strip("_")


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
        (key, "[REDACTED]" if _normalized_key(key) in SENSITIVE_KEYS else value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, netloc, parts.path, urlencode(query), parts.fragment))


def redact_sensitive_text(value: str) -> str:
    """Redact URLs, common inline credential assignments, and auth tokens."""
    value = _URL.sub(lambda match: redact_url_secrets(match.group(0)), value)
    value = _BEARER.sub(r"\1[REDACTED]", value)
    value = _BASIC.sub(r"\1[REDACTED]", value)
    return _SENSITIVE_ASSIGNMENT.sub(r"\1\2[REDACTED]", value)


def redact_metadata(value):
    """Recursively redact secret-bearing metadata keys and string values."""
    if isinstance(value, Mapping):
        cleaned = {}
        for key, item in value.items():
            normalized_key = _normalized_key(key)
            is_header_secret = normalized_key.startswith("x_") and (
                normalized_key[2:] in SENSITIVE_KEYS
            )
            cleaned[key] = (
                "[REDACTED]"
                if normalized_key in SENSITIVE_KEYS or is_header_secret
                else redact_metadata(item)
            )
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
