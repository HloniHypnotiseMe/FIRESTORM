from types import ModuleType

import pytest

from firestorm.providers.scrapling_provider import ScraplingProvider


def install_fake_scrapling(monkeypatch, page, calls):
    fetchers = ModuleType("scrapling.fetchers")

    class Fetcher:
        @staticmethod
        def get(url, **kwargs):
            calls.append((url, kwargs))
            return page

    fetchers.Fetcher = Fetcher
    package = ModuleType("scrapling")
    package.fetchers = fetchers
    monkeypatch.setitem(__import__("sys").modules, "scrapling", package)
    monkeypatch.setitem(__import__("sys").modules, "scrapling.fetchers", fetchers)


@pytest.mark.asyncio
async def test_scrapling_passes_timeout_disables_redirects_and_returns_result(monkeypatch):
    calls = []
    page = type("Page", (), {
        "body": b"<html><title>Business</title><body>Public details</body></html>",
        "encoding": "utf-8",
        "status": 200,
        "title": "Business",
        "url": "https://example.com/",
    })()
    install_fake_scrapling(monkeypatch, page, calls)

    result = await ScraplingProvider(timeout=12, max_bytes=1024).scrape(
        "https://example.com/"
    )

    assert calls == [(
        "https://example.com/",
        {"timeout": 12, "follow_redirects": False, "retries": 0},
    )]
    assert result.provider == "scrapling"
    assert result.status_code == 200
    assert result.title == "Business"
    assert "Public details" in result.text
    assert result.metadata["response_bytes"] == len(page.body)


@pytest.mark.asyncio
async def test_scrapling_rejects_body_over_configured_limit(monkeypatch):
    calls = []
    page = type("Page", (), {"body": b"x" * 11, "encoding": "utf-8"})()
    install_fake_scrapling(monkeypatch, page, calls)

    with pytest.raises(ValueError, match="configured byte limit"):
        await ScraplingProvider(max_bytes=10).scrape("https://example.com/")


def test_scrapling_rejects_invalid_limits():
    with pytest.raises(ValueError, match="timeout"):
        ScraplingProvider(timeout=0)
    with pytest.raises(ValueError, match="max_bytes"):
        ScraplingProvider(max_bytes=0)
