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
