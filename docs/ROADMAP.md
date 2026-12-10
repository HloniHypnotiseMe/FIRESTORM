# Roadmap and release gates

## Foundation
- [x] Standalone repository and operator entry point
- [x] Provider interface and registry
- [x] HTTPX baseline provider
- [x] Optional Scrapling, Firecrawl, and Apify adapters
- [x] Deterministic orchestrator and CLI
- [x] Normalized evidence record
- [x] Mocked unit tests and CI workflow

## Stage 1 — security and safeguards
- [x] Shared URL and DNS preflight validation
- [x] HTTPX connection-level DNS pinning and redirect rejection
- [x] Provider timeout and retry configuration
- [x] URL length bounds
- [x] Per-host in-process request budgets and concurrency caps
- [ ] Authentication and per-customer authorization (required before exposing a network service; design gate documented in [deployment security baseline](DEPLOYMENT_SECURITY.md))
- [x] Exclude provider credentials from Settings representations; redact common secrets in normalized URLs, nested metadata, warnings, and wrapped provider errors
- [x] Review current logging surface (no application logging calls); document safe logging requirements before logging is introduced
- [ ] Provider-specific SSRF and outbound egress controls at deployment boundary (implementation and host verification pending; see [deployment security baseline](DEPLOYMENT_SECURITY.md))
- [x] Security regression coverage for SSRF target validation, DNS failures, URL bounds, HTTPX redirects/response caps, and secret redaction

## Remaining stages
- [ ] Stage 2: retry policies, queues, job tracking/cancellation, provider health/failover, load tests
- [ ] Stage 3: robots.txt, crawl governance, domain scope, audit trails, retention
- [ ] Stage 4: structured extraction, deduplication, normalization, provenance and freshness
- [ ] Stage 5: multi-tenancy, API credentials, customer quotas, metering, billing and dashboards
- [ ] Stage 6: CI/CD, observability, alerts, backups, disaster recovery, SLOs and launch runbooks

## Release rule

A provider is not production-ready until its live integration, policy controls, failure behavior, licensing, and data-handling terms have been reviewed.
