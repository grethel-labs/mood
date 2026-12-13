import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx

from helpers import make, running


def test_long_poll_answers_on_a_change(tmp_path: Path) -> None:
    app, store = make(tmp_path)
    token = {"authorization": "Bearer " + store.add_token("t", "write")}
    with running(app) as base, httpx.Client(base_url=base, headers=token, timeout=20) as client:
        now = client.get("/v1/scopes/home/mood?wait=30&after=-1")
        assert now.status_code == 200  # already above: at once

        def later() -> None:
            time.sleep(0.5)
            client.put("/v1/scopes/home/mood", json={"id": "ocean"})

        threading.Thread(target=later).start()
        started = time.monotonic()
        changed = client.get("/v1/scopes/living-room/mood", params={"wait": 30, "after": 0})
        assert changed.status_code == 200
        assert changed.json()["id"] == "ocean"
        assert time.monotonic() - started < 10
        quiet = client.get("/v1/scopes/home/mood", params={"wait": 1, "after": 1})
        assert quiet.status_code == 304
        assert quiet.headers["etag"] == '"1"'
        assert (
            client.get("/v1/scopes/home/mood", params={"wait": 61, "after": 1}).status_code == 400
        )
    store.close()


def test_a_room_of_its_own_does_not_wake_on_home(tmp_path: Path) -> None:
    app, store = make(tmp_path)
    store.set("kitchen", {"id": "party"})
    token = {"authorization": "Bearer " + store.add_token("t", "write")}
    with running(app) as base, httpx.Client(base_url=base, headers=token, timeout=20) as client:
        threading.Timer(0.3, lambda: client.put("/v1/scopes/home/mood", json={"id": "zen"})).start()
        quiet = client.get("/v1/scopes/kitchen/mood", params={"wait": 2, "after": 1})
        assert quiet.status_code == 304
    store.close()


def events(lines: Iterator[str]) -> list[tuple[str, dict[str, object] | None]]:
    """Read server-sent events until a mood event arrives."""
    out: list[tuple[str, dict[str, object] | None]] = []
    block: list[str] = []
    for line in lines:
        if line:
            block.append(line)
            continue
        if any(b.startswith("event: mood") for b in block):
            data = next(b[len("data: ") :] for b in block if b.startswith("data: "))
            ident = next(b[len("id: ") :] for b in block if b.startswith("id: "))
            out.append((ident, json.loads(data)))
            return out
        block = []
    return out


def test_events_send_the_current_mood_then_each_change(tmp_path: Path) -> None:
    app, store = make(tmp_path)
    token = {"authorization": "Bearer " + store.add_token("t", "write")}
    with running(app) as base, httpx.Client(base_url=base, headers=token, timeout=20) as client:
        with client.stream("GET", "/v1/scopes/hall/events") as stream:
            assert stream.status_code == 200
            assert stream.headers["content-type"].startswith("text/event-stream")
            lines = stream.iter_lines()
            first = events(lines)
            assert first[0][0] == "0"
            assert first[0][1] is not None
            assert first[0][1]["scope"] == "hall"
            client.put("/v1/scopes/home/mood", json={"id": "forest"})
            second = events(lines)
            assert second[0][0] == "1"
            assert second[0][1] is not None
            assert second[0][1]["id"] == "forest"
        assert app.state.hub.streams in (0, 1)  # the server notices the end soon after
    store.close()


def test_events_need_read(tmp_path: Path) -> None:
    app, store = make(tmp_path)
    with running(app) as base, httpx.Client(base_url=base, timeout=20) as client:
        assert client.get("/v1/scopes/home/events").status_code == 401
    store.close()


def test_too_many_streams(tmp_path: Path) -> None:
    app, store = make(tmp_path)
    app.state.hub.max_streams = 1
    token = {"authorization": "Bearer " + store.add_token("t", "read")}
    with (
        running(app) as base,
        httpx.Client(base_url=base, headers=token, timeout=20) as client,
        client.stream("GET", "/v1/scopes/home/events") as stream,
    ):
        lines = stream.iter_lines()  # dropping the iterator would close the connection
        events(lines)
        assert client.get("/v1/scopes/home/events").status_code == 503
    store.close()
