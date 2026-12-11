# Provider matrix

| Provider | Execution model | Request/retry behaviour in this adapter | Duplicate-work / billing risk | Current failover eligibility |
|---|---|---|---|---|
| HTTPX | Direct outbound HTTP GET from the FIRESTORM worker | Bounded retries are enabled only for explicitly classified HTTPX transport failures and selected transient status codes. Redirects are rejected. | No managed scraping job is created, but a retry can repeat a target request. GET is intended to be safe, yet FIRESTORM cannot guarantee that every target has no side effects. | Eligible for the existing local recovery allowlist only. This is not blanket approval for cross-provider failover. |
| Scrapling | Direct outbound request from the FIRESTORM worker | Adapter passes `retries=0`, disables redirects, and checks response size after download. | No managed provider job is created. A second attempt still repeats a target request; live compatibility and request semantics have not been acceptance-tested. | Not currently allowlisted for automatic recovery or failover. |
| Firecrawl | Managed remote API request | SDK is called with `max_retries=0`; adapter has no FIRESTORM idempotency key or durable remote-operation reconciliation. | A timeout or lost response may leave the remote outcome unknown. Duplicate execution and billing semantics have not been verified. | Not eligible. Interrupted jobs fail for operator review. |
| Apify | Managed Actor run followed by dataset retrieval | Adapter calls `actor.call()` to create a run, then reads one dataset item. No FIRESTORM idempotency key or remote-run reconciliation is implemented. | Re-submission can create another Actor run and may incur duplicate work or charges. | Not eligible. Interrupted jobs fail for operator review. |

## Selection

FIRESTORM selects Firecrawl, then Apify, then Scrapling, then HTTPX when multiple providers are enabled. An explicit provider selection overrides this order. HTTPX is the default when no optional adapter is enabled.

This is a selection preference, not health-aware failover. A provider is never silently substituted after a request fails. Providers can have different extraction behaviour, output formats, coverage, latency, terms, and costs; a fallback is not necessarily equivalent to the requested execution.

## Retry, recovery, and failover policy

- A retry repeats work against the same provider. A failover starts work through a different provider. These are separate decisions and must have separate safety policies.
- The durable worker recovery allowlist currently defaults to HTTPX only. Do not add another provider merely because its adapter makes HTTP requests; first verify its semantics, cancellation behaviour, duplicate-request impact, and tests.
- Firecrawl and Apify remain fail-closed after interrupted jobs. A local timeout, worker crash, or lost response does not establish that the remote operation was cancelled or never billed.
- Do not automatically fail over from a managed provider until the upstream operation can be reconciled (for example, by a documented idempotency key or a durable remote run identifier that can be queried after interruption).
- Even when execution is technically repeatable, only fail over when the customer has authorized the alternate provider, its data-processing terms and region are acceptable, the target is permitted, and any cost impact is within the customer's configured policy.
- Preserve the requested provider and actual provider in job history and audit records. Never silently change provider for a customer request that explicitly pins one.

## Evidence still required

Before changing any provider's retry or failover eligibility, review current official provider documentation and account terms for idempotency, run creation, status lookup, cancellation, billing, data retention, and regional processing. Then add integration/contract tests for timeout-after-submit, worker interruption, duplicate submission, cancellation, and recovery. The adapter code and mocked unit tests alone do not establish upstream billing or idempotency guarantees.

## Production evaluation gates

Before enabling a provider in production, verify current API documentation, pricing, quotas, data retention, regional processing, terms, SDK license, outbound destination restrictions, and whether the collection method is authorized for the target. Never assume a catalogue entry is free or permitted for every target.

The account's scraping-apis-for-devs and public-apis repositories are discovery catalogues, not evidence that every listed endpoint is operational, safe, licensed for our use, or directly accessible. Verify each candidate before onboarding.
