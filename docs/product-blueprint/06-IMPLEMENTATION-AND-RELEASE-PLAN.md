# FIRESTORM Implementation and Release Plan

**Status:** Active execution baseline; stages require evidence-based closure  
**Authority:** Work sequencing, dependencies, acceptance, and release control  
**Last reconciled:** 2026-12-17

## 1. Execution contract

Every change follows:

**Requirement → design → implementation → automated tests → security checks → GitHub commit/PR → CI verification → production deployment → acceptance evidence.**

GitHub `main` is the approved source baseline. Work is developed on branches and reviewed before merge. Production changes use the approved VPS deployment procedure and a documented rollback path.

Status labels:
- **EXISTS:** implementation or artifact is present.
- **WORKS:** behaviour has passed a relevant test.
- **VERIFIED:** behaviour has been confirmed in the intended environment with recorded evidence.
- **BLOCKED:** a concrete dependency or failure prevents the next gate.

## 2. Baseline: known implementation

The repository README and technical documentation currently describe:
- Provider contract/registry and HTTPX baseline with optional Scrapling, Firecrawl, and Apify adapters.
- URL/DNS preflight, HTTPX connection pinning, redirect rejection, request budgets and timeouts.
- Retries and provider circuit breakers.
- SQLite durable jobs for local use.
- Tenant registry, hashed API keys, scoped customer service and FastAPI endpoints.
- PostgreSQL stores, RLS, atomic worker claims, leases, heartbeat, fencing and recovery.
- Separate API, worker, administrator, and migration roles.
- Docker Compose production packaging with PostgreSQL, API, worker and Caddy.

These are repository claims, not proof that each control is active in production.

## 3. Known production baseline (reconfirm on host)

Previously observed on 2026-12-15:
- Public hostname: `firestorm-api.c6group.co.za`.
- Public `/health` and `/ready` returned HTTP 200.
- HTTPS certificate was active; HTTP redirected to HTTPS.
- API container bound to loopback host port 18765.
- PostgreSQL and worker containers were running and healthy.
- Ubernie tenant was created.
- Ubernie key was issued with `jobs:read`, `jobs:write`, and `jobs:cancel`.
- Public authenticated job submission returned HTTP 401. Root cause and successful end-to-end production job were not confirmed.

All of the above must be rechecked against the current deployment before relying on it.

## 4. Stage 0 — Product definition and reality audit

Deliverables:
- This six-document product blueprint.
- Repository and deployment inventory.
- Gap register distinguishing EXISTS / WORKS / VERIFIED.
- Owner approval of open product and commercial decisions.

Exit criteria:
- Six documents reviewed and approved.
- Schema document reconciled against migrations.
- Deployment docs match actual Compose file and runtime.
- No contradictory production status claims remain.

## 5. Stage 1 — Security and tenant boundary

Existing code includes API-key authentication, scopes, tenant ownership, SSRF controls, URL redaction, PostgreSQL RLS, and separate runtime roles.

Remaining verification:
- Diagnose and fix the known production HTTP 401.
- Verify API, worker, admin, and migration URLs target the intended database and are isolated correctly.
- Remove administrator credentials from persistent API runtime; retain them only for trusted one-off provisioning.
- Verify key creation, rotation, expiry, revocation, and scope denial in production.
- Verify cross-tenant list/read/cancel denial.
- Verify proxy trust, direct API access, inbound exposure, IPv4/IPv6 worker egress, and redirect controls.
- Implement shared tenant rate/concurrency/usage limits.

Exit criteria: production security acceptance tests pass and no unresolved critical/high-risk deployment boundary remains.

## 6. Stage 2 — Reliability and scalability

Existing code includes durable PostgreSQL jobs, worker leases, heartbeats, fencing, cancellation, and recovery mechanisms. Historical load tests reported no duplicate executions for the tested workloads; those results are not a production SLO.

Remaining:
- Run production-safe queue/worker restart and stale-lease recovery tests.
- Test API/worker/database restart behaviour.
- Verify no duplicate or lost jobs under representative concurrency.
- Establish measured queue latency, execution latency, throughput, and resource use.
- Set owner-approved capacity and service targets.
- Test provider timeout/failure and manual-review behaviour.

Exit criteria: agreed reliability and performance acceptance tests pass on representative infrastructure.

## 7. Stage 3 — Collection governance

