"""Provider construction and availability."""
from firestorm.config import Settings
from firestorm.providers.httpx_provider import HttpxProvider


def build_registry(settings: Settings) -> dict:
    providers = {}
    if settings.enable_httpx:
        providers["httpx"] = HttpxProvider(
            timeout=settings.timeout_seconds,
            max_bytes=settings.max_response_bytes,
            user_agent=settings.user_agent,
        )
    if settings.enable_scrapling:
        from firestorm.providers.scrapling_provider import ScraplingProvider
        providers["scrapling"] = ScraplingProvider(
            timeout=settings.timeout_seconds,
            max_bytes=settings.max_response_bytes,
        )
    if settings.enable_firecrawl and settings.firecrawl_api_key:
        from firestorm.providers.firecrawl_provider import FirecrawlProvider
        providers["firecrawl"] = FirecrawlProvider(\n            settings.firecrawl_api_key,\n            timeout=settings.timeout_seconds,\n            max_bytes=settings.max_response_bytes,\n        )
    if settings.enable_apify and settings.apify_api_token:
        from firestorm.providers.apify_provider import ApifyProvider
        providers["apify"] = ApifyProvider(\n            settings.apify_api_token,\n            timeout=settings.timeout_seconds,\n            max_bytes=settings.max_response_bytes,\n        )
    return providers
