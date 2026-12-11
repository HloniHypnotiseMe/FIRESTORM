from concurrent.futures import ThreadPoolExecutor

import pytest

from firestorm.models import ScrapeResult
from firestorm.orchestrator import Orchestrator
from firestorm.provider_health import ProviderHealthStore
from firestorm.reliability import RetryPolicy, RetryableProviderError


def test_provider_metrics_persist_across_store_restarts(tmp_path):
    database = tmp_path / "firestorm.sqlite3"
    store = ProviderHealthStore(database)
    store.record_request(
        "httpx",
        outcome="success",
        attempts=3,
        transient_failures=2,
        duration_ms=125.5,
    )

    reopened = ProviderHealthStore(database)
    record = reopened.get_health("httpx")

    assert record is not None
    assert record.total_requests == 1
    assert record.successes == 1
    assert record.failures == 0
    assert record.transient_failures == 2
    assert record.total_attempts == 3
    assert record.total_retries == 2
    assert record.total_duration_ms == pytest.approx(125.5)
    assert record.last_success_at is not None


def test_failed_request_error_is_redacted_and_classified(tmp_path):
    store = ProviderHealthStore(tmp_path / "firestorm.sqlite3")
    store.record_request(
        "firecrawl",
        outcome="failure",
        attempts=1,
        transient_failures=0,
        duration_ms=10,
        error="upstream failed token=private-value",
    )

    record = store.get_health("firecrawl")

    assert record is not None
    assert record.failures == 1
    assert record.permanent_failures == 1
    assert record.last_failure_at is not None
    assert "private-value" not in record.last_error
    assert "[REDACTED]" in record.last_error


def test_concurrent_provider_updates_are_not_lost(tmp_path):
    database = tmp_path / "firestorm.sqlite3"

    def record_one(_index):
        ProviderHealthStore(database).record_request(
            "httpx",
            outcome="success",
            attempts=1,
            transient_failures=0,
            duration_ms=1,
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(record_one, range(40)))

    record = ProviderHealthStore(database).get_health("httpx")
    assert record is not None
    assert record.total_requests == 40
    assert record.successes == 40
    assert record.total_attempts == 40


@pytest.mark.asyncio
async def test_orchestrator_records_success_and_retry_attempts(tmp_path, monkeypatch):
    import firestorm.orchestrator as orchestrator_module

    class FlakyProvider:
        calls = 0

        async def scrape(self, url):
            self.calls += 1
            if self.calls == 1:
                raise RetryableProviderError("temporary upstream failure")
            return ScrapeResult(
                requested_url=url, final_url=url, provider="flaky", text="ok"
            )

    async def no_wait(_delay):
        return None

    monkeypatch.setattr(orchestrator_module.asyncio, "sleep", no_wait)
    store = ProviderHealthStore(tmp_path / "firestorm.sqlite3")
    engine = Orchestrator(
        {"flaky": FlakyProvider()},
        retry_policy=RetryPolicy(max_retries=1, backoff_seconds=0.01),
        health_store=store,
    )

    await engine.scrape("https://example.com", provider="flaky")
    record = store.get_health("flaky")

    assert record is not None
    assert record.total_requests == 1
    assert record.successes == 1
    assert record.failures == 0
    assert record.transient_failures == 1
    assert record.total_attempts == 2
    assert record.total_retries == 1


@pytest.mark.asyncio
async def test_orchestrator_records_exhausted_transient_failure(tmp_path, monkeypatch):
    import firestorm.orchestrator as orchestrator_module

    class BrokenProvider:
        async def scrape(self, _url):
            raise RetryableProviderError("upstream unavailable")

    async def no_wait(_delay):
        return None

    monkeypatch.setattr(orchestrator_module.asyncio, "sleep", no_wait)
    store = ProviderHealthStore(tmp_path / "firestorm.sqlite3")
    engine = Orchestrator(
        {"broken": BrokenProvider()},
        retry_policy=RetryPolicy(max_retries=1, backoff_seconds=0.01),
        health_store=store,
    )

    with pytest.raises(RetryableProviderError):
        await engine.scrape("https://example.com", provider="broken")

    record = store.get_health("broken")
    assert record is not None
    assert record.total_requests == 1
    assert record.failures == 1
    assert record.transient_failures == 2
    assert record.total_attempts == 2
    assert record.last_failure_at is not None


@pytest.mark.asyncio
async def test_orchestrator_records_permanent_failure(tmp_path):
    class BrokenProvider:
        async def scrape(self, _url):
            raise ValueError("invalid provider response")

    store = ProviderHealthStore(tmp_path / "firestorm.sqlite3")
    engine = Orchestrator({"broken": BrokenProvider()}, health_store=store)

    with pytest.raises(ValueError, match="invalid provider response"):
        await engine.scrape("https://example.com", provider="broken")

    record = store.get_health("broken")
    assert record is not None
    assert record.failures == 1
    assert record.permanent_failures == 1
    assert record.transient_failures == 0


def test_in_memory_database_is_rejected():
    with pytest.raises(ValueError, match="file-backed"):
        ProviderHealthStore(":memory:")
