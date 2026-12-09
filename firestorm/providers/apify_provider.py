"""Optional Apify adapter using the Website Content Crawler actor."""
from firestorm.models import ScrapeResult
from firestorm.providers.base import Provider


class ApifyProvider(Provider):
    name = "apify"
    actor_id = "apify/website-content-crawler"

    def __init__(self, token: str):
        if not token:
            raise ValueError("APIFY_API_TOKEN is required")
        self.token = token

    async def scrape(self, url: str) -> ScrapeResult:
        try:
            from apify_client import ApifyClient
        except ImportError as exc:
            raise RuntimeError("Install FIRESTORM with the [apify] extra") from exc
        import asyncio
        client = ApifyClient(self.token)
        run_input = {
            "startUrls": [{"url": url}],
            "maxCrawlPages": 1,
            "crawlerType": "playwright:firefox",
            "maxConcurrency": 1,
        }
        run = await asyncio.to_thread(client.actor(self.actor_id).call, run_input=run_input)
        dataset_id = run.get("defaultDatasetId")
        items = await asyncio.to_thread(client.dataset(dataset_id).list_items, limit=1)
        item = (items.items or [{}])[0]
        text = item.get("text") or item.get("markdown") or item.get("html") or ""
        return ScrapeResult(
            requested_url=url, final_url=item.get("url", url), provider=self.name,
            title=item.get("title"), text=text,
            metadata={"actor_id": self.actor_id, "dataset_id": dataset_id},
        )
