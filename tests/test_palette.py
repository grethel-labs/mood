from typing import Any

import pytest

import workstation_mood
from mood import palette
from mood.palette import InvalidError

WHEN = "2026-12-13T10:00:00Z"


def test_the_owners_palette() -> None:
    moods = palette.load_palette()["moods"]
    assert len(moods) == 40
    assert moods["cyber"]["colors"]["primary"] == "#32DBE8"
    for name in ("dawn", "morning", "daytime", "evening", "night"):
        assert name in moods


def test_document_of_a_palette_mood_is_the_designs_example() -> None:
    doc = palette.document({"id": "ocean"}, revision=17, scope="home", changed_at=WHEN)
    assert doc == {
        "version": 1,
        "id": "ocean",
        "labels": {"en": "Ocean", "de": "Ozean"},
        "colors": {
            "background": "#0C151B",
            "primary": "#59B4CB",
            "accent": "#88D1E0",
            "highlight": "#D6F3F7",
            "foreground": "#EFFBFC",
        },
        "motion": {"intensity": 40},
        "revision": 17,
        "changed_at": WHEN,
        "scope": "home",
    }


def test_custom_colours_are_upper_cased_and_motion_has_a_default() -> None:
    colors = {
        "background": "#0a0b0c",
        "primary": "#112233",
        "accent": "#445566",
        "highlight": "#778899",
        "foreground": "#aabbcc",
    }
    doc = palette.document(
        {"id": "custom", "colors": colors}, revision=1, scope="x", changed_at=WHEN
    )
    assert doc["colors"]["background"] == "#0A0B0C"
    assert doc["motion"] == {"intensity": 35}
    assert doc["labels"] == {"en": "Custom", "de": "Eigene"}
    with_motion = palette.document(
        {"id": "custom", "colors": colors, "motion": {"intensity": 80}},
        revision=1,
        scope="x",
        changed_at=WHEN,
    )
    assert with_motion["motion"] == {"intensity": 80}


GOOD_COLORS = {
    "background": "#000000",
    "primary": "#111111",
    "accent": "#222222",
    "highlight": "#333333",
    "foreground": "#444444",
}


@pytest.mark.parametrize(
    "choice",
    [
        {"id": "Bad Id"},
        {"id": "nonexistent"},
        {},
        {"id": 3},
        {"id": "ocean", "colors": GOOD_COLORS},
        {"id": "ocean", "extra": 1},
        {"id": "custom"},
        {"id": "custom", "colors": {**GOOD_COLORS, "primary": "#12345"}},
        {"id": "custom", "colors": {"primary": "#123456"}},
        {"id": "custom", "colors": {**GOOD_COLORS, "other": "#123456"}},
        {"id": "custom", "colors": GOOD_COLORS, "motion": {"intensity": 101}},
        {"id": "custom", "colors": GOOD_COLORS, "motion": {"intensity": True}},
        {"id": "custom", "colors": GOOD_COLORS, "motion": {"intensity": 5, "x": 1}},
        {"id": "custom", "colors": GOOD_COLORS, "motion": 5},
        "ocean",
    ],
)
def test_bad_choices_are_refused(choice: Any) -> None:
    with pytest.raises(InvalidError):
        palette.document(choice, revision=1, scope="home", changed_at=WHEN)


def test_every_document_passes_the_workstations_rules() -> None:
    for mood_id in palette.load_palette()["moods"]:
        doc = palette.document({"id": mood_id}, revision=3, scope="home", changed_at=WHEN)
        checked = workstation_mood.validate(doc)
        assert checked == {k: doc[k] for k in checked}
    custom = palette.document(
        {"id": "custom", "colors": GOOD_COLORS}, revision=0, scope="a", changed_at=WHEN
    )
    workstation_mood.validate(custom)


def test_choice_of_a_document_gives_it_back() -> None:
    doc = palette.document(
        {"id": "custom", "colors": GOOD_COLORS}, revision=1, scope="a", changed_at=WHEN
    )
    assert palette.choice_of(doc) == {
        "id": "custom",
        "colors": GOOD_COLORS,
        "motion": {"intensity": 35},
    }
    assert palette.choice_of(
        palette.document({"id": "zen"}, revision=1, scope="a", changed_at=WHEN)
    ) == {"id": "zen"}


@pytest.mark.parametrize("name", ["home", "living-room", "ws-anna", "a", "0", "x" * 40])
def test_good_scopes(name: str) -> None:
    assert palette.check_scope(name) == name


@pytest.mark.parametrize("name", ["", "Living", "a_b", "x" * 41, "a/b", "a b", "hôme", 3])
def test_bad_scopes(name: Any) -> None:
    with pytest.raises(InvalidError):
        palette.check_scope(name)
