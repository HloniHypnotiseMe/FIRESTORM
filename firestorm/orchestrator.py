"""Provider-neutral orchestration."""
import asyncio
import sqlite3
import time
import warnings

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
        health_store=None,
    ):
        self.providers = providers
        self.limiter = limiter or HostRequestLimiter()
        self.max_url_length = max_url_length
        self.retry_policy = retry_policy or RetryPolicy(max_retries=0)
        self.circuit_breaker = circuit_breaker or ProviderCircuitBreaker()
        self.health_store = health_store

    @classmethod
    def from_settings(cls, settings: Settings, health_store=None):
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
            health_store=health_store,
        )

    def available_providers(self) -> list[str]:
        return sorted(self.providers)

    def _record_health(
        self,
        provider: str,
        *,
        outcome: str,
        attempts: int,
        transient_failures: int,
        started_at: float,
        error: Exception | None = None,
    ) -> None:
        """Persist telemetry best-effort; observability must not break scraping."""
        if self.health_store is None:
            return
        try:
            self.health_store.record_request(
                provider,
                outcome=outcome,
                attempts=attempts,
                transient_failures=transient_failures,
                duration_ms=(time.perf_counter() - started_at) * 1000,
                error=str(error) if error is not None else None,
            )
        except sqlite3.Error:
            warnings.warn(
                "Provider health telemetry could not be persisted",
                RuntimeWarning,
                stacklevel=2,
            )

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
        started_at = time.perf_counter()
        attempts = 0
        transient_failures = 0
        try:
            for attempt in range(self.retry_policy.max_retries + 1):
                try:
                    # Each attempt consumes its own host request budget. Backoff happens
                    # outside the limiter so a sleeping retry does not occupy a slot.
                    async with self.limiter.limit(url):
                        attempts += 1
                        result = await self.providers[chosen].scrape(url)
                    if attempt:
                        result.warnings.append(
                            f"Request succeeded after {attempt} transient retry attempt(s)."
                        )
                    self.circuit_breaker.record_success(chosen)
                    self._record_health(
                        chosen,
                        outcome="success",
                        attempts=attempts,
                        transient_failures=transient_failures,
                        started_at=started_at,
                    )
                    return result
                except RetryableProviderError:
                    transient_failures += 1
                    if attempt >= self.retry_policy.max_retries:
                        raise
                    await asyncio.sleep(self.retry_policy.delay(attempt))
        except RetryableProviderError as exc:
            self.circuit_breaker.record_failure(chosen)
            self._record_health(
                chosen,
                outcome="failure",
                attempts=attempts,
                transient_failures=transient_failures,
                started_at=started_at,
                error=exc,
            )
            raise
        except asyncio.CancelledError:
            self.circuit_breaker.release_probe(chosen)
            self._record_health(
                chosen,
                outcome="cancelled",
                attempts=attempts,
                transient_failures=transient_failures,
                started_at=started_at,
            )
            raise
        except Exception as exc:
            # A permanent provider response proves reachability, but is still a failed request.
            self.circuit_breaker.record_success(chosen)
            self._record_health(
                chosen,
                outcome="failure",
                attempts=attempts,
                transient_failures=transient_failures,
                started_at=started_at,
                error=exc,
            )
            raise
