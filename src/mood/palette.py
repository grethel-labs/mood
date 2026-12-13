"""The palette and the mood document (version 1).

The palette (``data/palette.json``) is the owner's: stable ids, labels, five colours and
a motion intensity per mood. A *choice* is what a caller asks for: ``{"id": "ocean"}`` or
``{"id": "custom", "colors": {...}, "motion": {"intensity": n}}``. ``document`` turns a
choice into the document consumers follow; it follows the rules of the workstation guest
(``guest/mood.py`` there), the first consumer.
"""

from __future__ import annotations

import json
import re
from functools import cache
from importlib import resources
from typing import Any

MEDIA_TYPE = "application/vnd.grethel.mood+json"
ROLES = ("background", "primary", "accent", "highlight", "foreground")
CUSTOM = "custom"
CUSTOM_LABELS = {"en": "Custom", "de": "Eigene"}
HOME = "home"
_COLOR = re.compile(r"#[0-9A-Fa-f]{6}\Z")
_ID = re.compile(r"[a-z][a-z0-9_]{0,40}\Z")
_SCOPE = re.compile(r"[a-z0-9-]{1,40}\Z")


class InvalidError(ValueError):
    """A choice, scope or rule is not acceptable; the message says why, for the caller."""


@cache
def load_palette() -> dict[str, Any]:
    text = resources.files("mood").joinpath("data/palette.json").read_text("utf-8")
    found: dict[str, Any] = json.loads(text)
    return found


def check_scope(name: object) -> str:
    if not isinstance(name, str) or not _SCOPE.match(name):
        raise InvalidError("a scope is 1 to 40 of a-z, 0-9 and -")
    return name


def check_mood_id(value: object) -> str:
    """A palette id (not ``custom``)."""
    if not isinstance(value, str) or value not in load_palette()["moods"]:
        raise InvalidError("not a mood of the palette")
    return value


def _intensity(motion: object) -> int:
    bounds = load_palette()["custom"]["motion"]
    if motion is None:
        return int(bounds["default"])
    if not isinstance(motion, dict) or set(motion) != {"intensity"}:
        raise InvalidError('motion is {"intensity": 0..100}')
    value = motion["intensity"]
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not bounds["minimum"] <= value <= bounds["maximum"]
    ):
        raise InvalidError("motion.intensity is a whole number from 0 to 100")
    return value


def _colors(colors: object) -> dict[str, str]:
    if not isinstance(colors, dict) or set(colors) != set(ROLES):
        raise InvalidError("colors are exactly " + ", ".join(ROLES))
    if not all(isinstance(colors[r], str) and _COLOR.match(colors[r]) for r in ROLES):
        raise InvalidError("each colour is #RRGGBB")
    return {r: str(colors[r]).upper() for r in ROLES}


def normalise(choice: object) -> dict[str, Any]:
    """The checked choice, in the one form the store keeps."""
    if not isinstance(choice, dict) or not isinstance(choice.get("id"), str):
        raise InvalidError('a mood is {"id": "<palette id>"} or {"id": "custom", "colors": {...}}')
    mood_id = choice["id"]
    if not _ID.match(mood_id):
        raise InvalidError("not a mood id")
    if mood_id == CUSTOM:
        if not set(choice) <= {"id", "colors", "motion"}:
            raise InvalidError("a custom mood has id, colors and motion only")
        return {
            "id": CUSTOM,
            "colors": _colors(choice.get("colors")),
            "motion": {"intensity": _intensity(choice.get("motion"))},
        }
    if set(choice) != {"id"}:
        raise InvalidError("a palette mood is given by its id alone")
    return {"id": check_mood_id(mood_id)}


def document(choice: object, *, revision: int, scope: str, changed_at: str) -> dict[str, Any]:
    checked = normalise(choice)
    if checked["id"] == CUSTOM:
        labels, colors, motion = CUSTOM_LABELS, checked["colors"], checked["motion"]
    else:
        entry = load_palette()["moods"][checked["id"]]
        labels, colors, motion = entry["labels"], entry["colors"], entry["motion"]
    return {
        "version": 1,
        "id": checked["id"],
        "labels": dict(labels),
        "colors": {r: colors[r].upper() for r in ROLES},
        "motion": {"intensity": motion["intensity"]},
        "revision": revision,
        "changed_at": changed_at,
        "scope": scope,
    }


def choice_of(doc: dict[str, Any]) -> dict[str, Any]:
    if doc["id"] == CUSTOM:
        return {"id": CUSTOM, "colors": dict(doc["colors"]), "motion": dict(doc["motion"])}
    return {"id": doc["id"]}


def first_mood() -> str:
    """What a home that was never set shows: the palette's first mood."""
    first: str = next(iter(load_palette()["moods"]))
    return first
