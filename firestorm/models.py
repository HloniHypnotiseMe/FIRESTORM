"""Shared normalized data contracts."""
from datetime import UTC, datetime

from pydantic import BaseModel, Field, HttpUrl, field_validator

from firestorm.redaction import redact_metadata, redact_url_secrets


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

    @field_validator("metadata", mode="before")
    @classmethod
    def redact_sensitive_metadata(cls, value):
        return redact_metadata(value)

    @field_validator("warnings", mode="before")
    @classmethod
    def redact_sensitive_warnings(cls, value):
        return redact_metadata(value)
