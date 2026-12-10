"""Optional Firecrawl API adapter."""
from firestorm.models import ScrapeResult
from firestorm.providers.base import Provider


class FirecrawlProvider(Provider):
    name = "firecrawl"

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("FIRECRAWL_API_KEY is required")
        self.api_key = api_key

    async def scrape(self, url: str) -> ScrapeResult:
        try:
            from firecrawl import FirecrawlApp
        except ImportError as exc:
            raise RuntimeError("Install FIRESTORM with the [firecrawl] extra") from exc
        import asyncio

        app = FirecrawlApp(api_key=self.api_key)
        result = await asyncio.to_thread(
            app.scrape_url, url, params={"formats": ["markdown"]}
        )
        data = result if isinstance(result, dict) else result.model_dump()
        markdown = data.get("markdown", "") or ""
        metadata = data.get("metadata", {}) or {}
        raw_status = (
            metadata.get("statusCode")
            or metadata.get("status_code")
            or data.get("statusCode")
            or data.get("status_code")
        )
        try:
            status_code = int(raw_status) if raw_status is not None else None
        except (TypeError, ValueError):
            status_code = None

        return ScrapeResult(
            requested_url=url,
            final_url=metadata.get("sourceURL", url),
            provider=self.name,
            status_code=status_code,
            title=metadata.get("title"),
            text=markdown,
            metadata=metadata,
        )
