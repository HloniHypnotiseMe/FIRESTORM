from firestorm.models import ScrapeResult


def test_scrape_result_redacts_sensitive_query_values():
    result = ScrapeResult(
        requested_url="https://example.com/page?token=secret123&category=news&api-key=anothersecret",
        final_url="https://example.com/redirect?session=private-session",
        provider="httpx",
    )

    assert "secret123" not in result.requested_url
    assert "anothersecret" not in result.requested_url
    assert "private-session" not in result.final_url
    assert "category=news" in result.requested_url
    assert result.requested_url.count("%5BREDACTED%5D") == 2
    assert "session=%5BREDACTED%5D" in result.final_url


def test_scrape_result_preserves_urls_without_sensitive_query_values():
    url = "https://example.com/page?category=news&page=2"
    result = ScrapeResult(requested_url=url, final_url=url, provider="httpx")

    assert result.requested_url == url
    assert result.final_url == url
