# FIRESTORM Product Requirements Document

**Status:** Draft for owner approval  
**Authority:** Product scope and business acceptance criteria  
**Last reconciled:** 2026-12-17  
**Product:** FIRESTORM

## 1. Product definition

FIRESTORM is an API-first, provider-neutral web-intelligence collection and orchestration service. It accepts authorized public-web collection requests, schedules and executes jobs through configured collection providers, normalizes results, preserves provenance, and returns results to authenticated customer systems.

FIRESTORM is not merely a scraping script or a promise that every website can be collected. It is a managed service boundary around compliant collection, job execution, tenant security, data quality, operational reliability, and customer usage.

## 2. Business objective

Build a standalone service that can:
- Serve Ubernie as the first internal customer for discovering and collecting business information.
- Serve unrelated external businesses through the same secure multi-tenant platform.
- Expose stable, documented APIs rather than requiring customers to run FIRESTORM internally.
- Meter customer consumption and support a commercially sustainable paid service.
- Add collection providers without coupling customer integrations to one vendor.

## 3. Customers and users

### Initial customer
**Ubernie** is the first internal customer. Its initial use case is collecting authorized public business information to support its business-directory and related workflows.

### Future customers
Businesses and software teams that need authorized public-web data collection, extraction, normalization, and delivery through an API.

### Operational users
FIRESTORM operators responsible for tenant provisioning, credential lifecycle, service health, provider configuration, incident response, and usage oversight.

## 4. Core customer problem

Customers need reliable access to useful public-web information but do not want to independently build and operate:
- Provider integrations and provider selection.
- URL and target safety controls.
- Durable job queues and worker execution.
- Retry, timeout, cancellation, and recovery behaviour.
- Structured result delivery and provenance.
- Tenant-safe authentication and operational controls.

FIRESTORM centralizes these responsibilities behind a consistent service.

## 5. Product scope

### MVP / first commercial release
1. Tenant provisioning by trusted operators.
2. Individually revocable API keys with explicit scopes and secure one-time secret display.
3. Authenticated job submission, listing, retrieval, and cancellation.
4. Durable PostgreSQL-backed job and credential operation.
5. Separate API and worker runtime identities.
6. Provider-neutral execution with HTTPX as the initial enabled baseline.
7. Normalized result envelope including target URL, title/content or extracted data, provider metadata, timestamps, and warnings where available.
8. Safe URL validation, SSRF protections, request limits, timeouts, and response-size controls.
9. Tenant isolation on every customer-owned resource.
10. Operational health/readiness, logs, backups, recovery, and deployment procedures.
11. Usage measurement sufficient to establish per-tenant consumption before billing is enabled.

### Later commercial capabilities
- Customer self-service onboarding and dashboard.
- Paid plans, quotas, billing, invoices, and payment integration.
- Advanced extraction templates and business-specific schemas.
- Additional provider options subject to provider terms, destination controls, cost and reliability testing.
- Webhooks, scheduled collection, exports, and richer analytics only when validated by customer demand.

### Explicit non-goals
FIRESTORM will not provide CAPTCHA solving, stealth, paywall circumvention, credential harvesting, access-control bypass, or collection that violates applicable law, source terms, or provider agreements. It will not guarantee that every target is accessible or that source content is complete or accurate.

## 6. Product principles

- API-first, provider-neutral, tenant-isolated.
- Secure by default; deny access when identity or policy cannot be verified.
- Durable work and observable outcomes.
- Transparent provenance and explicit failure states.
- No silent provider switching or unreviewed cost exposure.
- Collect only data the customer is authorized to collect and use.
- Build only against an approved requirement and measurable acceptance test.

## 7. Customer journey

1. Operator creates a tenant.
2. Operator issues a scoped API key and transfers it through a secure channel.
3. Customer submits an authorized target URL and supported options.
4. API authenticates the key, derives tenant identity from the credential, validates the request and persists a job.
5. Worker claims and executes the job using an enabled provider.
6. Customer polls job status and retrieves the result.
7. Usage is recorded against the tenant for operational reporting and future billing.
8. Operator can revoke credentials, investigate failures, and manage tenant lifecycle.

## 8. Success measures

### First-customer acceptance
- Ubernie submits a job using the public HTTPS API with its own key.
- The job is persisted in PostgreSQL and processed by the worker.
- Ubernie retrieves the completed result using the same key.
- A different tenant cannot read, retrieve, or cancel that job.
- Invalid, expired, revoked, or insufficiently scoped keys are rejected.
- A representative authorized business-data collection produces a validated, usable record.

### Commercial readiness
- Tenant onboarding and key lifecycle are repeatable.
- Per-tenant usage can be measured and bounded.
- Provider costs and service limits are understood.
- Security, collection governance, backup restoration, monitoring, and incident procedures are verified.
- Pricing and payment terms are explicitly approved before charging customers.

No numeric availability, throughput, latency, or pricing commitment is made until baseline measurements and owner-approved service targets exist.

## 9. Open product decisions

These decisions must be resolved before the corresponding capabilities are built:
- Initial customer-facing product packaging and pricing.
- Which business fields Ubernie requires and its acceptance/quality rules.
- Whether customer self-service dashboard is required for the first paid release.
- Usage unit and quota model (requests, pages, records, compute/provider cost, or a defined combination).
- Retention periods, deletion workflow, and customer data export obligations.
- Support expectations and service-level commitments.
- Geographic and legal scope of the initial commercial service.

## 10. Acceptance authority

The product owner approves product scope, commercial assumptions, and customer acceptance criteria. Engineering evidence alone does not constitute commercial approval.
