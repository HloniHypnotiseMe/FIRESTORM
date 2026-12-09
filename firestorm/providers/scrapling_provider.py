"""Optional Scrapling adapter; requires the scrapling extra."""
from firestorm.models import ScrapeResult
from firestorm.providers.base import Provider


class ScraplingProvider(Provider):
    name = "scrapling"

    async def scrape(self, url: str) -> ScrapeResult:
        try:
            from scrapling.fetchers import Fetcher
        except ImportError as exc:
            raise RuntimeError("Install FIRESTORM with the [scrapling] extra") from exc
        # Fetcher is synchronous; isolate it from the event loop.
        import asyncio
        page = await asyncio.to_thread(Fetcher.get, url)
        title = getattr(page, "title", None)
        body = getattr(page, "body", b"")
        text = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else str(body)
        return ScrapeResult(
            requested_url=url, final_url=url, provider=self.name,
            status_code=getattr(page, "status", None), title=title, text=text,
            warnings=["Scrapling adapter has not yet been validated against all supported Scrapling versions."],
        )
