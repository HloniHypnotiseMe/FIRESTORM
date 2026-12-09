"""Shared normalized data contracts."""
from datetime import datetime, timezone
from pydantic import BaseModel, Field, HttpUrl


class ScrapeRequest(BaseModel):
    url: HttpUrl
    provider: str | None = None


class ScrapeResult(BaseModel):
    requested_url: str
    final_url: str
    provider: str
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status_code: int | None = None
    title: str | None = None
    text: str = ""
    metadata: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
