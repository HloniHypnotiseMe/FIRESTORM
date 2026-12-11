import pytest

from firestorm.models import ScrapeResult
from firestorm.orchestrator import Orchestrator
from firestorm.reliability import (
    CircuitOpenError,
    ProviderCircuitBreaker,
    RetryableProviderError,
    RetryPolicy,
)


class FakeProvider:
    name = "fake"

    async def scrape(self, url):
        return ScrapeResult(requested_url=url, final_url=url, provider="fake", text="ok")


@pytest.mark.asyncio
async def test_explicit_provider_routes():
    engine = Orchestrator({"fake": FakeProvider()})
    result = await engine.scrape("https://example.com", "fake")
    assert result.provider == "fake"
    assert result.text == "ok"


@pytest.mark.asyncio
async def test_unknown_provider_fails_closed():
    engine = Orchestrator({"fake": FakeProvider()})
    with pytest.raises(ValueError):
        await engine.scrape("https://example.com", "not-enabled")


@pytest.mark.asyncio
async def test_empty_registry_fails_closed():
    engine = Orchestrator({})
    with pytest.raises(RuntimeError):
        await engine.scrape("https://example.com")


@pytest.mark.asyncio
async def test_retries_only_explicitly_transient_provider_errors(monkeypatch):
    import firestorm.orchestrator as orchestrator_module

    class FlakyProvider:
        def __init__(self):
            self.calls = 0

        async def scrape(self, url):
            self.calls += 1
            if self.calls < 3:
                raise RetryableProviderError("temporary upstream failure")
            return ScrapeResult(
                requested_url=url, final_url=url, provider="flaky", text="recovered"
            )

    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(orchestrator_module.asyncio, "sleep", fake_sleep)
    provider = FlakyProvider()
    engine = Orchestrator(
        {"flaky": provider},
        retry_policy=RetryPolicy(max_retries=2, backoff_seconds=0.25),
    )

    result = await engine.scrape("https://example.com", provider="flaky")

    assert provider.calls == 3
    assert delays == [0.25, 0.5]
    assert result.text == "recovered"
    assert "2 transient retry attempt(s)" in result.warnings[-1]


@pytest.mark.asyncio
async def test_retry_limit_is_bounded(monkeypatch):
    import firestorm.orchestrator as orchestrator_module

    class AlwaysTransient:
        calls = 0

        async def scrape(self, url):
            self.calls += 1
            raise RetryableProviderError("temporary")

    async def no_wait(_delay):
        return None

    monkeypatch.setattr(orchestrator_module.asyncio, "sleep", no_wait)
    provider = AlwaysTransient()
    engine = Orchestrator(
        {"flaky": provider},
        retry_policy=RetryPolicy(max_retries=2, backoff_seconds=0.01),
    )

    with pytest.raises(RetryableProviderError):
        await engine.scrape("https://example.com", provider="flaky")

    assert provider.calls == 3


@pytest.mark.asyncio
async def test_permanent_provider_error_is_not_retried():
    class PermanentFailure:
        calls = 0

        async def scrape(self, url):
            self.calls += 1
            raise ValueError("permanent failure")

    provider = PermanentFailure()
    engine = Orchestrator(
        {"permanent": provider},
        retry_policy=RetryPolicy(max_retries=3, backoff_seconds=0.01),
    )

    with pytest.raises(ValueError, match="permanent failure"):
        await engine.scrape("https://example.com", provider="permanent")

    assert provider.calls == 1


def test_retry_policy_validates_and_caps_exponential_backoff():
    policy = RetryPolicy(
        max_retries=5, backoff_seconds=0.5, max_backoff_seconds=1.0
    )
    assert [policy.delay(i) for i in range(4)] == [0.5, 1.0, 1.0, 1.0]
    with pytest.raises(ValueError, match="max_retries"):
        RetryPolicy(max_retries=-1)



@pytest.mark.asyncio
async def test_circuit_breaker_blocks_and_recovers_after_cooldown(monkeypatch):
    import firestorm.orchestrator as orchestrator_module

    now = [0.0]
    breaker = ProviderCircuitBreaker(
        failure_threshold=1,
        recovery_timeout_seconds=10,
        clock=lambda: now[0],
    )

    class RecoveringProvider:
        calls = 0

        async def scrape(self, url):
            self.calls += 1
            if self.calls == 1:
                raise RetryableProviderError("upstream unavailable")
            return ScrapeResult(
                requested_url=url, final_url=url, provider="recovering", text="back"
            )

    monkeypatch.setattr(orchestrator_module, "validate_target", lambda *_args, **_kwargs: None)
    provider = RecoveringProvider()
    engine = Orchestrator(
        {"recovering": provider},
        retry_policy=RetryPolicy(max_retries=0),
        circuit_breaker=breaker,
    )

    with pytest.raises(RetryableProviderError):
        await engine.scrape("https://example.com", provider="recovering")
    assert breaker.status("recovering") == "open"

    with pytest.raises(CircuitOpenError):
        await engine.scrape("https://example.com", provider="recovering")
    assert provider.calls == 1

    now[0] = 10.0
    result = await engine.scrape("https://example.com", provider="recovering")

    assert result.text == "back"
    assert provider.calls == 2
    assert breaker.status("recovering") == "closed"
