"""Optional Firecrawl API adapter with bounded client requests and output."""
import asyncio

from firestorm.models import ScrapeResult
from firestorm.providers.base import Provider
from firestorm.redaction import sanitized_provider_error


class FirecrawlProvider(Provider):
    name = "firecrawl"

    def __init__(
        self,
        api_key: str,
        timeout: float = 20,
        max_bytes: int = 2_000_000,
    ):
        if not api_key:
            raise ValueError("FIRECRAWL_API_KEY is required")
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        if max_bytes <= 0:
            raise ValueError("max_bytes must be greater than zero")
        self.api_key = api_key
        self.timeout = timeout
        self.max_bytes = max_bytes

    async def scrape(self, url: str) -> ScrapeResult:
        try:
            from firecrawl import FirecrawlApp
        except ImportError as exc:
            raise RuntimeError("Install FIRESTORM with the [firecrawl] extra") from exc

        try:
            app = FirecrawlApp(
                api_key=self.api_key,
                timeout=self.timeout,
                max_retries=0,
            )
            if callable(getattr(app, "scrape", None)):
                result = await asyncio.to_thread(
                    app.scrape, url, formats=["markdown"]
                )
            else:
                legacy_client = getattr(app, "v1", app)
                scrape_url = getattr(legacy_client, "scrape_url", None)
                if not callable(scrape_url):
                    raise TypeError(
                        "Installed Firecrawl SDK exposes neither scrape() nor "
                        "v1.scrape_url()"
                    )
                result = await asyncio.to_thread(
                    scrape_url, url, params={"formats": ["markdown"]}
                )
        except Exception as exc:  # noqa: BLE001 - SDK exception classes vary by provider/version.
            raise sanitized_provider_error(self.name, exc) from None

        data = (
            result
            if isinstance(result, dict)
            else result.model_dump()
            if callable(getattr(result, "model_dump", None))
            else vars(result)
        )
        markdown = data.get("markdown", "") or ""
        response_bytes = len(markdown.encode("utf-8"))
        if response_bytes > self.max_bytes:
            raise ValueError("Response exceeds configured byte limit")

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
            metadata={**metadata, "response_bytes": response_bytes},
            warnings=[
                (
                    "Firecrawl request timeout and retries are configured; the output "
                    "byte limit is checked after the remote response has been received."
                )
            ],
        )
