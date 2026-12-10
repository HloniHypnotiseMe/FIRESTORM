from types import ModuleType, SimpleNamespace

import pytest

from firestorm.providers.firecrawl_provider import FirecrawlProvider


class FakeFirecrawlApp:
    init_options = None
    result = None
    call = None

    def __init__(self, api_key, timeout, max_retries):
        self.init_options = {
            "api_key": api_key,
            "timeout": timeout,
            "max_retries": max_retries,
        }
        type(self).init_options = self.init_options

    def scrape(self, url, formats):
        type(self).call = (url, formats)
        return self.result


class FakeLegacyFirecrawlApp:
    init_options = None
    result = None
    call = None

    def __init__(self, api_key, timeout, max_retries):
        type(self).init_options = (api_key, timeout, max_retries)
        self.v1 = self

    def scrape_url(self, url, params):
        type(self).call = (url, params)
        return self.result


@pytest.mark.asyncio
async def test_firecrawl_v4_configures_timeout_and_limits_output(monkeypatch):
    FakeFirecrawlApp.result = {
        "markdown": "Example content",
        "metadata": {"title": "Example Domain", "statusCode": 200},
    }
    fake_module = ModuleType("firecrawl")
    fake_module.FirecrawlApp = FakeFirecrawlApp
    monkeypatch.setitem(__import__("sys").modules, "firecrawl", fake_module)

    import asyncio

    async def fake_to_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)

    result = await FirecrawlProvider(
        "test-key", timeout=12, max_bytes=100
    ).scrape("https://example.com")

    assert FakeFirecrawlApp.init_options == {
        "api_key": "test-key",
        "timeout": 12,
        "max_retries": 0,
    }
    assert FakeFirecrawlApp.call == ("https://example.com", ["markdown"])
    assert result.provider == "firecrawl"
    assert result.status_code == 200
    assert result.title == "Example Domain"
    assert result.metadata["response_bytes"] == len("Example content")


@pytest.mark.asyncio
async def test_firecrawl_supports_legacy_v1_client(monkeypatch):
    FakeLegacyFirecrawlApp.result = {
        "markdown": "Legacy content",
        "metadata": {},
    }
    fake_module = ModuleType("firecrawl")
    fake_module.FirecrawlApp = FakeLegacyFirecrawlApp
    monkeypatch.setitem(__import__("sys").modules, "firecrawl", fake_module)

    import asyncio

    async def fake_to_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)

    result = await FirecrawlProvider("test-key").scrape("https://example.com")

    assert FakeLegacyFirecrawlApp.call == (
        "https://example.com",
        {"formats": ["markdown"]},
    )
    assert result.text == "Legacy content"


@pytest.mark.asyncio
async def test_firecrawl_rejects_oversized_response(monkeypatch):
    FakeFirecrawlApp.result = {"markdown": "x" * 11, "metadata": {}}
    fake_module = ModuleType("firecrawl")
    fake_module.FirecrawlApp = FakeFirecrawlApp
    monkeypatch.setitem(__import__("sys").modules, "firecrawl", fake_module)

    import asyncio

    async def fake_to_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)

    with pytest.raises(ValueError, match="byte limit"):
        await FirecrawlProvider("test-key", max_bytes=10).scrape(
            "https://example.com"
        )


@pytest.mark.parametrize(
    ("timeout", "max_bytes"),
    [(0, 100), (10, 0)],
)
def test_firecrawl_rejects_invalid_limits(timeout, max_bytes):
    with pytest.raises(ValueError):
        FirecrawlProvider("test-key", timeout=timeout, max_bytes=max_bytes)
