import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from mood.palette import InvalidError
from mood.store import Store, StoreFullError, TokenError

OCEAN = {"id": "ocean"}
FOREST = {"id": "forest"}


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> Iterator[Store]:
    made = Store(tmp_path / "mood.db", clock=clock)
    yield made
    made.close()


def test_a_new_home_shows_the_first_mood_at_revision_0(store: Store) -> None:
    doc = store.mood("home")
    assert (doc["id"], doc["revision"], doc["scope"]) == ("calm", 0, "home")
    assert store.mood("kitchen")["scope"] == "kitchen"
    assert store.mood("kitchen")["id"] == "calm"


def test_home_change_reaches_every_following_scope(store: Store, clock: Clock) -> None:
    doc = store.set("home", OCEAN)
    assert (doc["id"], doc["revision"], doc["changed_at"]) == ("ocean", 1, "2026-12-13T10:00:00Z")
    assert store.mood("living-room")["id"] == "ocean"
    assert store.mood("living-room")["revision"] == 1


def test_a_room_of_its_own(store: Store) -> None:
    store.set("home", OCEAN)
    store.set("kitchen", FOREST)
    store.set("home", {"id": "zen"})
    assert store.mood("kitchen")["id"] == "forest"
    assert store.mood("kitchen")["revision"] == 2
    assert store.mood("hall")["id"] == "zen"
    assert store.revision == 3
    assert store.scopes() == [
        {"scope": "home", "follows_home": False, "revision": 3},
        {"scope": "kitchen", "follows_home": False, "revision": 2},
    ]


def test_revisions_never_go_down_for_a_scope(store: Store) -> None:
    store.set("home", OCEAN)  # 1
    store.set("kitchen", FOREST)  # 2
    store.set("kitchen", {"id": "party"})  # 3
    back = store.follow_home("kitchen")  # 4: home's mood, a new number
    assert (back["id"], back["revision"]) == ("ocean", 4)
    assert store.mood("kitchen")["revision"] == 4
    store.set("home", {"id": "night"})  # 5
    assert store.mood("kitchen")["revision"] == 5
    assert store.scopes()[1] == {"scope": "kitchen", "follows_home": True, "revision": 4}


def test_following_again_without_own_mood_changes_nothing(store: Store) -> None:
    store.set("home", OCEAN)
    assert store.follow_home("hall")["revision"] == 1
    assert store.revision == 1


def test_home_cannot_follow_itself(store: Store) -> None:
    with pytest.raises(InvalidError):
        store.follow_home("home")


def test_bad_input_changes_nothing(store: Store) -> None:
    with pytest.raises(InvalidError):
        store.set("home", {"id": "nope"})
    with pytest.raises(InvalidError):
        store.set("Bad", OCEAN)
    assert store.revision == 0


def test_state_survives_a_restart(tmp_path: Path, clock: Clock) -> None:
    with closing(Store(tmp_path / "m.db", clock=clock)) as first:
        first.set("den", OCEAN)
    with closing(Store(tmp_path / "m.db", clock=clock)) as again:
        assert again.mood("den")["id"] == "ocean"
        assert again.revision == 1


def test_at_most_200_scopes(store: Store) -> None:
    for n in range(199):
        store.set(f"room-{n}", OCEAN)
    with pytest.raises(StoreFullError):
        store.set("one-more", OCEAN)
    store.set("room-3", FOREST)  # an existing scope still changes
    store.set("home", FOREST)


def test_tokens_are_kept_as_hashes(store: Store, tmp_path: Path) -> None:
    clear = store.add_token("wled-kitchen", "write")
    assert clear.startswith("mood_")
    assert len(clear) > 40
    assert store.token_scope(clear) == ("wled-kitchen", "write")
    assert store.token_scope(clear + "x") is None
    raw = b"".join(
        (tmp_path / name).read_bytes() for name in ("mood.db",) if (tmp_path / name).exists()
    )
    with closing(sqlite3.connect(tmp_path / "mood.db")) as db:
        dump = "\n".join(db.iterdump())
    assert clear not in dump
    assert clear.encode() not in raw
    assert [t["name"] for t in store.tokens()] == ["wled-kitchen"]
    assert "digest" not in store.tokens()[0]


def test_a_name_has_one_active_token(store: Store) -> None:
    store.add_token("tv", "read")
    with pytest.raises(TokenError):
        store.add_token("tv", "read")
    assert store.revoke_token("tv") is True
    assert store.revoke_token("tv") is False
    store.add_token("tv", "write")


@pytest.mark.parametrize(("name", "scope"), [("Bad Name", "read"), ("ok", "admin"), ("", "read")])
def test_bad_tokens_are_refused(store: Store, name: str, scope: str) -> None:
    with pytest.raises(TokenError):
        store.add_token(name, scope)


def test_revoked_token_stops_at_once(tmp_path: Path, clock: Clock) -> None:
    with (
        closing(Store(tmp_path / "mood.db", clock=clock)) as server,
        closing(Store(tmp_path / "mood.db", clock=clock)) as cli,  # another process, same file
    ):
        clear = cli.add_token("hass", "read")
        assert server.token_scope(clear) == ("hass", "read")
        cli.revoke_token("hass")
        assert server.token_scope(clear) is None


def test_a_supplied_token_is_kept_and_replaced(store: Store) -> None:
    first = "s" * 40
    store.ensure_token("opstend", first, "write")
    store.ensure_token("opstend", first, "write")
    assert store.token_scope(first) == ("opstend", "write")
    second = "t" * 40
    store.ensure_token("opstend", second, "write")
    assert store.token_scope(first) is None
    assert store.token_scope(second) == ("opstend", "write")
    with pytest.raises(TokenError):
        store.ensure_token("opstend", "short", "write")


def test_sessions(store: Store, clock: Clock) -> None:
    clear = store.add_session("sub-1", "anna", hours=8)
    assert store.session(clear) == {"subject": "sub-1", "name": "anna"}
    assert store.session("other") is None
    clock.now += timedelta(hours=8, seconds=1)
    assert store.session(clear) is None
    again = store.add_session("sub-1", "anna", hours=8)
    store.end_session(again)
    assert store.session(again) is None
    store.add_session("a", "a", hours=1)
    store.add_session("b", "b", hours=1)
    assert store.end_sessions() == 2


def test_schedule_and_what_it_fired(store: Store) -> None:
    assert store.schedule() is None
    rules = [{"scope": "home", "at": "07:00", "mood": "morning"}]
    store.set_schedule(rules)
    assert store.schedule() == rules
    assert store.fired() == {}
    store.set_fired("home", "2026-12-13T06:00:00Z")
    assert store.fired() == {"home": "2026-12-13T06:00:00Z"}
