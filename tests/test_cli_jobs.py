import re

from typer.testing import CliRunner

import firestorm.cli as cli_module
from firestorm.jobs import SQLiteJobStore
from firestorm.models import ScrapeResult

runner = CliRunner()


def test_cli_can_submit_get_and_cancel_jobs(tmp_path):
    database = tmp_path / "jobs.sqlite3"
    submitted = runner.invoke(
        cli_module.app,
        [
            "jobs", "submit", "https://example.com",
            "--provider", "httpx", "--database", str(database),
        ],
    )
    assert submitted.exit_code == 0, submitted.output
    match = re.search(r"Job ID: ([0-9a-f-]+)", submitted.output)
    assert match is not None
    job_id = match.group(1)

    retrieved = runner.invoke(
        cli_module.app, ["jobs", "get", job_id, "--database", str(database)]
    )
    assert retrieved.exit_code == 0
    assert '"status": "queued"' in retrieved.output

    cancelled = runner.invoke(
        cli_module.app, ["jobs", "cancel", job_id, "--database", str(database)]
    )
    assert cancelled.exit_code == 0
    assert SQLiteJobStore(database).get_job(job_id).status == "cancelled"


def test_cli_reports_missing_job(tmp_path):
    result = runner.invoke(
        cli_module.app,
        ["jobs", "get", "missing-job", "--database", str(tmp_path / "jobs.sqlite3")],
    )

    assert result.exit_code == 1
    assert "Job not found" in result.output


def test_cli_run_executes_queued_jobs(tmp_path, monkeypatch):
    database = tmp_path / "jobs.sqlite3"
    store = SQLiteJobStore(database)
    job = store.create_job("https://example.com", provider="httpx")

    class FakeOrchestrator:
        async def scrape(self, url, provider=None):
            return ScrapeResult(
                requested_url=url, final_url=url, provider=provider or "fake", text="done"
            )

    monkeypatch.setattr(
        cli_module.Orchestrator,
        "from_settings",
        staticmethod(lambda _settings: FakeOrchestrator()),
    )
    result = runner.invoke(
        cli_module.app,
        ["jobs", "run", "--database", str(database)],
    )

    assert result.exit_code == 0, result.output
    persisted = store.get_job(job.id)
    assert persisted.status == "succeeded"
    assert persisted.result["text"] == "done"


def test_cli_recovery_requires_operator_invocation(tmp_path):
    database = tmp_path / "jobs.sqlite3"
    store = SQLiteJobStore(database)
    job = store.create_job("https://example.com", provider="httpx")
    store.claim_next_job()

    result = runner.invoke(
        cli_module.app,
        ["jobs", "recover", "--database", str(database)],
    )

    assert result.exit_code == 0
    assert "Recovered 1 interrupted job(s)" in result.output
    assert store.get_job(job.id).status == "queued"
