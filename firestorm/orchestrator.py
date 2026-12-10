"""Provider-neutral orchestration."""
from agents.policy_agent import validate_target
from firestorm.config import Settings
from firestorm.limits import HostRequestLimiter
from firestorm.registry import build_registry


class Orchestrator:
    def __init__(
        self,
        providers: dict,
        limiter: HostRequestLimiter | None = None,
        max_url_length: int = 2048,
    ):
        self.providers = providers
        self.limiter = limiter or HostRequestLimiter()
        self.max_url_length = max_url_length

    @classmethod
    def from_settings(cls, settings: Settings):
        return cls(
            build_registry(settings),
            limiter=HostRequestLimiter(
                requests_per_minute=settings.requests_per_minute_per_host,
                max_concurrent_per_host=settings.max_concurrent_per_host,
            ),
            max_url_length=settings.max_url_length,
        )

    def available_providers(self) -> list[str]:
        return sorted(self.providers)

    async def scrape(self, url: str, provider: str | None = None):
        validate_target(url, max_url_length=self.max_url_length)
        if not self.providers:
            raise RuntimeError("No provider enabled. Enable HTTPX or configure an optional provider.")
        chosen = provider or ("firecrawl" if "firecrawl" in self.providers else
                              "apify" if "apify" in self.providers else
                              "scrapling" if "scrapling" in self.providers else "httpx")
        if chosen not in self.providers:
            raise ValueError(
                f"Provider '{chosen}' is not enabled. Available: {', '.join(self.available_providers())}"
            )
        async with self.limiter.limit(url):
            return await self.providers[chosen].scrape(url)
