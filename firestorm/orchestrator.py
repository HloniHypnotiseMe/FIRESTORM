"""Provider-neutral orchestration."""
from agents.policy_agent import validate_target
from firestorm.config import Settings
from firestorm.registry import build_registry


class Orchestrator:
    def __init__(self, providers: dict):
        self.providers = providers

    @classmethod
    def from_settings(cls, settings: Settings):
        return cls(build_registry(settings))

    def available_providers(self) -> list[str]:
        return sorted(self.providers)

    async def scrape(self, url: str, provider: str | None = None):
        # Apply policy before routing so managed providers receive the same preflight checks.
        validate_target(url)
        if not self.providers:
            raise RuntimeError("No provider enabled. Enable HTTPX or configure an optional provider.")
        chosen = provider or ("firecrawl" if "firecrawl" in self.providers else
                              "apify" if "apify" in self.providers else
                              "scrapling" if "scrapling" in self.providers else "httpx")
        if chosen not in self.providers:
            raise ValueError(
                f"Provider '{chosen}' is not enabled. Available: {', '.join(self.available_providers())}"
            )
        return await self.providers[chosen].scrape(url)
