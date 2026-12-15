"""Command-line interface."""
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

import typer
from rich import print

from firestorm.auth import APIKeyStore
from firestorm.config import Settings
from firestorm.jobs import SQLiteJobStore
from firestorm.orchestrator import Orchestrator
from firestorm.provider_health import ProviderHealthStore
from firestorm.worker import JobWorker

app = typer.Typer(help="FIRESTORM web intelligence")
jobs_app = typer.Typer(help="Submit and manage durable local scraping jobs")
accounts_app = typer.Typer(
    help="Provision customer accounts and API credentials (trusted local operator only)"
)
providers_app = typer.Typer(
    help="Inspect configured providers and their historical health telemetry",
    invoke_without_command=True,
)
app.add_typer(jobs_app, name="jobs")
app.add_typer(accounts_app, name="accounts")
app.add_typer(providers_app, name="providers")

DEFAULT_JOB_DATABASE = Path("data/firestorm_jobs.sqlite3")
DATABASE_OPTION = typer.Option(
    DEFAULT_JOB_DATABASE, "--database", help="SQLite path when PostgreSQL is not configured"
)
API_SCOPE_OPTION = typer.Option(
    ..., "--scope", help="Allowed scope; repeat for each permission"
)
API_KEY_EXPIRY_OPTION = typer.Option(None, min=1, help="Optional expiry in days")

def _auth_store(database: Path):
    settings = Settings.from_env()
    if settings.database_url or settings.admin_database_url:
        if not settings.admin_database_url:
            raise RuntimeError(
                "Set FIRESTORM_ADMIN_DATABASE_URL for PostgreSQL account administration"
            )
        from firestorm.postgres_stores import PostgresAPIKeyStore
        return PostgresAPIKeyStore(settings.admin_database_url)
    return APIKeyStore(database)


def _job_store(database: Path):
    settings = Settings.from_env()
    if settings.database_url or settings.worker_database_url:
        if not settings.worker_database_url:
            raise RuntimeError(
                "Set FIRESTORM_WORKER_DATABASE_URL for PostgreSQL job and worker operations"
            )
        from firestorm.postgres_stores import PostgresJobStore
        return PostgresJobStore(settings.worker_database_url)
    return SQLiteJobStore(database)


def _engine(database: Path) -> Orchestrator:
    engine = Orchestrator.from_settings(Settings.from_env())
    engine.health_store = ProviderHealthStore(database)
    return engine


@accounts_app.command("create")
def create_account(
    name: str,
    database: Path = DATABASE_OPTION,
):
    """Create a customer account locally; this command is for trusted operators."""
    tenant = _auth_store(database).create_tenant(name)
    print(f"Account ID: {tenant.id}")
    print(f"Account name: {tenant.name}")


@accounts_app.command("key-create")
def create_account_key(
    tenant_id: str,
    name: str,
    scope: list[str] = API_SCOPE_OPTION,
    expires_in_days: int | None = API_KEY_EXPIRY_OPTION,
    database: Path = DATABASE_OPTION,
):
    """Issue a customer API key. The secret is displayed only once."""
    issued = _auth_store(database).issue_api_key(
        tenant_id, name, scope, expires_in_days
    )
    print("[bold yellow]API KEY — COPY IT NOW; IT WILL NOT BE SHOWN AGAIN[/bold yellow]")
    print(issued.api_key)
    print(f"Key ID: {issued.record.id}")
    print(f"Account ID: {issued.record.tenant_id}")
    print(f"Permissions: {', '.join(issued.record.scopes)}")
    if issued.record.expires_at:
        print(f"Expires: {issued.record.expires_at}")
    print("[dim]Store this secret securely. Do not paste it into chat or commit it.[/dim]")


@accounts_app.command("keys")
def list_account_keys(
    tenant_id: str,
    database: Path = DATABASE_OPTION,
):
    """List safe API-key metadata for one customer account."""
    records = _auth_store(database).list_api_keys(tenant_id)
    if not records:
        print("[yellow]No API keys found for this account[/yellow]")
        return
    for record in records:
        state = "REVOKED" if record.revoked_at else "ACTIVE"
        print(
            f"{record.id} | {record.name} | {state} | "
            f"{', '.join(record.scopes)} | expires={record.expires_at or 'never'}"
        )


