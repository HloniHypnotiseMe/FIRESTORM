import pytest
from firestorm.orchestrator import Orchestrator
from firestorm.models import ScrapeResult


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


def test_empty_registry_fails_closed():
    engine = Orchestrator({})
    with pytest.raises(RuntimeError):
        import asyncio
        asyncio.run(engine.scrape("https://example.com"))
