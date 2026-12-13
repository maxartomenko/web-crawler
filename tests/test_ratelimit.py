import asyncio
import time

import pytest

from crawler.ratelimit import RateLimiter


async def test_spaces_out_concurrent_callers() -> None:
    limiter = RateLimiter(rate=50)  # one slot every 20ms
    started = time.monotonic()
    await asyncio.gather(*(limiter.wait() for _ in range(6)))
    # The first call goes straight through, the other five wait one slot each.
    assert time.monotonic() - started >= 5 * 0.02 * 0.9


async def test_does_not_delay_when_calls_are_already_slow_enough() -> None:
    limiter = RateLimiter(rate=1000)
    await limiter.wait()
    await asyncio.sleep(0.01)
    started = time.monotonic()
    await limiter.wait()
    assert time.monotonic() - started < 0.005


def test_rejects_non_positive_rate() -> None:
    with pytest.raises(ValueError):
        RateLimiter(0)
