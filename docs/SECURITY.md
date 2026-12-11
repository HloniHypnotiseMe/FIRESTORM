# Security and responsible collection

FIRESTORM is intended for public information and systems where the operator has explicit authorization. It must not be used to bypass authentication, paywalls, CAPTCHAs, rate limits, robots directives, or technical access controls; harvest credentials; or collect private personal data without a lawful basis.

## Current safeguards
- HTTP and HTTPS only.
- Rejects embedded URL credentials, localhost, reserved internal hostnames, and non-global IP addresses.
- Rejects target URLs longer than the configured character limit (default 2,048).
- Resolves hostnames during shared preflight and rejects DNS answers containing any non-public address.
- Applies an in-process rolling request budget per hostname (default 30 requests per 60 seconds).
- Limits concurrent requests per hostname within one process (default 2).
- HTTPX resolves all DNS answers, rejects any non-public answer, and connects directly to a selected validated IP while preserving the original HTTP Host and TLS SNI names.
- HTTPX disables environment proxies and does not automatically follow redirects.
- HTTPX enforces its configured timeout and response-size limit while streaming the response.
- HTTPX retries only explicitly classified transient transport failures and HTTP 408, 425, 429, and 5xx responses, using bounded exponential backoff. Permanent HTTP errors and policy/size failures are not retried.
- Each HTTPX retry consumes another per-host request-budget slot; backoff does not hold a concurrency slot.
- Per-provider circuit breakers open after a configurable number of exhausted transient failures (default 5), block requests during a cooldown (default 30 seconds), and permit one half-open probe. Permanent provider responses do not count as availability failures.
- Scrapling applies its configured request timeout, disables redirects/retries, and checks the body limit after download.
- Firecrawl configures the SDK request timeout, disables SDK retries, and checks the returned Markdown byte limit after the remote response is received.
- Apify configures supported SDK request timeout settings, disables SDK retries, bounds the Actor run, and checks the returned dataset item byte limit after receipt.
- Provider credentials are excluded from the default Settings representation. Normalized requested/final URLs, nested provider metadata, and warning strings redact common secret-bearing fields, inline credential assignments, bearer tokens, and URL user-info/query credentials. Provider SDK/transport exceptions are converted to sanitized errors.
- `.env` files are ignored by Git; credentials should be supplied through environment variables or a secrets manager.
- No cookies, browser profiles, or user credentials are imported.
- Scraped text is untrusted data.
- The SQLite job store rejects URLs containing recognized secret query parameters, sanitizes persisted failure text, and applies restrictive file permissions where supported. Stored job results may contain scraped content and must be protected with filesystem access controls and a defined retention policy.

## Important production limitation

The HTTPX adapter now pins its direct connection to a validated public IP, preventing a second DNS resolution from changing the destination between validation and connection. It preserves the original hostname for HTTP Host and TLS SNI, disables environment proxies, and rejects redirects rather than following unchecked destinations.

Connection-level DNS pinning applies only to direct HTTPX requests. Remote providers such as Firecrawl and Apify resolve targets independently and may follow redirects outside FIRESTORM's control. Shared orchestration DNS preflight does not constrain those provider-side network connections. Scrapling redirects are disabled, but its response-size check occurs after download. Firecrawl and Apify response-size checks also occur after their remote services have returned the result; these checks limit accepted output, not peak transport memory or remote processing.

Retry classification is currently implemented for HTTPX only. Firecrawl and Apify SDK retries remain disabled because retrying a remote Actor/job submission may create duplicate work or charges; provider-specific idempotency and billing behavior must be verified before enabling retries. Scrapling's internal retries are disabled. The orchestrator retries only a typed transient failure, never arbitrary provider exceptions. The default retry budget is two retries after the initial attempt, with a 0.5-second exponential backoff base and an 8-second cap. Configure with `FIRESTORM_MAX_RETRIES` and `FIRESTORM_RETRY_BACKOFF_SECONDS`.

The SQLite queue is a single-node persistence component, not a hosted multi-tenant queue. Atomic claims coordinate access through SQLite, but production deployments still need worker supervision and heartbeats/leases. Recovery must run only after the previous worker group is confirmed stopped. By default, interrupted HTTPX jobs may be requeued; interrupted remote-provider jobs are marked failed for manual review because their upstream operation may still be running or may already have incurred a charge. Running-job cancellation is cooperative: the current provider call is allowed to finish or time out, and its result is then discarded. Do not describe this as guaranteed cancellation of a remote provider operation.

The provider circuit breaker, request budget, and concurrency limiter are process-local. They reset when a process restarts and are not shared across workers or machines. Circuit breakers do not perform automatic provider failover; callers receive a clear circuit-open error and must explicitly choose another enabled provider. Deployments with multiple workers must enforce customer, account, and global budgets at a shared API gateway or distributed limiter. They reset when a process restarts and are not shared across workers or machines. Deployments with multiple workers must enforce customer, account, and global budgets at a shared API gateway or distributed limiter. These controls are not a substitute for upstream domain rate limits or robots.txt compliance.

Redaction is defense-in-depth for common credential patterns, not a guarantee that every secret format is detected. It applies to normalized URLs, nested metadata, warnings, and wrapped provider SDK/transport errors. Scraped page text is deliberately preserved as source content and is not scrubbed; operators must treat it as untrusted data. Credentials necessarily remain in process memory while requests execute. The current application has no application logging calls; if logging is introduced, it must log only sanitized, allowlisted fields and must never serialize Settings, request headers, raw SDK objects, or raw exceptions.

Do not expose FIRESTORM as a complete security boundary for arbitrary untrusted URLs. Enforce outbound network egress restrictions at the worker/container/network layer. For remote providers, use strict destination allowlists or provider-side controls that prevent access to private, loopback, link-local, and metadata networks. If redirect support is added in future, every hop must be resolved, validated, and pinned before it is requested.

The production deployment requirements, network boundaries, remote-provider caveats, future API authentication gate, and deployment acceptance tests are maintained in [DEPLOYMENT_SECURITY.md](DEPLOYMENT_SECURITY.md). These controls are not active until implemented and verified on the actual host.

## Secrets

Use environment variables or a secrets manager. Keep .env out of version control. Rotate any credential accidentally committed or exposed.
