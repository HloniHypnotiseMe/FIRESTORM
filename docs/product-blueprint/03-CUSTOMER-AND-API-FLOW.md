# FIRESTORM Customer and API Flow

**Status:** Draft for product and engineering approval  
**Authority:** Customer journeys, API interactions, and operational flows  
**Last reconciled:** 2026-12-17

## 1. Scope

FIRESTORM is API-first. This document defines the initial customer-facing API journey and trusted operator workflows. A graphical customer dashboard is not assumed to be part of the first release.

## 2. Actors

- **Customer system:** Ubernie initially; later external tenant applications.
- **FIRESTORM API:** validates credentials, authorizes operations, validates targets, and persists jobs.
- **Worker:** claims and executes jobs.
- **Provider:** performs the authorized collection operation.
- **Operator:** creates tenants, issues/revokes keys, monitors service, and handles incidents.

## 3. Tenant onboarding flow

1. Operator verifies the customer and approves the use case and permitted data sources.
2. Operator creates a tenant using the trusted account-provisioning command.
3. Operator issues an individually revocable key with only the required scopes and expiry policy.
4. Plaintext key is shown once. Operator transfers it through a secure channel; it must not enter chat, Git, logs, or tickets.
5. Customer stores the key in its secret manager.
6. Customer makes a low-risk authenticated test request.
7. Operator confirms tenant identity, key status, scopes, and initial usage.
8. Customer integration is marked enabled only after acceptance tests pass.

## 4. Job submission flow

**Request:** `POST /v1/jobs`

Initial request shape:
```json
{
  "url": "https://example.com",
  "provider": "httpx"
}
```

The provider field is optional only where the API contract explicitly permits default provider selection. Supported provider names must be returned by the deployed configuration/documentation; do not assume a provider is enabled because its adapter exists.

Processing:
1. Receive request over HTTPS.
2. Authenticate bearer key.
3. Resolve tenant identity and scopes from verified credential.
4. Require `jobs:write`.
5. Validate JSON shape, URL scheme/length, target policy, and allowed options.
6. Persist a tenant-owned queued job in PostgreSQL.
7. Return an accepted response with job identifier and initial state only after durable persistence succeeds.
8. Worker claims the job using an atomic claim operation and lease.
9. Worker executes the configured provider within time, size, egress, and collection-policy limits.
10. Persist terminal result/failure using lease fencing.
11. Record usage facts for later reporting and billing.

The API must not trust a tenant ID supplied by the customer.

## 5. Job status and result retrieval

**List:** `GET /v1/jobs`  
**Retrieve:** `GET /v1/jobs/{job_id}`

1. Authenticate the same or another valid key belonging to the same tenant.
2. Require `jobs:read`.
3. Apply tenant scope in the database transaction and query.
4. Return only that tenant's job metadata and result fields permitted by the API contract.
5. A job belonging to another tenant must not be disclosed; use a non-enumerating response such as 404 as specified by the API contract.

Job states must be documented from the actual state machine. Expected conceptual states include queued, running, succeeded, failed, and cancelled; implementation-specific intermediate/recovery states must be captured from source and tests before final API contract approval.

## 6. Cancellation flow

**Cancel:** `DELETE /v1/jobs/{job_id}`

1. Authenticate and require `jobs:cancel`.
2. Resolve the job within the authenticated tenant only.
3. Apply the documented cancellation transition.
4. Worker observes cancellation cooperatively.
5. In-flight provider calls may finish or time out; results must be discarded when cancellation wins according to the state machine.
6. Return the documented resulting state.
7. A customer must not cancel another tenant's job.

## 7. Authentication and error flows

Reject:
- Missing or malformed bearer token.
- Unknown, revoked, expired, or disabled key.
- Key without the required scope.
- Invalid JSON or unsupported fields.
- Unsafe target URL or prohibited destination.
- Resource not owned by the authenticated tenant.
- Requests exceeding configured body, rate, concurrency, or quota limits.

Error responses must not disclose whether another tenant's resource exists, key hashes, database details, or internal secrets.

## 8. Operator flows

### Provision tenant/key
- Use trusted operator-only process and administrator database credential.
- Create tenant.
- Issue scoped key.
- Store/transmit secret securely.
- Verify key metadata without printing secret material.

### Rotate or revoke key
- Issue replacement key with least privilege.
- Transfer and validate replacement securely.
- Revoke old key.
- Confirm old key is rejected and new key works.
- Record operator action without recording plaintext secrets.

### Incident response
- Identify affected tenant/job/provider using safe identifiers.
- Stop or restrict the relevant workload if necessary.
- Preserve relevant logs while redacting secrets.
- Revoke compromised keys.
- Restore service only after validation and record the incident.

## 9. Ubernie first-customer acceptance journey

1. Ubernie holds a production key with approved scopes.
2. Ubernie submits an authorized public URL through `https://firestorm-api.c6group.co.za/v1/jobs`.
3. API returns accepted response and job ID.
4. PostgreSQL shows a tenant-owned job without exposing other tenant records.
5. Worker processes the job using an enabled provider.
6. Job reaches a successful terminal state and contains the expected result.
7. Ubernie retrieves the result using its key.
8. A second tenant cannot list, retrieve, or cancel the Ubernie job.
9. Invalid/revoked key and insufficient scope tests fail closed.
10. Evidence is recorded without storing the API secret.

The known earlier public test returned HTTP 401. This flow is not considered accepted until rerun successfully against the current production release.

## 10. Future dashboard flow (not MVP commitment)

If a dashboard is approved later, expected areas may include:
- Sign-in and organization context.
- API key management (secret shown only at creation/rotation).
- Job list, filters, status, and result viewer.
- Usage and quota view.
- Integration documentation and support information.
- Operator-only tenant and service operations, separated from customer permissions.

Dashboard pages, roles, and workflows require a separate approved scope before implementation.
