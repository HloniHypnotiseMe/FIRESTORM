# FIRESTORM

**Provider-neutral web intelligence and scraping orchestration.**

FIRESTORM coordinates compliant public-web collection through interchangeable providers. It starts with a local HTTPX provider and optional Scrapling, Firecrawl, and Apify adapters. It normalizes results, records provenance, and exposes a CLI and Python API.

> FIRESTORM is an orchestration layer, not a promise that every target can or should be scraped. Use it only for sources you are authorized to access. It does not implement CAPTCHA solving, stealth, paywall circumvention, credential collection, or access-control bypass.

## Start here

**[START_HERE.md](START_HERE.md)** — installation, configuration, first run, agents, and troubleshooting.

## Current implementation

- Async provider contract and provider registry.
- HTTPX baseline provider (no vendor key required).
- Optional Scrapling, Firecrawl, and Apify adapters.
- Deterministic provider selection and explicit provider override.
- Structured result model with URL, title, text, metadata, provider, timestamp, and warnings.
- JSON output CLI.
- Shared URL/DNS preflight, HTTPX connection pinning, and redirect rejection.
- Configurable URL length bounds, per-host rolling request budgets, and per-host concurrency caps (in-process).
- Bounded exponential retries for explicitly transient HTTPX failures; retries are individually rate-budgeted.
- Per-provider circuit breakers open after repeated exhausted transient failures, permit one half-open recovery probe, and fail closed without silently switching providers.
- SQLite-backed durable job records, atomic queued-job claims, persisted results, failure states, cooperative cancellation, and provider-aware restart recovery.
- Tenant registry, hashed API-key credentials, and authenticated customer job service. The FastAPI HTTP adapter exposes scoped job submission, listing, retrieval, and cancellation.
- PostgreSQL runtime stores for tenant credentials and durable jobs, with forced row-level security, atomic worker claims, leases, heartbeat, fencing, cancellation, and recovery.
- Separate API, worker, administrator, and migration database roles; SQLite remains the local-development default.
- `JobWorker` bridge to execute persisted jobs through the existing orchestrator.
- Unit tests for provider routing, retries, job persistence/recovery, worker execution, and target-policy checks; live provider integration tests remain pending.

## Quick start

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
firestorm providers
firestorm scrape https://example.com

# Start the local authenticated API (loopback only by default)
firestorm serve --database data/firestorm_jobs.sqlite3
```

## Durable job CLI

```bash
# Queue one authorized URL
firestorm jobs submit https://example.com --provider httpx

# Execute queued jobs using configured providers
firestorm jobs run --max-jobs 10

# Inspect or cancel a job
firestorm jobs get JOB_ID
firestorm jobs cancel JOB_ID

# After confirming all previous worker processes have stopped:
firestorm jobs recover
```

The default database is `data/firestorm_jobs.sqlite3`. Override it with `--database PATH` on each command. Recovery is an explicit operator action; do not run it while another worker may still be processing jobs.

## Configuration

Copy `.env.example` to `.env` and add only the provider keys you intend to use. Never commit secrets.

Retry defaults: two retries after the initial HTTPX attempt, with a 0.5-second exponential backoff base. Configure using `FIRESTORM_MAX_RETRIES` and `FIRESTORM_RETRY_BACKOFF_SECONDS`. Remote SDK retries remain disabled pending idempotency and billing review. Provider circuit breaker defaults are five exhausted transient failures and a 30-second cooldown; configure with `FIRESTORM_PROVIDER_FAILURE_THRESHOLD` and `FIRESTORM_PROVIDER_COOLDOWN_SECONDS`. Circuit state is process-local and automatic cross-provider failover is not enabled.

SQLite remains the default for local development. For hosted deployments, configure the separate PostgreSQL API, worker, administrator, and migration connections described in [docs/POSTGRESQL.md](docs/POSTGRESQL.md). The production container stack is documented in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). Running-job cancellation is cooperative: an in-flight provider call is allowed to finish or time out, and its result is discarded. After interruption, only explicitly retry-safe providers (HTTPX by default) are requeued; interrupted remote SDK jobs are failed for manual review to avoid duplicate work or charges.

## Status

The authenticated API and worker can use PostgreSQL with customer isolation. A production Docker Compose stack now packages PostgreSQL 16, the API, a separate worker, and Caddy automatic HTTPS. Run it on a Linux VPS using [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). Production launch still requires provisioning the host, DNS, credentials, backups, monitoring, and operational controls; this repository does not deploy to a server by itself.

## License

MIT. Optional integrations remain subject to their own provider terms, SDK licenses, and API agreements. See [docs/PROVIDER-MATRIX.md](docs/PROVIDER-MATRIX.md).

## Production deployment

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the PostgreSQL-backed Docker Compose stack, separate runtime roles, automatic HTTPS, customer provisioning, and backup operations.