- Define allowed customer use cases and source authorization responsibilities.
- Define robots/terms policy and rate-limit behaviour.
- Define per-domain crawl budgets and concurrency controls.
- Verify provider-specific terms and remote-provider destination restrictions.
- Verify worker network egress rules, including IPv6 and metadata destinations.
- Define privacy, retention, deletion, and data-export policy.

Exit criteria: policy is documented, implemented where applicable, and tested.

## 8. Stage 4 — Web intelligence and data quality

- Approve Ubernie's initial business-data schema and required fields.
- Define source provenance and capture timestamps.
- Implement deterministic normalization and validation.
- Define deduplication and record identity rules.
- Define quality scoring and rejection/review rules.
- Test representative authorized source samples and measure field-level completeness/accuracy.

Exit criteria: Ubernie accepts a repeatable structured output contract and quality thresholds are met.

## 9. Stage 5 — Commercial SaaS

Dependencies: tenant security, stable API contract, metering definition, and customer acceptance.

- Approve product packaging, pricing, quotas, and support expectations.
- Implement idempotent usage events and per-tenant aggregation.
- Enforce shared rate, concurrency, and quota limits.
- Implement plan lifecycle and billing integration only after pricing approval.
- Define customer onboarding, key rotation, support, suspension, and cancellation.
- Build a dashboard only if separately approved in the PRD.

Exit criteria: an external customer can onboard, authenticate, consume a measured plan, see usage, and be billed correctly under an approved commercial model.

## 10. Stage 6 — Production operations and launch

- Encrypted off-host backups with documented retention.
- Successful restore drill and recovery-time evidence.
- Monitoring and actionable alerts.
- Disk, database, queue, worker, and provider capacity monitoring.
- Deployment, rollback, migration, and incident runbooks.
- Security and operational review.
- Final Ubernie acceptance and a controlled external-customer pilot.

Exit criteria: every commercial GO criterion has evidence and an explicit owner sign-off.

## 11. Priority order for immediate execution

1. Finish the repository and deployment baseline audit.
2. Correct documentation to match the actual production Compose file and host.
3. Reconcile the schema against migrations and role/grant scripts.
4. Diagnose the production API-key HTTP 401 without exposing secrets.
5. Complete Ubernie's authenticated submit → worker execution → result retrieval flow.
6. Verify tenant isolation and runtime credential boundaries.
7. Verify backup/restore and worker recovery.
8. Approve Ubernie's structured business-data requirements.
9. Implement metering/limits and commercial packaging.
10. Complete operational and external-customer launch gates.

## 12. Known documentation drift to resolve

At the time of this audit:
- `docs/DEPLOYMENT.md` instructs use of `compose.production.yml`, while the production host procedure recorded for this project uses `compose.host-caddy.yml`.
- `docs/DEPLOYMENT_SECURITY.md` contains statements that the API is not deployed/exposed and that the adapter is not yet a deployed HTTP server; these conflict with the previously observed public HTTPS service and require careful rewrite based on current evidence.
- The README describes production as still requiring host/DNS provisioning, while a public HTTPS deployment was previously verified.
- `docs/POSTGRESQL.md` describes intended role boundaries; actual environment-variable placement and effective grants must be inspected on the host.
- The previously issued Ubernie key did not pass the first public API authentication attempt (HTTP 401); do not mark customer acceptance complete until a successful end-to-end test is recorded.

## 13. Commercial GO checklist

- [ ] Six authoritative documents approved and aligned with source.
- [ ] Public Ubernie API authentication passes.
- [ ] Ubernie job is durably submitted, executed, and retrieved.
- [ ] Structured business data meets approved quality criteria.
- [ ] Tenant isolation, key lifecycle, and scope enforcement pass.
- [ ] Runtime database credentials are least-privilege and correctly isolated.
- [ ] Worker restart/recovery and duplicate-execution tests pass.
- [ ] Worker egress and collection governance are verified.
- [ ] Shared quotas and usage metering are enforced.
- [ ] Pricing, plans, support, and payment process are approved and operational.
- [ ] Encrypted off-host backup and restore drill pass.
- [ ] Monitoring, alerts, rollback, and incident procedures are operational.
- [ ] External-customer pilot acceptance is recorded.

Commercial GO is prohibited while any critical security, tenant-isolation, data-loss, or backup/restore gate remains unverified.
