# Roadmap and release gates

## Foundation
- [x] Standalone repository and operator entry point
- [x] Provider interface and registry
- [x] HTTPX baseline provider
- [x] Optional Scrapling, Firecrawl, and Apify adapters
- [x] Deterministic orchestrator and CLI
- [x] Normalized evidence record
- [x] Mocked unit tests and CI workflow

## Stage 1 — security and safeguards
- [x] Shared URL and DNS preflight validation
- [x] HTTPX connection-level DNS pinning and redirect rejection
- [x] Provider timeout and retry configuration
- [x] URL length bounds
- [x] Per-host in-process request budgets and concurrency caps
- [x] HTTP bearer authentication and per-customer authorization on all customer job endpoints; production quotas, shared database, and deployment controls remain release gates (see [deployment security baseline](DEPLOYMENT_SECURITY.md))
- [x] Tenant registry and high-entropy API-key storage primitives: hashed secrets, one-time display, scopes, expiry, listing, and revocation
- [x] Exclude provider credentials from Settings representations; redact common secrets in normalized URLs, nested metadata, warnings, and wrapped provider errors
- [x] Review current logging surface (no application logging calls); document safe logging requirements before logging is introduced
- [ ] Provider-specific SSRF and outbound egress controls at deployment boundary (implementation and host verification pending; see [deployment security baseline](DEPLOYMENT_SECURITY.md))
- [x] Security regression coverage for SSRF target validation, DNS failures, URL bounds, HTTPX redirects/response caps, and secret redaction

## Stage 2 — reliability and scalability
- [x] Bounded exponential retries for explicitly classified transient HTTPX transport failures and HTTP 408, 425, 429, and 5xx responses
- [x] Retry attempts consume the per-host request budget; backoff releases the concurrency slot
- [ ] Provider-specific retry classification for remote SDKs after idempotency, duplicate-job, and billing behaviour is verified
- [x] SQLite job persistence with atomic claims, lifecycle states, timestamps, attempt counts, JSON result persistence, sanitized errors, and cooperative cancellation flags
- [x] Worker bridge executes persisted jobs through the orchestrator and records succeeded/failed/cancelled outcomes
- [x] Explicit recovery routine requeues only explicitly retry-safe providers (HTTPX by default), honours pending cancellation, and fails interrupted remote SDK jobs for manual review rather than risking duplicate charges
- [x] Continuously polling local worker command with expired-lease reaping and graceful stop-event support; hosted service/API integration remains
- [x] Per-provider circuit breaker with configurable failure threshold, cooldown, and a single half-open recovery probe
- [x] Durable SQLite provider request telemetry (successes, failures, retries, attempts, latency, timestamps, sanitized errors); historical metrics are explicitly separate from process-local circuit-breaker state
- [x] Provider execution/retry/recovery safety audit documented in [provider matrix](PROVIDER-MATRIX.md)
- [ ] Health-aware provider failover (blocked pending verified idempotency, duplicate-work/billing behaviour, customer authorization, and equivalent-policy checks)
- [x] Regression tests for concurrent atomic job claims and interrupted-job recovery
- [ ] Sustained-load acceptance (bounded 200-job/eight-worker concurrency and end-to-end HTTPX worker-crash recovery regressions added; long-duration load profiling remains pending)

### Worker lease operations

Each local worker claims a job with a unique worker identity, a renewable lease, and a monotonically increasing lease version (fencing token). Heartbeats extend only an unexpired lease held by the same worker. Terminal writes from an expired or superseded worker are rejected. Existing SQLite databases are upgraded additively when opened.

Run `firestorm jobs work` to keep a local worker polling for queued jobs; stop it with Ctrl+C. Use `--poll-interval` to tune idle polling and `--max-jobs` for a bounded worker session. The worker reaps expired leases between jobs. Run `firestorm jobs reap` to recover expired leases manually. Only explicitly retry-safe providers (HTTPX by default) are requeued; expired remote-provider jobs fail for manual review to avoid duplicate upstream work or charges. The older `firestorm jobs recover` command remains an offline recovery operation for legacy/interrupted running rows and must only be used after all previous worker processes have stopped.

