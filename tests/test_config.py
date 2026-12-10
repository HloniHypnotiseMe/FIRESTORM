import pytest

from firestorm.config import Settings


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"max_retries": -1}, "max_retries"),
        ({"retry_backoff_seconds": 0}, "retry_backoff_seconds"),
    ],
)
def test_retry_settings_reject_invalid_values(overrides, message):
    with pytest.raises(ValueError, match=message):
        Settings(**overrides)


def test_retry_settings_load_from_environment(monkeypatch):
    monkeypatch.setenv("FIRESTORM_MAX_RETRIES", "4")
    monkeypatch.setenv("FIRESTORM_RETRY_BACKOFF_SECONDS", "0.75")

    settings = Settings.from_env()

    assert settings.max_retries == 4
    assert settings.retry_backoff_seconds == 0.75
