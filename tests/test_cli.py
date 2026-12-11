import json

from typer.testing import CliRunner

from firestorm.cli import app
from firestorm.provider_health import ProviderHealthStore


def test_providers_health_command_displays_persisted_metrics(tmp_path):
    database = tmp_path / "firestorm.sqlite3"
    ProviderHealthStore(database).record_request(
        "httpx",
        outcome="success",
        attempts=1,
        transient_failures=0,
        duration_ms=2.5,
    )

    result = CliRunner().invoke(
        app, ["providers", "health", "--database", str(database)]
    )

    assert result.exit_code == 0, result.output
    assert '"provider": "httpx"' in result.output
    assert '"successes": 1' in result.output
    assert "Historical SQLite metrics only" in result.output


def test_providers_health_command_handles_empty_database(tmp_path):
    result = CliRunner().invoke(
        app, ["providers", "health", "--database", str(tmp_path / "empty.sqlite3")]
    )

    assert result.exit_code == 0, result.output
    assert "No provider telemetry recorded yet" in result.output


def test_provider_list_command_remains_available(monkeypatch):
    class FakeEngine:
        def available_providers(self):
            return ["httpx", "scrapling"]

    monkeypatch.setattr("firestorm.cli.Orchestrator.from_settings", lambda _settings: FakeEngine())
    result = CliRunner().invoke(app, ["providers"])

    assert result.exit_code == 0, result.output
    assert "httpx" in result.output
    assert "scrapling" in result.output
