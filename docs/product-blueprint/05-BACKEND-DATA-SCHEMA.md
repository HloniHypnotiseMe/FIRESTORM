# FIRESTORM Backend Schema and Data Ownership

**Status:** Draft; reconcile against migrations before schema approval  
**Authority:** Persistence model, ownership, access, and data lifecycle  
**Last reconciled:** 2026-12-17

## 1. Source of truth

The actual PostgreSQL migrations and runtime store implementations are authoritative for the deployed schema. This document describes the known logical model from current PostgreSQL documentation and must be reconciled against every migration before it is treated as a complete physical schema specification.

Do not add columns, indexes, constraints, or tables based only on this conceptual document.

## 2. Known logical entities

### tenants
Represents one customer organization/account.

Known responsibilities:
- Stable tenant/account identifier.
- Tenant name and lifecycle metadata as implemented.
- Parent ownership boundary for customer jobs and API keys.

Physical columns and constraints: **verify from migrations**.

### api_keys
Represents an individually revocable customer credential.

Known responsibilities:
- Key identifier.
- Tenant association.
- Cryptographic digest of secret material; never plaintext secret.
- Label/description.
- Explicit scopes.
- Creation, expiry, revocation/active lifecycle metadata as implemented.

Physical columns, digest format, and constraints: **verify from migrations and auth code**.

### jobs
Represents one durable collection operation.

Known responsibilities:
- Stable job identifier.
- Tenant ownership.
- Target URL and provider/options as allowed by request contract.
- State and timestamps.
- Worker lease/fencing metadata.
- Result, failure information, and execution metadata as implemented.

Physical columns and result serialization: **verify from migrations and job-store code**.

## 3. Relationships

Conceptual relationships:
- One tenant has many API keys.
- One tenant has many jobs.
- Each API key belongs to exactly one tenant.
- Each job belongs to exactly one tenant.
- A verified API-key principal determines tenant identity for customer operations.

Foreign-key names, deletion behaviour, and uniqueness constraints must be read from migrations before approval.

## 4. Database roles and trust boundaries

| Role | Purpose | Required boundary |
|---|---|---|
| `firestorm_api` | Customer API runtime | NOSUPERUSER, NOBYPASSRLS; no direct admin table access |
| `firestorm_worker` | Cross-tenant job queue execution | Dedicated worker-only credential; BYPASSRLS only where required by queue design |
| `firestorm_admin` | Trusted tenant/key administration | One-off operator use; never in persistent public API or worker |
| `firestorm_migrator` | Schema migrations | Schema ownership/migration privileges; not used by normal runtime |

The actual deployed grants, role attributes, connection targets, and environment-variable placement must be verified on the VPS. Documentation is not evidence of runtime isolation.

## 5. Row-level security

- RLS is enabled and forced on tenant-owned jobs as described by the PostgreSQL runtime documentation.
- API operations set tenant context transaction-locally from the verified principal.
- Queries also include explicit tenant predicates.
- The customer API role must not bypass RLS.
- Worker cross-tenant queue access is a privileged system capability and must remain confined to the worker process.
- Tests must prove that missing tenant context returns no customer data and that one tenant cannot access another tenant's jobs.

## 6. Credential lifecycle

1. Generate high-entropy secret.
2. Persist only approved digest and metadata.
3. Display plaintext only once.
4. Authenticate using safe digest verification.
5. Enforce key status, expiry, and scopes on every request.
6. Support individual revocation and replacement.
7. Never log, export, or include plaintext secrets in support artifacts.

## 7. Job lifecycle and worker consistency

The physical state machine must be confirmed from source and tests. Logical states include queued, running, succeeded, failed, and cancelled, with any recovery/manual-review states documented explicitly.

Worker correctness requirements:
- Atomic claim.
- Lease owner and lease version.
- Heartbeat and lease expiry.
- Fenced completion/failure/cancellation.
- No stale worker may overwrite a newer lease owner's result.
- Recovery must not duplicate non-idempotent remote provider work.
- Persisted result must remain tenant-scoped on retrieval.

## 8. Data lifecycle and privacy

Before commercial release, define and implement:
- Retention for raw page content, normalized results, errors, and logs.
- Customer deletion and export behaviour.
- Backup retention and secure disposal.
- Treatment of personal information encountered in public sources.
- Data minimization and access audit requirements.
- Whether result payloads contain only extracted fields or full page text.

No retention duration is approved by this document.

## 9. Usage and billing data (planned)

Usage metering is required before charging customers. The exact event model is not yet verified or approved.

Candidate dimensions to evaluate:
- Tenant ID.
- Job ID.
- Provider.
- Request/attempt count.
- Page/record count where applicable.
- Execution duration and outcome.
- Provider cost where known.
- Event timestamp and idempotency key.

Do not charge customers from unverified estimates. Billing ledger, plan tables, invoices, and payment references are future schema additions requiring a separate approved migration design.

## 10. Schema approval checklist

- [ ] Inventory every migration in order.
- [ ] Map physical columns, types, defaults, nullability, indexes, and constraints.
- [ ] Map foreign keys and deletion rules.
- [ ] Verify RLS policies and functions, including security-definer search paths and grants.
- [ ] Verify all four role attributes and effective grants.
- [ ] Confirm API cannot read tenant/key tables directly if the function boundary is intended.
- [ ] Confirm worker has only necessary privileged access.
- [ ] Test cross-tenant reads, writes, cancellation, and missing tenant context.
- [ ] Approve retention, deletion, export, and backup policy.
- [ ] Add usage metering schema only after the commercial usage unit is approved.
