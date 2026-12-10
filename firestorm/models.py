"""Shared normalized data contracts."""
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, Field, HttpUrl, field_validator


_SENSITIVE_QUERY_KEYS = {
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


def redact_url_secrets(url: str) -> str:
    """Remove common credential values from URLs before they enter result records."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if not parts.query:
        return url

    query = [
        (key, "[REDACTED]" if key.lower().replace("-", "_") in _SENSITIVE_QUERY_KEYS else value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


class ScrapeRequest(BaseModel):
    url: HttpUrl
    provider: str | None = None


class ScrapeResult(BaseModel):
    requested_url: str
    final_url: str
    provider: str
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status_code: int | None = None
    title: str | None = None
    text: str = ""
    metadata: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)

    @field_validator("requested_url", "final_url", mode="before")
    @classmethod
    def redact_sensitive_url_values(cls, value):
        if isinstance(value, str):
            return redact_url_secrets(value)
        return value
