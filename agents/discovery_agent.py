"""Provider discovery metadata; does not initiate network collection."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderCandidate:
    name: str
    mode: str
    requires_credentials: bool
    notes: str


class DiscoveryAgent:
    def candidates(self):
        return [
            ProviderCandidate("httpx", "self-hosted", False, "Baseline public-page fetcher"),
            ProviderCandidate("scrapling", "self-hosted", False, "Optional extraction adapter"),
            ProviderCandidate("firecrawl", "managed-api", True, "Managed crawl and extraction API"),
            ProviderCandidate("apify", "managed-api", True, "Actor execution and dataset retrieval"),
        ]
