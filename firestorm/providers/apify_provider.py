"""Optional Apify adapter with bounded Actor and API request settings."""
import asyncio
import inspect
from datetime import timedelta

from firestorm.models import ScrapeResult
from firestorm.providers.base import Provider
from firestorm.redaction import sanitized_provider_error


def _supported_kwargs(function, candidates: dict) -> dict:
    """Pass only keyword arguments supported by the installed Apify SDK version."""
    try:
        parameters = inspect.signature(function).parameters
    except (TypeError, ValueError):
        return {}
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
        return candidates
    return {key: value for key, value in candidates.items() if key in parameters}


class ApifyProvider(Provider):
    name = "apify"
    actor_id = "apify/website-content-crawler"

    def __init__(
        self,
        token: str,
        timeout: float = 20,
        max_bytes: int = 2_000_000,
    ):
        if not token:
            raise ValueError("APIFY_API_TOKEN is required")
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        if max_bytes <= 0:
            raise ValueError("max_bytes must be greater than zero")
        self.token = token
        self.timeout = timeout
        self.max_bytes = max_bytes

    async def scrape(self, url: str) -> ScrapeResult:
        try:
            from apify_client import ApifyClient
        except ImportError as exc:
            raise RuntimeError("Install FIRESTORM with the [apify] extra") from exc

        try:
            client_options = _supported_kwargs(
                ApifyClient,
                {
                    "max_retries": 0,
                    "timeout_secs": self.timeout,
                    "timeout_long": timedelta(seconds=self.timeout),
                    "timeout_medium": timedelta(seconds=self.timeout),
                    "timeout_short": timedelta(seconds=self.timeout),
                    "timeout_max": timedelta(seconds=self.timeout),
                },
            )
            # Older SDKs use timeout_secs; newer SDKs expose tiered timeout settings.
            if "timeout_secs" in client_options:
                for key in ("timeout_long", "timeout_medium", "timeout_short", "timeout_max"):
                    client_options.pop(key, None)
            else:
                client_options.pop("timeout_secs", None)
            client = ApifyClient(self.token, **client_options)

            run_input = {
                "startUrls": [{"url": url}],
                "maxCrawlPages": 1,
                "crawlerType": "playwright:firefox",
                "maxConcurrency": 1,
            }
            actor = client.actor(self.actor_id)
            call_options = _supported_kwargs(
                actor.call,
                {
                    "timeout_secs": max(1, int(self.timeout)),
                    "run_timeout": timedelta(seconds=self.timeout),
                },
            )
            run = await asyncio.to_thread(
                actor.call,
                run_input=run_input,
                **call_options,
            )

            # Recent Apify SDK versions return a Pydantic Run model rather than a dict.
            if isinstance(run, dict):
                run_data = run
            elif hasattr(run, "model_dump"):
                run_data = run.model_dump(by_alias=True)
            else:
                run_data = vars(run)

            dataset_id = run_data.get("defaultDatasetId") or run_data.get("default_dataset_id")
            if not dataset_id:
                raise RuntimeError(
                    "Apify Actor completed without a default dataset ID. "
                    f"Run status: {run_data.get('status', 'unknown')}"
                )

            dataset = client.dataset(dataset_id)
            list_options = _supported_kwargs(
                dataset.list_items,
                {"timeout": timedelta(seconds=self.timeout)},
            )
            items = await asyncio.to_thread(
                dataset.list_items,
                limit=1,
                **list_options,
            )
        except Exception as exc:  # noqa: BLE001 - SDK exception classes vary by provider/version.
            raise sanitized_provider_error(self.name, exc) from None

        item = (items.items or [{}])[0]
        text = item.get("text") or item.get("markdown") or item.get("html") or ""
        response_bytes = len(text.encode("utf-8"))
        if response_bytes > self.max_bytes:
            raise ValueError("Response exceeds configured byte limit")

        item_metadata = item.get("metadata") or {}
        raw_status = (
            item.get("statusCode")
            or item.get("status_code")
            or item_metadata.get("statusCode")
            or item_metadata.get("status_code")
        )
        try:
            status_code = int(raw_status) if raw_status is not None else None
        except (TypeError, ValueError):
            status_code = None

        return ScrapeResult(
            requested_url=url,
            final_url=item.get("url", url),
            provider=self.name,
            status_code=status_code,
            title=item.get("title"),
            text=text,
            metadata={
                "actor_id": self.actor_id,
                "dataset_id": dataset_id,
                "response_bytes": response_bytes,
            },
            warnings=[
                (
                    "Apify Actor and API timeouts are configured; the output byte limit "
                    "is checked after the dataset item has been received."
                )
            ],
        )
