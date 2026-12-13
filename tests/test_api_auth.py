import ipaddress
from pathlib import Path

from fastapi.testclient import TestClient

from helpers import PUBLIC, make
from mood.store import Store


def network_client(tmp_path: Path, address: str) -> tuple[TestClient, Store]:
    app, store = make(tmp_path, read_networks=(ipaddress.ip_network("192.168.1.0/24"),))
    return TestClient(app, base_url="https://testserver", client=(address, 50000)), store


def test_the_home_network_reads_without_a_token(tmp_path: Path) -> None:
    client, store = network_client(tmp_path, "192.168.1.20")
    with client:
        assert client.get("/v1/scopes/home/mood").status_code == 200
        assert client.put("/v1/scopes/home/mood", json={"id": "zen"}).status_code == 401
        assert client.get("/v1/me").json()["kind"] == "network"
    store.close()


def test_other_networks_do_not(tmp_path: Path) -> None:
    client, store = network_client(tmp_path, "198.51.100.7")
    with client:
        assert client.get("/v1/scopes/home/mood").status_code == 401
    store.close()


def test_a_wrong_token_is_refused_even_at_home(tmp_path: Path) -> None:
    client, store = network_client(tmp_path, "192.168.1.20")
    with client:
        bad = {"authorization": "Bearer mood_nope"}
        assert client.get("/v1/scopes/home/mood", headers=bad).status_code == 401
        assert (
            client.get("/v1/scopes/home/mood", headers={"authorization": "Basic x"}).status_code
            == 401
        )
    store.close()


def test_write_needs_a_write_token(tmp_path: Path) -> None:
    app, store = make(tmp_path)
    read = {"authorization": "Bearer " + store.add_token("hass", "read")}
    with TestClient(app, base_url="https://testserver") as client:
        assert (
            client.put("/v1/scopes/home/mood", headers=read, json={"id": "zen"}).status_code == 403
        )
        assert client.delete("/v1/scopes/a/mood", headers=read).status_code == 403
    store.close()


def test_revoked_token_stops_at_once(tmp_path: Path) -> None:
    app, store = make(tmp_path)
    token = {"authorization": "Bearer " + store.add_token("hass", "write")}
    with TestClient(app, base_url="https://testserver") as client:
        assert client.get("/v1/scopes/home/mood", headers=token).status_code == 200
        other = Store(store.path)  # the command line, in another process
        other.revoke_token("hass")
        other.close()
        assert client.get("/v1/scopes/home/mood", headers=token).status_code == 401
    store.close()


def test_session_write_needs_same_origin(tmp_path: Path) -> None:
    app, store = make(tmp_path)
    session = store.add_session("sub-1", "anna", hours=8)
    with TestClient(
        app, base_url="https://testserver", cookies={"mood_session": session}
    ) as client:
        assert client.get("/v1/scopes/home/mood").status_code == 200
        me = client.get("/v1/me").json()
        assert (me["kind"], me["name"], me["write"]) == ("person", "anna", True)
        body = {"id": "zen"}
        assert client.put("/v1/scopes/home/mood", json=body).status_code == 403
        evil = {"origin": "https://evil.example"}
        assert client.put("/v1/scopes/home/mood", json=body, headers=evil).status_code == 403
        ok = client.put("/v1/scopes/home/mood", json=body, headers={"origin": PUBLIC})
        assert ok.status_code == 200
    store.close()


def test_an_ended_session_is_nobody(tmp_path: Path) -> None:
    app, store = make(tmp_path)
    session = store.add_session("sub-1", "anna", hours=8)
    store.end_sessions()
    with TestClient(
        app, base_url="https://testserver", cookies={"mood_session": session}
    ) as client:
        assert client.get("/v1/scopes/home/mood").status_code == 401
    store.close()