These controls currently supervise local SQLite workers. The `jobs work` command is a foreground process, not an operating-system service manager: production deployments still need process supervision, health monitoring, and distributed database-backed coordination before multi-host operation.

### Synthetic worker load benchmark

Run `python scripts/worker_load_test.py --jobs 1000 --workers 8 --delay-ms 1` for a single local queue benchmark. For a more reliable comparison, run `python scripts/worker_benchmark_matrix.py --jobs 1000 --workers 1,2,4,8 --repeats 3 --delay-ms 1`. Add `--summary` to get a short operator-friendly PASS/FAIL report instead of the full JSON output. The matrix runs each worker count repeatedly against a fresh temporary SQLite database and reports every run plus median, minimum, and maximum elapsed time and throughput in its default detailed mode. Elapsed time excludes Python process startup. Both harnesses use a synthetic orchestrator and make no network requests; these are local queue benchmarks, not production-capacity guarantees. Record results on the intended deployment hardware before setting throughput targets.

### Authenticated customer job operations

`TenantJobService` enforces `jobs:write`, `jobs:read`, and `jobs:cancel`; the FastAPI adapter exposes `POST /v1/jobs`, `GET /v1/jobs`, `GET /v1/jobs/{id}`, and `DELETE /v1/jobs/{id}`. Every customer endpoint requires a bearer API key. Tenant identity comes only from the authenticated principal, cross-tenant access is hidden as 404, unsafe targets are rejected before queuing, request bodies are capped at 16 KiB, and public responses omit tenant and worker-lease internals. `/health` is the only unauthenticated endpoint. Tests cover auth, scopes, tenant isolation, unsafe targets, and body limits. Run locally with `firestorm serve` (loopback bind by default). This does not authorize public deployment: SQLite is still local-only; shared PostgreSQL, distributed quotas, trusted-proxy/TLS configuration, deployment egress controls, and production acceptance remain open.

### PostgreSQL shared-schema foundation

- [x] Versioned PostgreSQL schema for tenants, API keys, and durable jobs
- [x] PostgreSQL advisory-lock migration runner with transactional version tracking
- [x] Forced row-level security policy for tenant-scoped job access
- [x] CI PostgreSQL service and integration coverage for migration repeatability and cross-tenant row isolation
- [ ] PostgreSQL runtime stores for authentication and jobs; SQLite remains the active backend
- [ ] Transaction-scoped tenant context, worker-only cross-tenant role, and atomic distributed worker claims
- [ ] SQLite-to-PostgreSQL migration/cutover tooling and operational verification

See [PostgreSQL foundation](POSTGRESQL.md). The schema/migration layer is not a production database cutover; customer API and worker processes still use SQLite.

## Remaining stages
- [ ] Stage 3: robots.txt, crawl governance, domain scope, audit trails, retention
- [ ] Stage 4: structured extraction, deduplication, normalization, provenance and freshness
- [ ] Stage 5: multi-tenancy, API credentials, customer quotas, metering, billing and dashboards
- [ ] Stage 6: CI/CD, observability, alerts, backups, disaster recovery, SLOs and launch runbooks

## Release rule

A provider is not production-ready until its live integration, policy controls, failure behaviour, licensing, and data-handling terms have been reviewed.

### Provider telemetry

The `provider_health` table stores aggregate logical-request outcomes and provider-attempt metrics in the same file-backed SQLite database used by jobs. Direct `firestorm scrape` calls and local job workers write to that database; inspect the historical aggregates with `firestorm providers health`. Use the same `--database` path for scraping, workers, and health inspection.

Metrics include request successes/failures/cancellations, transient failures, permanent failures, total provider attempts, retries, accumulated duration, last request/success/failure timestamps, and a redacted last error. Updates are atomic under SQLite. Telemetry writes are best-effort and do not cause an otherwise successful scrape to fail.

These aggregates are historical observations, not live provider availability. Circuit-breaker state remains process-local and is not represented by this command. No automatic provider failover is enabled.
