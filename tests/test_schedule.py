from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from mood.palette import InvalidError
from mood.schedule import DEFAULT_RULES, check_rules, due

BERLIN = ZoneInfo("Europe/Berlin")


def local(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=BERLIN)


def test_the_owners_time_of_day_moods() -> None:
    assert DEFAULT_RULES == [
        {"scope": "home", "at": "05:00", "mood": "dawn"},
        {"scope": "home", "at": "07:00", "mood": "morning"},
        {"scope": "home", "at": "10:00", "mood": "daytime"},
        {"scope": "home", "at": "18:00", "mood": "evening"},
        {"scope": "home", "at": "22:00", "mood": "night"},
    ]
    assert check_rules(DEFAULT_RULES) == DEFAULT_RULES


def test_first_start_applies_the_current_time_of_day() -> None:
    assert due(DEFAULT_RULES, BERLIN, local(2026, 12, 13, 8, 0), {}) == [
        ("home", "morning", "2026-12-13T06:00:00Z")
    ]


def test_early_morning_is_still_last_night() -> None:
    assert due(DEFAULT_RULES, BERLIN, local(2026, 12, 13, 4, 0), {}) == [
        ("home", "night", "2026-12-12T21:00:00Z")
    ]


def test_nothing_new_is_nothing_due() -> None:
    assert (
        due(DEFAULT_RULES, BERLIN, local(2026, 12, 13, 9, 59), {"home": "2026-12-13T06:00:00Z"})
        == []
    )


def test_restart_keeps_manual_change() -> None:
    # 07:00 fired, a person chose "party" at 08:00, the service restarts at 09:00.
    fired = {"home": "2026-12-13T06:00:00Z"}
    assert due(DEFAULT_RULES, BERLIN, local(2026, 12, 13, 9, 0), fired) == []
    assert due(DEFAULT_RULES, BERLIN, local(2026, 12, 13, 10, 0), fired) == [
        ("home", "daytime", "2026-12-13T09:00:00Z")
    ]


def test_after_a_downtime_only_the_latest_time_per_scope() -> None:
    rules = [*DEFAULT_RULES, {"scope": "kids", "at": "19:30", "mood": "calm"}]
    fired = {"home": "2026-12-12T06:00:00Z"}
    assert due(rules, BERLIN, local(2026, 12, 13, 20, 0), fired) == [
        ("home", "evening", "2026-12-13T17:00:00Z"),
        ("kids", "calm", "2026-12-13T18:30:00Z"),
    ]


@pytest.mark.parametrize("day", [(2026, 3, 29), (2026, 10, 25)])
def test_dst_day_fires_once(day: tuple[int, int, int]) -> None:
    rules = [*DEFAULT_RULES, {"scope": "x", "at": "02:30", "mood": "zen"}]
    fired: dict[str, str] = {}
    seen: list[tuple[str, str, str]] = []
    moment = datetime(day[0], day[1], day[2], tzinfo=BERLIN).astimezone(UTC) - timedelta(hours=2)
    end = moment + timedelta(hours=28)
    while moment < end:
        for scope, mood, at in due(rules, BERLIN, moment, fired):
            fired[scope] = at
            seen.append((scope, mood, at))
        moment += timedelta(minutes=20)
    on_the_day = [
        m for _, m, at in seen if datetime.fromisoformat(at).astimezone(BERLIN).date() == date(*day)
    ]
    for name in ("zen", "dawn", "morning", "daytime", "evening", "night"):
        assert on_the_day.count(name) == 1, name


def bad(**change: Any) -> list[dict[str, Any]]:
    return [{"scope": "home", "at": "07:00", "mood": "morning", **change}]


@pytest.mark.parametrize(
    "rules",
    [
        bad(at="7:00"),
        bad(at="24:00"),
        bad(at="07:60"),
        bad(mood="custom"),
        bad(mood="nope"),
        bad(scope="Home"),
        bad(extra=1),
        [{"scope": "home", "at": "07:00"}],
        [*bad(), *bad(mood="zen")],
        [
            {"scope": "home", "at": f"{h:02d}:{m:02d}", "mood": "zen"}
            for h in range(24)
            for m in range(5)
        ],
        {"rules": []},
        ["x"],
    ],
)
def test_bad_rules(rules: Any) -> None:
    with pytest.raises(InvalidError):
        check_rules(rules)


def test_no_rules_is_fine() -> None:
    assert check_rules([]) == []
    assert due([], BERLIN, local(2026, 12, 13, 8, 0), {}) == []
