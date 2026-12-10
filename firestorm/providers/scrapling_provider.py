"""Optional Scrapling adapter with bounded request settings.

Scrapling's static Fetcher applies its own network timeout. Its public response
object exposes the body after download, so max_response_bytes is enforced
before text extraction but is not a streaming transport-level memory cap.
"""
import asyncio

from firestorm.models import ScrapeResult
from firestorm.providers.base import Provider
from firestorm.redaction import sanitized_provider_error


class ScraplingProvider(Provider):
    name = "scrapling"

    def __init__(self, timeout: float = 20, max_bytes: int = 2_000_000):
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        if max_bytes <= 0:
            raise ValueError("max_bytes must be greater than zero")
        self.timeout = timeout
        self.max_bytes = max_bytes

    async def scrape(self, url: str) -> ScrapeResult:
        try:
            from scrapling.fetchers import Fetcher
        except ImportError as exc:
            raise RuntimeError("Install FIRESTORM with the [scrapling] extra") from exc

        # Fetcher.get is synchronous. Its timeout is enforced by Scrapling/curl_cffi;
        # redirects are disabled so each destination must be independently validated.
        try:
            page = await asyncio.to_thread(
                Fetcher.get,
                url,
                timeout=self.timeout,
                follow_redirects=False,
                retries=0,
            )
        except Exception as exc:  # noqa: BLE001 - SDK exception classes vary by provider/version.
            raise sanitized_provider_error(self.name, exc) from None

        body = getattr(page, "body", b"")
        if isinstance(body, str):
            body = body.encode("utf-8")
        if len(body) > self.max_bytes:
            raise ValueError("Response exceeds configured byte limit")

        text = body.decode(
            getattr(page, "encoding", None) or "utf-8",
            errors="replace",
        )
        return ScrapeResult(
            requested_url=url,
            final_url=str(getattr(page, "url", None) or url),
            provider=self.name,
            status_code=getattr(page, "status", None),
            title=getattr(page, "title", None),
            text=text,
            metadata={"response_bytes": len(body)},
            warnings=[
                (
                    "Scrapling enforces its request timeout and FIRESTORM checks the "
                    "downloaded body size; the size check occurs after download."
                )
            ],
        )
