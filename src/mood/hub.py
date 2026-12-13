"""Wakes long polls and event streams after a change.

Every change raises a generation number and wakes every waiter; each waiter then reads
the effective mood of its own scope and decides whether it changed. That covers rooms
that follow ``home`` without the hub knowing which ones do. All of it runs on the
server's event loop.
"""

from __future__ import annotations

import asyncio
import contextlib


class Hub:
    def __init__(self, max_streams: int = 200) -> None:
        self.generation = 0
        self.streams = 0
        self.max_streams = max_streams
        self._condition: asyncio.Condition | None = None

    def _cond(self) -> asyncio.Condition:
        if self._condition is None:
            self._condition = asyncio.Condition()
        return self._condition

    async def publish(self) -> None:
        condition = self._cond()
        async with condition:
            self.generation += 1
            condition.notify_all()

    async def wait(self, seen: int, timeout: float) -> int:
        """Wait until the generation is not ``seen`` any more, or ``timeout`` passes.
        Returns the generation then."""
        condition = self._cond()
        async with condition:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(condition.wait_for(lambda: self.generation != seen), timeout)
            return self.generation
