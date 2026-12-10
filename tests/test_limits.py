import asyncio
from typing import ClassVar

import pytest

from firestorm.limits import HostRequestLimiter


@pytest.mark.asyncio
async def test_limiter_caps_concurrent_requests_per_host():
    limiter = HostRequestLimiter(requests_per_minute=20, max_concurrent_per_host=1)
    active = 0
    peak = 0

    async def request():
        nonlocal active, peak
        async with limiter.limit("https://example.com/page"):
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0)
            active -= 1

    await asyncio.gather(*(request() for _ in range(5)))

    assert peak == 1


@pytest.mark.asyncio
async def test_limiter_uses_independent_budgets_per_host():
    limiter = HostRequestLimiter(requests_per_minute=1, max_concurrent_per_host=1)

    async with limiter.limit("https://one.example/page"):
        pass
    async with limiter.limit("https://two.example/page"):
        pass


def test_limiter_rejects_invalid_limits():
    with pytest.raises(ValueError, match="requests_per_minute"):
        HostRequestLimiter(requests_per_minute=0)
    with pytest.raises(ValueError, match="max_concurrent_per_host"):
        HostRequestLimiter(max_concurrent_per_host=0)


@pytest.mark.asyncio
async def test_limiter_enforces_rolling_requests_per_minute(monkeypatch):
    from firestorm import limits as limits_module

    class Clock:
        now = 100.0
        delays: ClassVar[list[float]] = []

        @classmethod
        def monotonic(cls):
            return cls.now

        @classmethod
        async def sleep(cls, delay):
            cls.delays.append(delay)
            cls.now += delay

    monkeypatch.setattr(limits_module.time, "monotonic", Clock.monotonic)
    monkeypatch.setattr(limits_module.asyncio, "sleep", Clock.sleep)
    limiter = HostRequestLimiter(requests_per_minute=1, max_concurrent_per_host=1)

    async with limiter.limit("https://example.com/first"):
        pass
    async with limiter.limit("https://example.com/second"):
        pass

    assert Clock.delays == [60.0]
