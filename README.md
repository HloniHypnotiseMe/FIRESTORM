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

The SQLite job store is a local persistence component, not a hosted queue service. An initial PostgreSQL shared schema, versioned migration runner, and tenant row-level security policy are available as a foundation; the API and workers still use SQLite until the PostgreSQL runtime stores and cutover tooling are completed. See [docs/POSTGRESQL.md](docs/POSTGRESQL.md). Applications must supply a file path, protect the database and its parent directory, and define retention for stored scrape results. Running-job cancellation is cooperative: an in-flight provider call is allowed to finish or time out, and its result is discarded. After interruption, only explicitly retry-safe providers (HTTPX by default) are requeued; interrupted remote SDK jobs are failed for manual review to avoid duplicate work or charges.

## Status

The local authenticated HTTP API now supports customer job submission, listing, retrieval, and cancellation with bearer-key scopes and tenant isolation. Run it with `firestorm serve`; it binds to 127.0.0.1 by default. This is an integration milestone, not production launch approval: SQLite remains local-only, and PostgreSQL runtime stores and cutover, distributed quotas, deployment egress controls, HTTPS/reverse-proxy hardening, governance, monitoring, and operational acceptance remain release gates. See [docs/ROADMAP.md](docs/ROADMAP.md).

## License

MIT. Optional integrations remain subject to their own provider terms, SDK licenses, and API agreements. See [docs/PROVIDER-MATRIX.md](docs/PROVIDER-MATRIX.md).
