"""Environment-backed configuration."""
import os
from dataclasses import dataclass, field

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    enable_httpx: bool = True
    enable_scrapling: bool = False
    enable_firecrawl: bool = False
    enable_apify: bool = False
    firecrawl_api_key: str | None = field(default=None, repr=False)
    apify_api_token: str | None = field(default=None, repr=False)
    database_url: str | None = field(default=None, repr=False)
    migration_database_url: str | None = field(default=None, repr=False)
    worker_database_url: str | None = field(default=None, repr=False)
    admin_database_url: str | None = field(default=None, repr=False)
    timeout_seconds: float = 20.0
    max_response_bytes: int = 2_000_000
    max_url_length: int = 2048
    requests_per_minute_per_host: int = 30
    max_concurrent_per_host: int = 2
    max_retries: int = 2
    retry_backoff_seconds: float = 0.5
    provider_failure_threshold: int = 5
    provider_cooldown_seconds: float = 30.0
    user_agent: str = "FIRESTORM/0.1"

    def __post_init__(self):
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than zero")
        if self.max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        if self.retry_backoff_seconds <= 0:
            raise ValueError("retry_backoff_seconds must be greater than zero")
        if self.provider_failure_threshold < 1:
            raise ValueError("provider_failure_threshold must be at least one")
        if self.provider_cooldown_seconds <= 0:
            raise ValueError("provider_cooldown_seconds must be greater than zero")
        for name in (
            "max_response_bytes",
            "max_url_length",
            "requests_per_minute_per_host",
            "max_concurrent_per_host",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be greater than zero")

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
            database_url=os.getenv("FIRESTORM_DATABASE_URL") or None,
            migration_database_url=os.getenv("FIRESTORM_MIGRATION_DATABASE_URL") or None,
            worker_database_url=os.getenv("FIRESTORM_WORKER_DATABASE_URL") or None,
            admin_database_url=os.getenv("FIRESTORM_ADMIN_DATABASE_URL") or None,
            timeout_seconds=float(os.getenv("FIRESTORM_TIMEOUT_SECONDS", "20")),
            max_response_bytes=int(os.getenv("FIRESTORM_MAX_RESPONSE_BYTES", "2000000")),
            max_url_length=int(os.getenv("FIRESTORM_MAX_URL_LENGTH", "2048")),
            requests_per_minute_per_host=int(
                os.getenv("FIRESTORM_REQUESTS_PER_MINUTE_PER_HOST", "30")
            ),
            max_concurrent_per_host=int(
                os.getenv("FIRESTORM_MAX_CONCURRENT_PER_HOST", "2")
            ),
            max_retries=int(os.getenv("FIRESTORM_MAX_RETRIES", "2")),
            retry_backoff_seconds=float(
                os.getenv("FIRESTORM_RETRY_BACKOFF_SECONDS", "0.5")
            ),
            provider_failure_threshold=int(
                os.getenv("FIRESTORM_PROVIDER_FAILURE_THRESHOLD", "5")
            ),
            provider_cooldown_seconds=float(
                os.getenv("FIRESTORM_PROVIDER_COOLDOWN_SECONDS", "30")
            ),
            user_agent=os.getenv("FIRESTORM_USER_AGENT", "FIRESTORM/0.1"),
        )
