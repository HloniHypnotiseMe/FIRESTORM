# Security and responsible collection

FIRESTORM is intended for public information and systems where the operator has explicit authorization. It must not be used to bypass authentication, paywalls, CAPTCHAs, rate limits, robots directives, or technical access controls; harvest credentials; or collect private personal data without a lawful basis.

## Current safeguards
- HTTP and HTTPS only.
- Rejects embedded URL credentials, localhost, reserved internal hostnames, and non-global IP addresses.
- Resolves hostnames during shared preflight and rejects DNS answers containing any non-public address.
- HTTPX does not automatically follow redirects.
- Configurable HTTPX timeout and response-size limit.
- No cookies, browser profiles, or user credentials are imported.
- Scraped text is untrusted data.

## Important production limitation

DNS preflight is not connection-level DNS pinning. A hostname can change its DNS answer after validation (DNS rebinding/time-of-check/time-of-use), and remote providers such as Firecrawl and Apify resolve the target independently. Provider-managed redirects may also reach destinations that were not checked by FIRESTORM.

Do not expose FIRESTORM as a security boundary for arbitrary untrusted URLs. Before production use, enforce outbound network egress restrictions at the worker/container/network layer, pin and verify addresses for direct HTTP connections, and validate every redirect hop. For remote providers, use a strict destination allowlist or provider-side controls that prevent access to private and link-local networks.

## Secrets

Use environment variables or a secrets manager. Keep .env out of version control. Rotate any credential accidentally committed or exposed.
