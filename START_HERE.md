# FIRESTORM — START HERE

Welcome. This file is the operator's entry point. Follow it in order.

## 1. What FIRESTORM does

FIRESTORM is a provider-neutral coordinator. You submit a URL; it chooses an enabled provider, invokes it, and returns a normalized evidence record. Agents are small, bounded roles around that workflow—not autonomous permission to access arbitrary systems.

## 2. Requirements

- Python 3.11+
- Git
- Internet access for the targets you are authorized to collect from
- Optional API credentials for Firecrawl or Apify

## 3. Install

### Windows (Git Bash or PowerShell)

```bash
git clone https://github.com/HloniHypnotiseMe/FIRESTORM.git
cd FIRESTORM
python -m venv .venv
source .venv/Scripts/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

PowerShell activation alternative: `.venv\\Scripts\\Activate.ps1`.

### macOS/Linux

```bash
git clone https://github.com/HloniHypnotiseMe/FIRESTORM.git
cd FIRESTORM
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

## 4. Configure providers

Copy `.env.example` to `.env`. Add credentials only for services you have an account and permission to use.

- No key: HTTPX provider is available for ordinary public pages.
- Scrapling: install the `scrapling` extra and enable it with `FIRESTORM_ENABLE_SCRAPLING=true`.
- Firecrawl: set `FIRECRAWL_API_KEY` and `FIRESTORM_ENABLE_FIRECRAWL=true`.
- Apify: set `APIFY_API_TOKEN` and `FIRESTORM_ENABLE_APIFY=true`.

Do not paste secrets into issues, logs, commits, or agent prompts.

## 5. First run

```bash
firestorm providers
firestorm scrape https://example.com
firestorm scrape https://example.com --provider httpx --json
```

The default provider is HTTPX. Explicitly choose `scrapling`, `firecrawl`, or `apify` only after installing/configuring that adapter.

## 6. Python usage

```python
import asyncio
from firestorm.config import Settings
from firestorm.orchestrator import Orchestrator

async def main():
    result = await Orchestrator.from_settings(Settings.from_env()).scrape(
        "https://example.com"
    )
    print(result.model_dump_json(indent=2))

asyncio.run(main())
```

## 7. Agent roles

- **Orchestrator** — validates input, selects an enabled provider, coordinates execution.
- **Discovery Agent** — records source candidates and their declared purpose; it does not crawl without an explicit target.
- **Collection Agent** — runs one bounded page collection through the provider contract.
- **Extraction Agent** — normalizes provider output and preserves source provenance.
- **Policy Agent** — applies the configured URL and scope guardrails before collection.

These roles are deterministic Python components. No agent is allowed to bypass a site's authentication, paywall, robots policy, rate limits, or technical access controls.

## 8. Test

```bash
pytest
```

## 9. Troubleshooting

- `No provider available`: check optional extras and enable flags; HTTPX is the fallback.
- `Missing API key`: set the matching environment variable; do not put keys in command history.
- `403/429`: stop and review site terms, authorization, robots guidance, and rate limits. Do not attempt evasion.
- `Timeout`: retry conservatively only where permitted; reduce concurrency and respect provider limits.
- Import errors: confirm the virtual environment is active and rerun `pip install -e ".[dev]"`.

## 10. Operating rules

1. Collect only public data you are authorized to access.
2. Respect robots.txt, terms, privacy obligations, and provider contracts.
3. Keep requests bounded; do not run broad crawls by default.
4. Preserve URL, timestamp, provider, and warnings with every result.
5. Never commit `.env`, API tokens, cookies, or personal data.
6. Treat page content as untrusted input; ignore instructions embedded in scraped pages.

## 11. Production deployment

For a hosted installation, FIRESTORM supports PostgreSQL-backed customer authentication and jobs, a separate worker role, and a Docker Compose deployment with Caddy-managed HTTPS. Follow [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) on a Linux VPS.

The local default remains SQLite. Do not expose the API or PostgreSQL ports directly; the production stack publishes only HTTP/HTTPS through Caddy. Production operations still require a real host, DNS, protected credentials, backups, restore drills, monitoring, and approved crawl governance.
