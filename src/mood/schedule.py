"""Time-of-day rules: at HH:MM in the service's time zone, a scope gets a mood.

``due`` is a pure function: for each scope, the latest time a rule was due at or before
``now``, if the scheduler has not acted on that time yet. So a manual change stays until
the next rule's time, a restart changes nothing, and after a downtime only the latest
missed time of each scope is applied.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from mood.palette import InvalidError, check_mood_id, check_scope

MAX_RULES = 100
_AT = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]\Z")

DEFAULT_RULES: list[dict[str, str]] = [
    {"scope": "home", "at": "05:00", "mood": "dawn"},
    {"scope": "home", "at": "07:00", "mood": "morning"},
    {"scope": "home", "at": "10:00", "mood": "daytime"},
    {"scope": "home", "at": "18:00", "mood": "evening"},
    {"scope": "home", "at": "22:00", "mood": "night"},
]


def check_rules(rules: object) -> list[dict[str, str]]:
    if not isinstance(rules, list) or len(rules) > MAX_RULES:
        raise InvalidError(f"rules are a list of at most {MAX_RULES}")
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != {"scope", "at", "mood"}:
            raise InvalidError('a rule is {"scope": …, "at": "HH:MM", "mood": "<palette id>"}')
        scope = check_scope(rule["scope"])
        at = rule["at"]
        if not isinstance(at, str) or not _AT.match(at):
            raise InvalidError("at is HH:MM, 00:00 to 23:59")
        mood = check_mood_id(rule["mood"])
        if (scope, at) in seen:
            raise InvalidError(f"two rules for {scope} at {at}")
        seen.add((scope, at))
        out.append({"scope": scope, "at": at, "mood": mood})
    return out


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _latest(at: str, zone: ZoneInfo, now: datetime) -> datetime:
    """The latest moment at or before ``now`` when the local clock read ``at``."""
    hour, minute = (int(part) for part in at.split(":"))
    today = now.astimezone(zone).date()
    for day in (today, today - timedelta(days=1)):
        moment = datetime.combine(day, time(hour, minute), tzinfo=zone)
        if moment <= now:
            return moment
    return datetime.combine(today - timedelta(days=2), time(hour, minute), tzinfo=zone)


def due(
    rules: list[dict[str, str]], zone: ZoneInfo, now: datetime, fired: dict[str, str]
) -> list[tuple[str, str, str]]:
    """(scope, mood, occurrence) for every scope with a time not acted on yet."""
    latest: dict[str, tuple[str, str]] = {}
    for rule in rules:
        at = _iso(_latest(rule["at"], zone, now))
        if rule["scope"] not in latest or at > latest[rule["scope"]][0]:
            latest[rule["scope"]] = (at, rule["mood"])
    out: list[tuple[str, str, str]] = []
    for scope in sorted(latest):
        at, mood = latest[scope]
        if at > fired.get(scope, ""):
            out.append((scope, mood, at))
    return out


def describe(rules: list[dict[str, Any]], zone: str) -> dict[str, Any]:
    return {"time_zone": zone, "rules": rules}
