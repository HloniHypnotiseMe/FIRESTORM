"""Environment-backed configuration."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    enable_httpx: bool = True
    enable_scrapling: bool = False
    enable_firecrawl: bool = False
    enable_apify: bool = False
    firecrawl_api_key: str | None = None
    apify_api_token: str | None = None
    timeout_seconds: float = 20.0
    max_response_bytes: int = 2_000_000
    user_agent: str = "FIRESTORM/0.1"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            enable_httpx=os.getenv("FIRESTORM_ENABLE_HTTPX", "true").lower() == "true",
            enable_scrapling=os.getenv("FIRESTORM_ENABLE_SCRAPLING", "false").lower() == "true",
            enable_firecrawl=os.getenv("FIRESTORM_ENABLE_FIRECRAWL", "false").lower() == "true",
            enable_apify=os.getenv("FIRESTORM_ENABLE_APIFY", "false").lower() == "true",
            firecrawl_api_key=os.getenv("FIRECRAWL_API_KEY") or None,
            apify_api_token=os.getenv("APIFY_API_TOKEN") or None,
            timeout_seconds=float(os.getenv("FIRESTORM_TIMEOUT_SECONDS", "20")),
            max_response_bytes=int(os.getenv("FIRESTORM_MAX_RESPONSE_BYTES", "2000000")),
            user_agent=os.getenv("FIRESTORM_USER_AGENT", "FIRESTORM/0.1"),
        )
