"""Provider-neutral orchestration."""
import asyncio

from agents.policy_agent import validate_target
from firestorm.config import Settings
from firestorm.limits import HostRequestLimiter
from firestorm.registry import build_registry
from firestorm.reliability import (
    ProviderCircuitBreaker,
    RetryableProviderError,
    RetryPolicy,
)


class Orchestrator:
    def __init__(
        self,
        providers: dict,
        limiter: HostRequestLimiter | None = None,
        max_url_length: int = 2048,
        retry_policy: RetryPolicy | None = None,
        circuit_breaker: ProviderCircuitBreaker | None = None,
    ):
        self.providers = providers
        self.limiter = limiter or HostRequestLimiter()
        self.max_url_length = max_url_length
        self.retry_policy = retry_policy or RetryPolicy(max_retries=0)
        self.circuit_breaker = circuit_breaker or ProviderCircuitBreaker()

    @classmethod
    def from_settings(cls, settings: Settings):
        return cls(
            build_registry(settings),
            limiter=HostRequestLimiter(
                requests_per_minute=settings.requests_per_minute_per_host,
                max_concurrent_per_host=settings.max_concurrent_per_host,
            ),
            max_url_length=settings.max_url_length,
            retry_policy=RetryPolicy(
                max_retries=settings.max_retries,
                backoff_seconds=settings.retry_backoff_seconds,
            ),
            circuit_breaker=ProviderCircuitBreaker(
                failure_threshold=settings.provider_failure_threshold,
                recovery_timeout_seconds=settings.provider_cooldown_seconds,
            ),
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

        self.circuit_breaker.allow_request(chosen)
        try:
            for attempt in range(self.retry_policy.max_retries + 1):
                try:
                    # Each attempt consumes its own host request budget. Backoff happens
                    # outside the limiter so a sleeping retry does not occupy a slot.
                    async with self.limiter.limit(url):
                        result = await self.providers[chosen].scrape(url)
                    if attempt:
                        result.warnings.append(
                            f"Request succeeded after {attempt} transient retry attempt(s)."
                        )
                    self.circuit_breaker.record_success(chosen)
                    return result
                except RetryableProviderError:
                    if attempt >= self.retry_policy.max_retries:
                        raise
                    await asyncio.sleep(self.retry_policy.delay(attempt))
        except RetryableProviderError:
            self.circuit_breaker.record_failure(chosen)
            raise
        except asyncio.CancelledError:
            self.circuit_breaker.release_probe(chosen)
            raise
        except Exception:
            # A permanent provider response proves the provider is reachable.
            self.circuit_breaker.record_success(chosen)
            raise

