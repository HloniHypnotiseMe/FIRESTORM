# FIRESTORM Technical Requirements Document

**Status:** Draft for technical approval  
**Authority:** Architecture, runtime, integration, and non-functional requirements  
**Last reconciled:** 2026-12-17

## 1. Architecture target

FIRESTORM is a Python service with:
- A customer-facing FastAPI HTTP adapter.
- A provider-neutral orchestration and normalized result layer.
- Pluggable collection providers.
- PostgreSQL as the shared production persistence layer.
- A separately deployed worker that claims and executes durable jobs.
- Caddy as the public TLS/reverse-proxy boundary in the current single-VPS deployment.
- Docker Compose for the current production packaging.
- SQLite retained for local development and isolated tests.

The current production host is reported as Contabo Cloud VPS 8 (Node 01). The production hostname is `firestorm-api.c6group.co.za`. These deployment facts must be reconfirmed from the VPS during the release audit; this document is not proof of live state.

## 2. Technology requirements

| Concern | Current/required technology | Qualification |
|---|---|---|
| Language | Python 3.11 | Verify supported runtime in CI and image |
| HTTP API | FastAPI | Authenticated customer job API |
| HTTP collection | HTTPX | Initial production provider |
| Optional providers | Scrapling, Firecrawl, Apify | Disabled unless separately approved and tested |
| Shared persistence | PostgreSQL 16 | Production source of truth |
| Local persistence | SQLite | Development/test only |
| Worker | FIRESTORM JobWorker | Separate process/container |
| Packaging | Docker / Compose v2 | Current single-host deployment |
| Ingress | Caddy + HTTPS | Public traffic only on intended web ports |
| Quality | pytest + Ruff | Required CI/release checks |

Do not infer a new dependency or service from this table. Existing project dependency declarations and lock/build configuration remain authoritative.

## 3. Service boundaries

### Customer API
- Uses only the restricted API database credential.
- Authenticates bearer API keys through the approved database authentication function.
- Derives tenant identity and scopes from the authenticated principal.
- Never accepts tenant identity from customer-controlled request data.
- Does not receive worker or administrator credentials.
- Exposes only documented customer endpoints plus explicitly approved health/readiness routes.

### Worker
- Uses the worker database credential only.
- Claims jobs atomically and executes them with lease/heartbeat/fencing protections.
- Must be isolated from public inbound traffic.
- Has only the network egress needed for approved providers and target collection.
- Must not receive the administrator or migration credential.

### Operator provisioning
- Uses a separate trusted administrator credential for tenant and API-key management.
- Runs as a one-off trusted operator process, not as a persistent public API capability.
- Plaintext API secrets are displayed once and stored by the customer in an approved secret manager.

### Migration
- Uses a dedicated migration credential.
- Applies versioned schema changes before application rollout.
- Is not available to normal customer or worker processes.

## 4. API requirements

Initial customer endpoints:
- `POST /v1/jobs` — create a collection job.
- `GET /v1/jobs` — list only the authenticated tenant's jobs.
- `GET /v1/jobs/{job_id}` — retrieve only the authenticated tenant's job.
- `DELETE /v1/jobs/{job_id}` — cancel only the authenticated tenant's job, subject to state and scope.

Authentication:
- Bearer API key on every customer operation.
- Explicit scopes for read, write, and cancellation.
- Reject missing, malformed, revoked, expired, unknown, or insufficiently scoped keys.
- Never log plaintext keys or return credential hashes.
- Use constant-time or database-side safe verification as implemented by the authentication subsystem.

HTTP status and error bodies must be stable, documented, and tested. Health/readiness exposure must not disclose secrets, internal topology, or sensitive database details.

## 5. Persistence and consistency

- PostgreSQL is the production shared state store.
- Migrations are versioned, repeatable, and executed with the migration role.
- Tenant-owned job rows use forced row-level security and explicit tenant predicates.
- API-key material is stored as a cryptographic digest, not plaintext.
- Job submission must be durable before a success response is returned.
- Worker claims must be atomic and safe under concurrency.
- Worker lease ownership and lease version fence heartbeats and completion.
- Cancellation and recovery must have explicit, tested state transitions.
- SQLite must not be used as a multi-container production shared database.

## 6. Security requirements

### Application
- SSRF protection for IPv4 and IPv6.
- Validate every target and redirect destination.
- HTTPX connection pinning must prevent DNS rebinding between validation and connection.
- Enforce request timeouts, URL bounds, response-size limits, and request body limits.
- Redact credentials and sensitive URL components from logs/errors.
- Enforce tenant ownership and scopes on every operation.
- Apply customer rate/concurrency/usage limits using shared state before commercial launch.

### Network
- Only intended public ingress ports are exposed.
- PostgreSQL and application container ports are not publicly published.
- Worker egress denies loopback, private, link-local, metadata, multicast, reserved and other non-public destinations unless a narrowly documented internal dependency requires an exception.
- IPv6 must be filtered equivalently or disabled for worker egress.
- Docker forwarding paths and persistence across reboot/restart must be verified.
- Remote providers require provider-side destination restrictions before arbitrary customer URLs are sent to them; local VPS firewall rules cannot police a provider's internal fetch.

### Secrets and roles
- Separate database credentials for API, worker, administrator, and migration.
- Least privilege and no superuser/BYPASSRLS for customer API.
- Administrator credentials only for trusted one-off operations.
- Secrets remain outside Git and are never printed in diagnostics.

## 7. Reliability and operations

- Health and readiness endpoints distinguish process liveness from database readiness.
- Worker process is supervised and restarts safely.
- Job leases, heartbeats, stale-worker recovery, and fencing are tested.
- Provider failures are bounded and observable.
- Retries are allowed only where idempotency and provider billing behaviour are understood.
- Backups are encrypted, copied off-host, monitored, and restored in a drill.
- Deployment has documented preflight, migration, rollout, smoke-test, and rollback steps.
- Logs and metrics support diagnosis without exposing secrets or customer-sensitive content.

## 8. Performance requirements

No throughput or latency SLO is approved yet. Establish baselines for:
- API request latency and error rate.
- Job queue wait time.
- Job execution time by provider and target class.
- Successful/failed job rate.
- Worker throughput and concurrency.
- PostgreSQL connection usage and query latency.
- Resource consumption and disk growth.

Then propose limits based on representative tests and actual VPS capacity. Do not publish load-test results as a service guarantee.

## 9. Observability requirements

Minimum operational signals:
- API availability and readiness.
- Worker liveness and last successful job.
- Queue depth and oldest queued-job age.
- Job outcomes and provider failure/circuit states.
- Database connectivity, capacity, and backup freshness.
- Disk, memory, CPU, and container restart count.
- Authentication failures and rate-limit events.

Alert thresholds and notification destinations require owner approval.

## 10. Technical release gates

A production release requires:
1. CI tests and Ruff pass.
2. PostgreSQL integration tests pass.
3. Tenant isolation and key lifecycle tests pass.
4. Security and worker egress checks pass.
5. Migrations and rollback/recovery procedure are reviewed.
6. Production smoke tests pass.
7. Backup restore evidence is current.
8. Documentation and runtime configuration agree.

## 11. Open technical decisions

- Final monitoring/alerting stack and retention.
- Off-host backup destination, encryption/key custody, and retention.
- Network egress implementation and reboot-persistent firewall mechanism.
- Shared rate/concurrency limiter implementation.
- Usage event schema and aggregation.
- Production capacity targets and scaling threshold.
- Deployment rollback strategy for schema changes.
