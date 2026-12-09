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
- Unit tests for provider routing and target-policy checks; live provider integration tests remain pending.

## Quick start

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
firestorm providers
firestorm scrape https://example.com
```

## Configuration

Copy `.env.example` to `.env` and add only the provider keys you intend to use. Never commit secrets.

## Status

This is the first standalone foundation release. Live provider checks, DNS connection pinning, distributed execution, persistence, and production deployment remain explicit follow-up gates; see [docs/ROADMAP.md](docs/ROADMAP.md).

## License

MIT. Optional integrations remain subject to their own provider terms, SDK licenses, and API agreements. See [docs/PROVIDER-MATRIX.md](docs/PROVIDER-MATRIX.md).
