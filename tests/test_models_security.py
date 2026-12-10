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


def test_scrape_result_redacts_nested_provider_metadata():
    result = ScrapeResult(
        requested_url="https://example.com/",
        final_url="https://user:password@example.com/page?api_key=private",
        provider="firecrawl",
        metadata={
            "sourceURL": "https://example.com/page?token=metadata-secret",
            "api_key": "provider-secret",
            "nested": [{"authorization": "Bearer nested-secret"}],
            "message": "request failed with token=inline-secret",
        },
        warnings=["Provider returned Authorization: Bearer warning-secret"],
        text="Page content is preserved, including token=page-content",
    )

    assert "password@" not in result.final_url
    assert "private" not in result.final_url
    assert result.metadata["api_key"] == "[REDACTED]"
    assert "metadata-secret" not in result.metadata["sourceURL"]
    assert result.metadata["nested"][0]["authorization"] == "[REDACTED]"
    assert "inline-secret" not in result.metadata["message"]
    assert "warning-secret" not in result.warnings[0]
    assert result.text == "Page content is preserved, including token=page-content"


def test_provider_error_redaction_removes_inline_secrets_and_bearer_tokens():
    from firestorm.redaction import sanitized_provider_error

    error = sanitized_provider_error(
        "firecrawl",
        ValueError("request failed: api_key=secret-value Authorization: Bearer abc.def.ghi"),
    )

    assert "secret-value" not in str(error)
    assert "abc.def.ghi" not in str(error)
    assert "[REDACTED]" in str(error)


def test_redaction_handles_camel_case_headers_and_embedded_urls():
    from firestorm.redaction import redact_metadata, sanitized_provider_error

    metadata = redact_metadata(
        {
            "clientSecret": "camel-secret",
            "headers": {"X-Api-Key": "header-secret"},
        }
    )
    error = sanitized_provider_error(
        "apify",
        ValueError(
            "failed at https://example.com/?access_token=url-secret "
            "with Basic dXNlcjpwYXNzd29yZA=="
        ),
    )

    assert metadata["clientSecret"] == "[REDACTED]"
    assert metadata["headers"]["X-Api-Key"] == "[REDACTED]"
    assert "url-secret" not in str(error)
    assert "dXNlcjpwYXNzd29yZA==" not in str(error)
