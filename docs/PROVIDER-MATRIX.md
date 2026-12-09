# Provider matrix

| Provider | Mode | Credentials | Intended use | Current validation |
|---|---|---:|---|---|
| HTTPX | Local | No | Simple public HTML/text fetch | Unit-level contract; live network checks pending |
| Scrapling | Local optional | No | Structured extraction where permitted | Adapter added; compatibility/live tests pending |
| Firecrawl | Managed API | Yes | Managed scrape and markdown extraction | Adapter added; credentials/live test pending |
| Apify | Managed API | Yes | Actor execution and dataset retrieval | Adapter added; actor schema/live test pending |

## Selection

FIRESTORM selects Firecrawl, then Apify, then Scrapling, then HTTPX when multiple providers are enabled. An explicit provider selection overrides this order. HTTPX is the default when no optional adapter is enabled.

## Evaluation gates

Before enabling a provider in production, verify current API documentation, pricing, quotas, data retention, regional processing, terms, SDK license, and whether the collection method is authorized for the target. Never assume a catalogue entry is free or permitted for every target.

The account's scraping-apis-for-devs and public-apis repositories are discovery catalogues, not evidence that every listed endpoint is operational, safe, licensed for our use, or directly accessible. Verify each candidate before onboarding.
