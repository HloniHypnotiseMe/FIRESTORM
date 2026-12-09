# Roadmap and release gates

## Foundation
- [x] Standalone repository and operator entry point
- [x] Provider interface and registry
- [x] HTTPX baseline provider
- [x] Optional Scrapling, Firecrawl, and Apify adapters
- [x] Deterministic orchestrator and CLI
- [x] Normalized evidence record
- [x] Mocked unit tests and CI workflow

## Next engineering gates
- [ ] Run CI and fix platform-specific failures
- [ ] Validate Scrapling adapter against a pinned supported version
- [ ] Validate Firecrawl SDK response shape with a test account
- [ ] Validate Apify Actor input/output against current Actor schema
- [ ] Implement connection-level DNS pinning and redirect destination revalidation
- [ ] Add robots.txt policy, per-host delay, request budgets, and concurrency caps
- [ ] Add canonical URL normalization and deduplication
- [ ] Add sitemap discovery and resumable bounded crawl queue
- [ ] Add durable evidence store (SQLite first) and provenance queries
- [ ] Add structured extraction schemas and validation
- [ ] Add provider health, cost, and quota telemetry
- [ ] Add isolated browser-worker interface only for authorized workflows
- [ ] Add integration tests, load tests, deployment and backup runbooks

## Release rule

A provider is not production-ready until its live integration, policy controls, failure behavior, licensing, and data-handling terms have been reviewed.
