"""In-process per-host request budgets and concurrency controls."""
import asyncio
import time
from collections import deque
from contextlib import asynccontextmanager
from urllib.parse import urlparse


class HostRequestLimiter:
    """Apply a rolling request budget and concurrency cap per hostname.

    State is process-local. Multi-worker deployments must enforce shared limits
    at an API gateway or with a distributed limiter.
    """

    def __init__(self, requests_per_minute: int = 30, max_concurrent_per_host: int = 2):
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be greater than zero")
        if max_concurrent_per_host <= 0:
            raise ValueError("max_concurrent_per_host must be greater than zero")
        self.requests_per_minute = requests_per_minute
        self.max_concurrent_per_host = max_concurrent_per_host
        self._semaphores: dict[str, asyncio.Semaphore] = {}
        self._windows: dict[str, deque[float]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    @asynccontextmanager
    async def limit(self, url: str):
        host = (urlparse(url).hostname or "").lower()
        if not host:
            raise ValueError("A hostname is required for request limiting")

        semaphore = self._semaphores.setdefault(
            host, asyncio.Semaphore(self.max_concurrent_per_host)
        )
        lock = self._locks.setdefault(host, asyncio.Lock())
        window = self._windows.setdefault(host, deque())

        async with semaphore:
            async with lock:
                now = time.monotonic()
                while window and now - window[0] >= 60:
                    window.popleft()
                if len(window) >= self.requests_per_minute:
                    await asyncio.sleep(60 - (now - window[0]))
                    now = time.monotonic()
                    while window and now - window[0] >= 60:
                        window.popleft()
                window.append(now)
            yield
