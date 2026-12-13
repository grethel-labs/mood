"""Applies the schedule: every ``interval`` seconds, what ``schedule.due`` says."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from mood.hub import Hub
from mood.palette import InvalidError
from mood.store import Store, StoreFullError

from .schedule import due

log = logging.getLogger("mood.schedule")
INTERVAL = 20.0


def tick(store: Store, zone: ZoneInfo, now: datetime) -> int:
    """Set what is due; returns how many scopes changed."""
    changed = 0
    for scope, mood, at in due(store.schedule() or [], zone, now, store.fired()):
        try:
            store.set(scope, {"id": mood})
            changed += 1
            log.info("schedule set %s to %s (time %s)", scope, mood, at)
        except (StoreFullError, InvalidError) as exc:
            log.warning("schedule could not set %s to %s: %s", scope, mood, exc)
        store.set_fired(scope, at)
    return changed


async def run(
    store: Store,
    hub: Hub,
    zone: ZoneInfo,
    clock: Callable[[], datetime],
    interval: float = INTERVAL,
) -> None:
    while True:
        try:
            if tick(store, zone, clock()):
                await hub.publish()
        except Exception:
            log.exception("the scheduler failed; it tries again")
        await asyncio.sleep(interval)
