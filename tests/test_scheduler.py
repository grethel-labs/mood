import asyncio
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from mood import scheduler
from mood.hub import Hub
from mood.schedule import DEFAULT_RULES
from mood.store import Store

BERLIN = ZoneInfo("Europe/Berlin")


def test_tick_sets_what_is_due_once(tmp_path: Path) -> None:
    store = Store(tmp_path / "m.db")
    store.set_schedule(DEFAULT_RULES)
    now = datetime(2026, 12, 13, 17, 30, tzinfo=UTC)  # 18:30 in Berlin
    assert scheduler.tick(store, BERLIN, now) == 1
    assert store.mood("home")["id"] == "evening"
    assert scheduler.tick(store, BERLIN, now) == 0
    store.set("home", {"id": "party"})
    assert scheduler.tick(store, BERLIN, now) == 0
    assert store.mood("home")["id"] == "party"
    store.close()


def test_a_full_store_does_not_stop_the_schedule(tmp_path: Path) -> None:
    store = Store(tmp_path / "m.db")
    for n in range(199):
        store.set(f"r{n}", {"id": "zen"})
    store.set_schedule([*DEFAULT_RULES, {"scope": "new-room", "at": "07:00", "mood": "calm"}])
    now = datetime(2026, 12, 13, 17, 30, tzinfo=UTC)
    assert scheduler.tick(store, BERLIN, now) == 1
    assert scheduler.tick(store, BERLIN, now) == 0  # not tried again and again
    store.close()


def test_run_publishes_changes(tmp_path: Path) -> None:
    store = Store(tmp_path / "m.db")
    store.set_schedule(DEFAULT_RULES)
    hub = Hub()

    async def main() -> int:
        task = asyncio.create_task(
            scheduler.run(store, hub, BERLIN, lambda: datetime(2026, 12, 13, 9, tzinfo=UTC), 0.01)
        )
        await asyncio.sleep(0.1)
        task.cancel()
        return hub.generation

    assert asyncio.run(main()) == 1
    assert store.mood("home")["id"] == "daytime"
    store.close()