@accounts_app.command("key-revoke")
def revoke_account_key(
    key_id: str,
    database: Path = DATABASE_OPTION,
):
    """Revoke one API key immediately."""
    if _auth_store(database).revoke_api_key(key_id):
        print(f"[green]API key {key_id} revoked[/green]")
    else:
        print(f"[yellow]API key {key_id} was not found or was already revoked[/yellow]")


@providers_app.callback(invoke_without_command=True)
def providers(ctx: typer.Context):
    """List enabled providers."""
    if ctx.invoked_subcommand is not None:
        return
    engine = Orchestrator.from_settings(Settings.from_env())
    for name in engine.available_providers():
        print(f"[green]•[/green] {name}")
    if not engine.available_providers():
        print("[yellow]No providers enabled[/yellow]")


@providers_app.command("health")
def provider_health(database: Path = DATABASE_OPTION):
    """Show durable historical provider request metrics (not live circuit state)."""
    records = ProviderHealthStore(database).list_health()
    if not records:
        print("[yellow]No provider telemetry recorded yet[/yellow]")
        return
    print(json.dumps([record.as_dict() for record in records], indent=2, ensure_ascii=False))
    print(
        "[dim]Historical SQLite metrics only. Circuit-breaker state remains local "
        "to each running process.[/dim]"
    )


@app.command()
def scrape(
    url: str,
    provider: str = typer.Option(None, help="Explicit provider name"),
    json_output: bool = typer.Option(False, "--json", help="Print normalized JSON"),
    database: Path = DATABASE_OPTION,
):
    """Collect one authorized public page."""
    result = asyncio.run(_engine(database).scrape(url, provider))
    if json_output:
        print(json.dumps(result.model_dump(mode="json"), indent=2))
    else:
        print(f"[bold]{result.title or result.final_url}[/bold]")
        print(f"Provider: {result.provider} | HTTP: {result.status_code}")
        print(result.text[:1200])


@app.command("serve")
def serve_api(
    host: str = typer.Option("127.0.0.1", help="Bind address; keep loopback behind a trusted reverse proxy"),
    port: int = typer.Option(8000, min=1, max=65535, help="HTTP listen port"),
    database: Path = DATABASE_OPTION,
):
    """Run the authenticated customer API (development/local service entry point)."""
    import uvicorn

    from firestorm.api import create_app

    uvicorn.run(create_app(database, database_url=Settings.from_env().database_url), host=host, port=port)


@jobs_app.command("submit")
def submit_job(
    url: str,
    provider: str = typer.Option(None, help="Explicit provider name"),
    database: Path = DATABASE_OPTION,
):
    """Persist a scraping job for the local worker."""
    job = _job_store(database).create_job(url, provider)
    print(f"Job ID: {job.id}")
    print(f"Status: {job.status}")


@jobs_app.command("get")
def get_job(
    job_id: str,
    database: Path = DATABASE_OPTION,
):
    """Retrieve one job and its persisted result."""
    job = _job_store(database).get_job(job_id)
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
    cancelled = _job_store(database).request_cancel(job_id)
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
    store = _job_store(database)
    worker = JobWorker(store, _engine(database))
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
    store = _job_store(database)
    worker = JobWorker(store, _engine(database))
    processed = asyncio.run(
        worker.run_forever(poll_interval=poll_interval, max_jobs=max_jobs)
    )
    print(f"Worker stopped after processing {processed} job(s)")


@jobs_app.command("reap")
def reap_expired_jobs(
    database: Path = DATABASE_OPTION,
):
    """Recover only jobs whose renewable worker lease has expired."""
    recovered = _job_store(database).recover_expired_jobs()
    print(f"Reaped {recovered} expired job lease(s)")


@jobs_app.command("recover")
def recover_jobs(
    database: Path = DATABASE_OPTION,
):
    """Recover after confirming every previous worker process has stopped."""
    recovered = _job_store(database).recover_interrupted_jobs()
    print(f"Recovered {recovered} interrupted job(s)")


if __name__ == "__main__":
    app()
