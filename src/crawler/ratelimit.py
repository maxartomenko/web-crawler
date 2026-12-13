import asyncio


class RateLimiter:
    """Spaces out calls to wait() so they start at most `rate` times per second, across tasks."""

    def __init__(self, rate: float) -> None:
        if rate <= 0:
            raise ValueError("rate must be positive")
        self._interval = 1.0 / rate
        self._next_slot = 0.0

    async def wait(self) -> None:
        loop = asyncio.get_running_loop()
        now = loop.time()
        # Claim a slot before awaiting. There's no await between reading and updating
        # _next_slot, so concurrent callers on the same event loop can't race here.
        slot = max(now, self._next_slot)
        self._next_slot = slot + self._interval
        if slot > now:
            await asyncio.sleep(slot - now)
