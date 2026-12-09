# Security and responsible collection

FIRESTORM is intended for public information and systems where the operator has explicit authorization. It must not be used to bypass authentication, paywalls, CAPTCHAs, rate limits, robots directives, or technical access controls; harvest credentials; or collect private personal data without a lawful basis.

## Current safeguards
- HTTP and HTTPS only.
- Rejects localhost and non-global IP addresses during preflight.
- HTTPX does not automatically follow redirects.
- Configurable timeout and response-size limit.
- No cookies, browser profiles, or user credentials are imported.
- Scraped text is untrusted data.

## Important limitation

The HTTPX provider currently performs DNS validation before the HTTP request but does not pin the validated address to the actual socket connection. This leaves a DNS-rebinding/time-of-check/time-of-use gap. Do not expose this provider as a security boundary or use it against untrusted arbitrary URLs in production until connection-level address pinning and redirect revalidation are implemented and tested.

Provider-specific adapters may have different network behavior. Apply equivalent URL, redirect, scope, timeout, size, and rate controls before production use.

## Secrets

Use environment variables or a secrets manager. Keep .env out of version control. Rotate any credential accidentally committed or exposed.
