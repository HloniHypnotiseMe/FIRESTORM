import pytest

from firestorm.config import Settings


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"max_retries": -1}, "max_retries"),
        ({"retry_backoff_seconds": 0}, "retry_backoff_seconds"),
        ({"provider_failure_threshold": 0}, "provider_failure_threshold"),
        ({"provider_cooldown_seconds": 0}, "provider_cooldown_seconds"),
    ],
)
def test_retry_settings_reject_invalid_values(overrides, message):
    with pytest.raises(ValueError, match=message):
        Settings(**overrides)


def test_retry_settings_load_from_environment(monkeypatch):
    monkeypatch.setenv("FIRESTORM_MAX_RETRIES", "4")
    monkeypatch.setenv("FIRESTORM_RETRY_BACKOFF_SECONDS", "0.75")
    monkeypatch.setenv("FIRESTORM_PROVIDER_FAILURE_THRESHOLD", "3")
    monkeypatch.setenv("FIRESTORM_PROVIDER_COOLDOWN_SECONDS", "12")

    settings = Settings.from_env()

    assert settings.max_retries == 4
    assert settings.retry_backoff_seconds == 0.75
    assert settings.provider_failure_threshold == 3
    assert settings.provider_cooldown_seconds == 12


def test_database_url_loads_from_environment_without_being_exposed(monkeypatch):
    database_url = "postgresql://firestorm:secret@example.test/firestorm"
    monkeypatch.setenv("FIRESTORM_DATABASE_URL", database_url)

    settings = Settings.from_env()

    assert settings.database_url == database_url
    assert "secret" not in repr(settings)


def test_database_url_is_optional_and_does_not_change_sqlite_default(monkeypatch):
    monkeypatch.delenv("FIRESTORM_DATABASE_URL", raising=False)

    assert Settings.from_env().database_url is None


def test_separate_postgres_runtime_urls_load_and_remain_secret(monkeypatch):
    api_url = "postgresql://api:api-secret@example.test/firestorm"
    migration_url = "postgresql://migrator:migration-secret@example.test/firestorm"
    worker_url = "postgresql://worker:worker-secret@example.test/firestorm"
    admin_url = "postgresql://admin:admin-secret@example.test/firestorm"
    monkeypatch.setenv("FIRESTORM_DATABASE_URL", api_url)
    monkeypatch.setenv("FIRESTORM_MIGRATION_DATABASE_URL", migration_url)
    monkeypatch.setenv("FIRESTORM_WORKER_DATABASE_URL", worker_url)
    monkeypatch.setenv("FIRESTORM_ADMIN_DATABASE_URL", admin_url)

    settings = Settings.from_env()

    assert settings.database_url == api_url
    assert settings.migration_database_url == migration_url
    assert settings.worker_database_url == worker_url
    assert settings.admin_database_url == admin_url
    assert all(secret not in repr(settings) for secret in
               ("api-secret", "migration-secret", "worker-secret", "admin-secret"))
