"""Command-line interface."""
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

import typer
from rich import print

from firestorm.config import Settings
from firestorm.jobs import SQLiteJobStore
from firestorm.orchestrator import Orchestrator
from firestorm.worker import JobWorker

app = typer.Typer(help="FIRESTORM web intelligence")
jobs_app = typer.Typer(help="Submit and manage durable local scraping jobs")
app.add_typer(jobs_app, name="jobs")

DEFAULT_JOB_DATABASE = Path("data/firestorm_jobs.sqlite3")
DATABASE_OPTION = typer.Option(
    DEFAULT_JOB_DATABASE, "--database", help="SQLite job database path"
)


@app.command()
def providers():
    """List enabled providers."""
    engine = Orchestrator.from_settings(Settings.from_env())
    for name in engine.available_providers():
        print(f"[green]•[/green] {name}")
    if not engine.available_providers():
        print("[yellow]No providers enabled[/yellow]")


@app.command()
def scrape(
    url: str,
    provider: str = typer.Option(None, help="Explicit provider name"),
    json_output: bool = typer.Option(False, "--json", help="Print normalized JSON"),
):
    """Collect one authorized public page."""
    result = asyncio.run(Orchestrator.from_settings(Settings.from_env()).scrape(url, provider))
    if json_output:
        print(json.dumps(result.model_dump(mode="json"), indent=2))
    else:
        print(f"[bold]{result.title or result.final_url}[/bold]")
        print(f"Provider: {result.provider} | HTTP: {result.status_code}")
        print(result.text[:1200])


@jobs_app.command("submit")
def submit_job(
    url: str,
    provider: str = typer.Option(None, help="Explicit provider name"),
    database: Path = DATABASE_OPTION,
):
    """Persist a scraping job for the local worker."""
    job = SQLiteJobStore(database).create_job(url, provider)
    print(f"Job ID: {job.id}")
    print(f"Status: {job.status}")


@jobs_app.command("get")
def get_job(
    job_id: str,
    database: Path = DATABASE_OPTION,
):
    """Retrieve one job and its persisted result."""
    job = SQLiteJobStore(database).get_job(job_id)
    if job is None:
        print("[red]Job not found[/red]")
        raise typer.Exit(code=1)
    print(json.dumps(asdict(job), indent=2, ensure_ascii=False))


@jobs_app.command("cancel")
def cancel_job(
    job_id: str,
    database: Path = DATABASE_OPTION,
):
    """Cancel queued work or request cooperative cancellation of running work."""
    cancelled = SQLiteJobStore(database).request_cancel(job_id)
    if cancelled:
        print(f"[yellow]Cancellation accepted for {job_id}[/yellow]")
    else:
        print(f"[dim]Job {job_id} was not found or is already terminal[/dim]")


@jobs_app.command("run")
def run_jobs(
    max_jobs: int | None = typer.Option(None, min=1, help="Maximum jobs to process"),
    database: Path = DATABASE_OPTION,
):
    """Drain queued jobs using the configured local providers."""
    store = SQLiteJobStore(database)
    worker = JobWorker(store, Orchestrator.from_settings(Settings.from_env()))
    completed = asyncio.run(worker.run_until_empty(max_jobs=max_jobs))
    print(json.dumps([asdict(job) for job in completed], indent=2, ensure_ascii=False))


@jobs_app.command("work")
def work_jobs(
    poll_interval: float = typer.Option(
        5.0, min=0.1, help="Seconds to wait between empty-queue polls"
    ),
    max_jobs: int | None = typer.Option(None, min=1, help="Stop after processing this many jobs"),
    database: Path = DATABASE_OPTION,
):
    """Continuously process queued jobs and reap expired worker leases."""
    store = SQLiteJobStore(database)
    worker = JobWorker(store, Orchestrator.from_settings(Settings.from_env()))
    processed = asyncio.run(
        worker.run_forever(poll_interval=poll_interval, max_jobs=max_jobs)
    )
    print(f"Worker stopped after processing {processed} job(s)")


@jobs_app.command("reap")
def reap_expired_jobs(
    database: Path = DATABASE_OPTION,
):
    """Recover only jobs whose renewable worker lease has expired."""
    recovered = SQLiteJobStore(database).recover_expired_jobs()
    print(f"Reaped {recovered} expired job lease(s)")


@jobs_app.command("recover")
def recover_jobs(
    database: Path = DATABASE_OPTION,
):
    """Recover after confirming every previous worker process has stopped."""
    recovered = SQLiteJobStore(database).recover_interrupted_jobs()
    print(f"Recovered {recovered} interrupted job(s)")


if __name__ == "__main__":
    app()
