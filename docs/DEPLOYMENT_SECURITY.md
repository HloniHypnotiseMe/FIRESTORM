# Production deployment security baseline

## Target deployment

This baseline is for the FIRESTORM production deployment on Contabo Cloud VPS 8 (Node 01), using Docker Compose, Caddy for inbound HTTPS, Cloudflare for DNS/proxy, and private PostgreSQL where persistence is required.

The repository now includes a FastAPI customer API (`firestorm serve`) with bearer-key authentication and tenant-scoped job endpoints. It is an application implementation milestone, not a production Compose deployment. SQLite remains a local job-persistence component only; the production shared-state design remains private PostgreSQL with migrations, access controls, backups, and tested recovery. Do not expose the SQLite file or treat it as the multi-tenant production database. Deployment controls are not considered active merely because this document exists.

## Network boundaries

### Inbound

- Expose only TCP 80 and 443 on the VPS public interface for Caddy (HTTP redirect and HTTPS).
- Do not publish FIRESTORM API, worker, Redis, or PostgreSQL ports to the public host interface.
- Keep PostgreSQL on a private Docker network with no public port mapping.
- Bind internal service listeners to the container interface needed by the Compose network, not to a host-published port.
- Restrict SSH to operator-approved source addresses where operationally practical; use key-based access and disable password login after confirming key access.
- Cloudflare proxying and TLS do not replace origin firewall rules. Permit only the intended inbound web path and explicitly manage origin access.

### Outbound worker egress

FIRESTORM workers process untrusted target URLs. Enforce egress policy outside the Python process, at the VPS firewall/container network boundary:

1. Deny worker connections to loopback, private, link-local, carrier-grade NAT, multicast, reserved, and otherwise non-public IPv4 destinations.
2. Apply equivalent deny rules to IPv6, including loopback, unique-local, link-local, multicast, and non-global ranges. Do not leave IPv6 as an unfiltered alternate route.
3. Explicitly deny cloud/container metadata endpoints, including 169.254.169.254, and the VPS's own management/private service addresses.
4. Permit DNS only to the configured resolver(s); prevent workers from reaching host-local administrative services.
5. Permit worker access to public Internet destinations only as required by the product's authorized collection use case. Keep provider control-plane/API traffic separate from arbitrary target traffic where the network design allows it.
6. Segment PostgreSQL and other internal services. If a worker must reach a private database, allow only the exact database destination and port; never broadly allow private address ranges to make that connection work.
7. Apply the policy to the actual Docker worker source addresses/interfaces after Docker networking is enabled. Validate the effective packet path; do not assume host INPUT rules also filter forwarded container traffic.
8. Make the policy persistent across reboot and Docker restart, and test that it fails closed if firewall setup fails.

A host-level deny policy is a second layer, not a replacement for application validation. HTTPX currently pins its direct connection to a validated public IP and rejects redirects. Scrapling's and remote providers' destination resolution is not pinned by FIRESTORM.

## Remote provider limitation

Firecrawl and Apify perform target fetching from their own infrastructure. A firewall on the Contabo VPS can restrict FIRESTORM's connection to those provider APIs, but it cannot filter the provider's internal connection to the target website.

Before enabling either remote provider for untrusted customer-supplied URLs, verify and configure provider-side destination restrictions that block private, loopback, link-local, metadata, and other non-public networks, including redirect destinations. If the provider cannot demonstrate those controls, do not offer that provider for arbitrary customer URLs. Keep it disabled for that workload or restrict it to a vetted destination allowlist.

Scrapling runs locally, but its current response-size check is post-download. Keep it behind the same worker egress firewall and do not treat the post-download check as a transport memory limit.

## API credential foundation

The local `firestorm.auth.APIKeyStore` provides tenant records and high-entropy, individually revocable API keys. It stores only SHA-256 digests, returns each plaintext key once, and supports explicit job scopes and optional expiry. The `firestorm.service.TenantJobService` is the framework-neutral customer-operation boundary: it authenticates every operation, derives tenant identity from the credential, and scopes job creation, listing, retrieval/results, and cancellation. The `firestorm accounts` CLI remains a trusted local-operator provisioning tool. This is not a deployed HTTP server; a future adapter must map service errors to safe HTTP responses and must never accept tenant identity from customer input.

## Future API authentication boundary

The CLI is a trusted local operator interface, not a customer authentication system. The HTTP adapter now enforces bearer authentication on every customer job endpoint. `/health` is the only unauthenticated route. It binds to loopback by default. Before exposing it beyond a trusted local environment:

- Require authentication on every non-health endpoint; fail closed when auth configuration is missing.
- Use high-entropy, individually revocable API credentials. Store only a cryptographic hash of each credential, never the plaintext secret.
- Resolve each credential to one tenant and enforce tenant ownership on every job, result, and resource lookup. Never accept a tenant ID from the request body as proof of identity.
- Enforce explicit scopes (at minimum job creation and job/result reading) and deny by default.
- Apply per-tenant request, concurrency, and usage quotas at the API boundary or shared limiter; the current in-process hostname limiter is not a distributed customer quota.
- Redact credentials from logs, errors, URLs, and telemetry. Return a secret only once at creation/rotation.
- Require TLS at Caddy, restrict direct access to the application container, and trust forwarded headers only from the known reverse proxy.
- [x] Add tests for missing credentials, scope denial, cross-tenant access, unsafe targets, and request-body limits.
- [ ] Add shared/distributed quota enforcement and metering.
- [ ] Complete production PostgreSQL migration and tenant-isolation acceptance tests.
- [ ] Verify trusted reverse-proxy configuration, TLS, direct-container access restrictions, and deployment egress controls.

Do not expose the API until these controls and their tests are implemented. Do not treat Cloudflare Access or an unverified proxy header as a substitute for application-level tenant authorization.

## Deployment acceptance tests

Run these from the deployed worker/container and from an external machine as appropriate. Record the results in the deployment runbook:

- [ ] Public authorized target succeeds through the intended provider.
- [ ] Loopback, private IPv4, link-local, metadata, multicast, and reserved IPv4 destinations are unreachable from the worker.
- [ ] IPv6 loopback, private/unique-local, link-local, multicast, and non-global destinations are unreachable; alternatively IPv6 is disabled at the worker boundary.
- [ ] Redirects cannot reach a blocked destination. Test direct HTTPX behavior and provider-side behavior independently.
- [ ] Worker cannot connect to host management ports or PostgreSQL except the one explicitly allowed private database endpoint, if required.
- [ ] Public scan confirms only intended inbound ports are exposed.
- [ ] Firewall policy survives VPS reboot and Docker restart.
- [ ] A firewall/service startup failure prevents the worker from accepting jobs.
- [ ] Remote-provider destination restrictions are evidenced by provider configuration and a controlled test, not assumed from local DNS preflight.

## Release gate

Stage 1 remains open until the deployment boundary is implemented and tested on the actual Contabo host, and the API is backed by the production shared database, quotas, TLS/reverse-proxy controls, and verified egress restrictions. The current API must remain loopback-only or otherwise isolated until those gates pass. Documentation alone does not satisfy them.
