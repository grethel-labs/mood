from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from helpers import make
from mood.palette import MEDIA_TYPE
from mood.store import Store


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[tuple[TestClient, Store, dict[str, str], dict[str, str]]]:
    app, store = make(tmp_path)
    read = {"authorization": "Bearer " + store.add_token("hass", "read")}
    write = {"authorization": "Bearer " + store.add_token("wled", "write")}
    with TestClient(app, base_url="https://testserver") as client:
        yield client, store, read, write
    store.close()


Setup = tuple[TestClient, Store, dict[str, str], dict[str, str]]


def test_health_needs_nothing(setup: Setup) -> None:
    client, *_ = setup
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "path", ["/v1/palette", "/v1/scopes", "/v1/scopes/home/mood", "/v1/schedules"]
)
def test_reading_needs_a_token(setup: Setup, path: str) -> None:
    client, _, read, _ = setup
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"authorization": "Bearer mood_wrong"}).status_code == 401
    assert client.get(path, headers=read).status_code == 200


def test_palette(setup: Setup) -> None:
    client, _, read, _ = setup
    body = client.get("/v1/palette", headers=read).json()
    assert len(body["moods"]) == 40
    assert body["custom"]["default_color"] == "#83B9B0"


def test_get_put_and_etag(setup: Setup) -> None:
    client, _, read, write = setup
    first = client.get("/v1/scopes/home/mood", headers=read)
    assert first.headers["content-type"].startswith(MEDIA_TYPE)
    assert first.headers["etag"] == '"0"'
    assert first.headers["cache-control"] == "no-store"
    same = client.get("/v1/scopes/home/mood", headers={**read, "if-none-match": '"0"'})
    assert same.status_code == 304
    put = client.put("/v1/scopes/home/mood", headers=write, json={"id": "ocean"})
    assert put.status_code == 200
    assert put.json()["id"] == "ocean"
    assert put.json()["revision"] == 1
    assert put.headers["etag"] == '"1"'
    room = client.get("/v1/scopes/living-room/mood", headers=read).json()
    assert (room["id"], room["scope"], room["revision"]) == ("ocean", "living-room", 1)


def test_custom_mood(setup: Setup) -> None:
    client, _, _, write = setup
    colors = dict.fromkeys(
        ("background", "primary", "accent", "highlight", "foreground"), "#abcdef"
    )
    put = client.put("/v1/scopes/den/mood", headers=write, json={"id": "custom", "colors": colors})
    assert put.status_code == 200
    assert put.json()["colors"]["primary"] == "#ABCDEF"


def test_if_match(setup: Setup) -> None:
    client, _, _, write = setup
    client.put("/v1/scopes/home/mood", headers=write, json={"id": "ocean"})
    stale = client.put(
        "/v1/scopes/home/mood", headers={**write, "if-match": '"0"'}, json={"id": "zen"}
    )
    assert stale.status_code == 412
    ok = client.put(
        "/v1/scopes/home/mood", headers={**write, "if-match": '"1"'}, json={"id": "zen"}
    )
    assert ok.status_code == 200


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        ("/v1/scopes/home/mood", {"id": "nope"}, 400),
        ("/v1/scopes/Home/mood", {"id": "zen"}, 400),
        ("/v1/scopes/home/mood", ["zen"], 400),
    ],
)
def test_bad_puts(setup: Setup, path: str, body: object, status: int) -> None:
    client, store, _, write = setup
    assert client.put(path, headers=write, json=body).status_code == status
    assert store.revision == 0


def test_put_must_be_json(setup: Setup) -> None:
    client, _, _, write = setup
    response = client.put(
        "/v1/scopes/home/mood",
        headers={**write, "content-type": "text/plain"},
        content=b'{"id":"zen"}',
    )
    assert response.status_code == 415
    broken = client.put(
        "/v1/scopes/home/mood", headers={**write, "content-type": "application/json"}, content=b"{"
    )
    assert broken.status_code == 400


def test_body_over_8_kib(setup: Setup) -> None:
    client, _, _, write = setup
    response = client.put(
        "/v1/scopes/home/mood",
        headers={**write, "content-type": "application/json"},
        content=b'{"id": "zen", "x": "' + b"a" * 9000 + b'"}',
    )
    assert response.status_code == 413


def test_delete_makes_a_room_follow_home(setup: Setup) -> None:
    client, _, read, write = setup
    client.put("/v1/scopes/kitchen/mood", headers=write, json={"id": "party"})
    assert client.delete("/v1/scopes/home/mood", headers=write).status_code == 400
    gone = client.delete("/v1/scopes/kitchen/mood", headers=write)
    assert gone.status_code == 200
    assert gone.json()["id"] == "calm"
    assert gone.json()["revision"] == 2
    scopes = client.get("/v1/scopes", headers=read).json()["scopes"]
    assert scopes == [
        {"scope": "home", "follows_home": False, "revision": 0},
        {"scope": "kitchen", "follows_home": True, "revision": 2},
    ]


def test_too_many_scopes(setup: Setup) -> None:
    client, store, _, write = setup
    for n in range(199):
        store.set(f"r{n}", {"id": "zen"})
    assert client.put("/v1/scopes/more/mood", headers=write, json={"id": "zen"}).status_code == 409


def test_schedules(setup: Setup) -> None:
    client, store, read, write = setup
    body = client.get("/v1/schedules", headers=read).json()
    assert body["time_zone"] == "UTC"
    assert [r["mood"] for r in body["rules"]] == ["dawn", "morning", "daytime", "evening", "night"]
    rules = [{"scope": "kids", "at": "19:30", "mood": "calm"}]
    assert client.put("/v1/schedules", headers=read, json={"rules": rules}).status_code == 403
    assert client.put("/v1/schedules", headers=write, json={"rules": [{"x": 1}]}).status_code == 400
    put = client.put("/v1/schedules", headers=write, json={"rules": rules})
    assert put.status_code == 200
    assert put.json() == {"time_zone": "UTC", "rules": rules}
    assert store.schedule() == rules


def test_me(setup: Setup) -> None:
    client, _, read, write = setup
    assert client.get("/v1/me").json() == {
        "kind": "none",
        "name": "",
        "read": False,
        "write": False,
        "sign_in": False,
    }
    assert client.get("/v1/me", headers=write).json()["write"] is True
    me = client.get("/v1/me", headers=read).json()
    assert (me["kind"], me["name"], me["read"], me["write"]) == ("token", "hass", True, False)


def test_page_and_security_headers(setup: Setup) -> None:
    client, *_ = setup
    page = client.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "default-src 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["x-frame-options"] == "DENY"
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
