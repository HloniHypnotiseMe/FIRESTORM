# FIRESTORM

**Provider-neutral web intelligence and scraping orchestration.**

FIRESTORM coordinates compliant public-web collection through interchangeable providers. It starts with a local HTTPX provider and optional Scrapling, Firecrawl, and Apify adapters. It normalizes results, records provenance, and exposes a CLI and Python API.

> FIRESTORM is an orchestration layer, not a promise that every target can or should be scraped. Use it only for sources you are authorized to access. It does not implement CAPTCHA solving, stealth, paywall circumvention, credential collection, or access-control bypass.

## Start here

**[START_HERE.md](START_HERE.md)** — installation, configuration, first run, agents, and troubleshooting.

## Current implementation

- Async provider contract and provider registry.
- HTTPX baseline provider (no vendor key required).
- Optional Scrapling, Firecrawl, and Apify adapters.
- Deterministic provider selection and explicit provider override.
- Structured result model with URL, title, text, metadata, provider, timestamp, and warnings.
- JSON output CLI.
- Shared URL/DNS preflight, HTTPX connection pinning, and redirect rejection.
- Configurable URL length bounds, per-host rolling request budgets, and per-host concurrency caps (in-process).
- Bounded exponential retries for explicitly transient HTTPX failures; retries are individually rate-budgeted.
- Unit tests for provider routing, retry behavior, and target-policy checks; live provider integration tests remain pending.

## Quick start

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
firestorm providers
firestorm scrape https://example.com
```

## Configuration

Copy `.env.example` to `.env` and add only the provider keys you intend to use. Never commit secrets.

Retry defaults: two retries after the initial HTTPX attempt, with a 0.5-second exponential backoff base. Configure using `FIRESTORM_MAX_RETRIES` and `FIRESTORM_RETRY_BACKOFF_SECONDS`. Remote SDK retries remain disabled pending idempotency and billing review.

## Status

The foundation and initial Stage 1 safeguards are implemented and covered by automated tests. Stage 2 retry handling has started; durable queues, job tracking, provider health/failover, and load testing remain open. Authentication, per-customer authorization, distributed quotas, provider-side SSRF/egress enforcement, compliance governance, persistence, and production deployment remain follow-up gates; see [docs/ROADMAP.md](docs/ROADMAP.md).

## License

MIT. Optional integrations remain subject to their own provider terms, SDK licenses, and API agreements. See [docs/PROVIDER-MATRIX.md](docs/PROVIDER-MATRIX.md).
