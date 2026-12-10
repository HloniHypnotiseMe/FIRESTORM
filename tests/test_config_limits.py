import pytest

from firestorm.config import Settings


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("max_url_length", 0),
        ("requests_per_minute_per_host", 0),
        ("max_concurrent_per_host", 0),
        ("max_response_bytes", 0),
    ],
)
def test_settings_reject_non_positive_request_limits(setting, value):
    with pytest.raises(ValueError, match=setting):
        Settings(**{setting: value})


def test_settings_repr_does_not_expose_provider_credentials():
    settings = Settings(
        firecrawl_api_key="firecrawl-secret-value",
        apify_api_token="apify-secret-value",
    )

    representation = repr(settings)

    assert "firecrawl-secret-value" not in representation
    assert "apify-secret-value" not in representation
