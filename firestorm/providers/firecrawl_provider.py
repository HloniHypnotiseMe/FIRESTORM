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
        result = await asyncio.to_thread(app.scrape_url, url, params={"formats": ["markdown"]})
        data = result if isinstance(result, dict) else result.model_dump()
        markdown = data.get("markdown", "") or ""
        metadata = data.get("metadata", {}) or {}
        return ScrapeResult(
            requested_url=url, final_url=metadata.get("sourceURL", url), provider=self.name,
            title=metadata.get("title"), text=markdown, metadata=metadata,
        )
