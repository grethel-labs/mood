from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from fake_provider import CLIENT_ID, CLIENT_SECRET, ISSUER, Provider
from helpers import PUBLIC, make
from mood.config import Oidc
from mood.store import Store

Setup = tuple[TestClient, Store, Provider]


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[Setup]:
    provider = Provider()
    oidc = Oidc(issuer=ISSUER.rstrip("/"), client_id=CLIENT_ID, client_secret=CLIENT_SECRET)
    app, store = make(tmp_path, oidc=oidc, oidc_transport=provider.transport)
    with TestClient(app, base_url=PUBLIC, follow_redirects=False) as client:
        yield client, store, provider
    store.close()


def sign_in(client: TestClient, provider: Provider) -> httpx.Response:
    start = client.get("/auth/login")
    assert start.status_code == 303
    location = start.headers["location"]
    assert location.startswith("https://auth.example.test/application/o/authorize/?")
    code = provider.authorize(location)
    state = dict(p.split("=", 1) for p in location.split("?", 1)[1].split("&"))["state"]
    response: httpx.Response = client.get("/auth/callback", params={"state": state, "code": code})
    return response


def test_a_mood_editor_signs_in_and_changes_the_mood(setup: Setup) -> None:
    client, _, provider = setup
    done = sign_in(client, provider)
    assert done.status_code == 303
    assert done.headers["location"] == "/"
    cookie = done.headers["set-cookie"]
    assert "mood_session=" in cookie
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
        assert attribute.lower() in cookie.lower()
    me = client.get("/v1/me").json()
    assert (me["kind"], me["name"], me["write"], me["sign_in"]) == ("person", "anna", True, True)
    put = client.put("/v1/scopes/home/mood", json={"id": "zen"}, headers={"origin": PUBLIC})
    assert put.status_code == 200
    out = client.post("/auth/logout", headers={"origin": PUBLIC})
    assert out.status_code == 204
    assert client.get("/v1/me").json()["kind"] == "none"


def test_not_in_group_gets_no_session(setup: Setup) -> None:
    client, _, provider = setup
    provider.groups = ["family"]
    done = sign_in(client, provider)
    assert done.status_code == 403
    assert "mood-editors" in done.text
    assert "mood_session" not in done.headers.get("set-cookie", "")
    assert client.get("/v1/me").json()["kind"] == "none"


def test_groups_from_userinfo(setup: Setup) -> None:
    client, _, provider = setup
    provider.groups = None
    provider.userinfo_groups = ["mood-editors"]
    assert sign_in(client, provider).status_code == 303


@pytest.mark.parametrize(
    "claims",
    [
        {"nonce": "another"},
        {"aud": "someone-else"},
        {"iss": "https://evil.example.test/"},
        {"exp": 1000},
        {"sub": None},
        {"aud": [CLIENT_ID, "other"], "azp": "other"},
    ],
)
def test_bad_id_tokens_give_no_session(setup: Setup, claims: dict[str, object]) -> None:
    client, _, provider = setup
    provider.claims = claims
    done = sign_in(client, provider)
    assert done.status_code == 400
    assert client.get("/v1/me").json()["kind"] == "none"


@pytest.mark.parametrize("algorithm", ["none", "HS256"])
def test_only_asymmetric_signatures(setup: Setup, algorithm: str) -> None:
    client, _, provider = setup
    provider.algorithm = algorithm
    assert sign_in(client, provider).status_code == 400


def test_a_key_the_provider_does_not_publish(setup: Setup) -> None:
    client, _, provider = setup
    sign_in(client, provider)  # the service keeps the published keys
    client.post("/auth/logout", headers={"origin": PUBLIC})
    provider.kid = "k2"  # signs with a key id it does not publish
    published = provider.key
    provider.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    provider.published = published
    assert sign_in(client, provider).status_code == 400


def test_token_endpoint_on_another_host(setup: Setup) -> None:
    client, _, provider = setup
    provider.token_endpoint = "https://elsewhere.example.test/token/"
    start = client.get("/auth/login")
    assert start.status_code == 502


def test_state_from_another_browser(setup: Setup, tmp_path: Path) -> None:
    client, _, provider = setup
    start = client.get("/auth/login")
    code = provider.authorize(start.headers["location"])
    state = dict(p.split("=", 1) for p in start.headers["location"].split("?", 1)[1].split("&"))[
        "state"
    ]
    client.cookies.clear()
    done = client.get("/auth/callback", params={"state": state, "code": code})
    assert done.status_code == 400


def test_a_state_is_used_once(setup: Setup) -> None:
    client, _, provider = setup
    start = client.get("/auth/login")
    location = start.headers["location"]
    state = dict(p.split("=", 1) for p in location.split("?", 1)[1].split("&"))["state"]
    assert (
        client.get(
            "/auth/callback", params={"state": state, "code": provider.authorize(location)}
        ).status_code
        == 303
    )
    assert (
        client.get(
            "/auth/callback", params={"state": state, "code": provider.authorize(location)}
        ).status_code
        == 400
    )


def test_provider_error_and_missing_setup(setup: Setup, tmp_path: Path) -> None:
    client, *_ = setup
    assert client.get("/auth/callback", params={"error": "access_denied"}).status_code == 400
    app, store = make(tmp_path / "plain")
    with TestClient(app, base_url=PUBLIC) as plain:
        assert plain.get("/auth/login").status_code == 404
    store.close()


def test_the_client_secret_goes_only_to_the_token_endpoint(setup: Setup) -> None:
    client, _, provider = setup
    sign_in(client, provider)
    for request in provider.requests:
        carries = CLIENT_SECRET in str(request.url) or "authorization" in request.headers
        assert (
            not carries
            or str(request.url) == provider.token_endpoint
            or "userinfo" in str(request.url)
        )


def test_the_providers_certificate_is_checked_against_the_given_authority(tmp_path: Path) -> None:
    """A real HTTPS provider address: with an authority that did not sign its
    certificate, discovery fails; nothing switches the check off."""
    from datetime import UTC, datetime

    from helpers import running
    from mood import tls
    from mood.oidc import OidcClient, OidcError

    served, other = tls.Files(tmp_path / "served"), tls.Files(tmp_path / "other")
    tls.ensure(served, tls.names_for([]), datetime.now(UTC))
    tls.ensure(other, tls.names_for([]), datetime.now(UTC))
    app, store = make(tmp_path / "data")
    with running(app, ssl_certfile=str(served.cert), ssl_keyfile=str(served.key)) as base:
        issuer = base.replace("127.0.0.1", "localhost")
        wrong = Oidc(issuer=issuer, client_id="c", client_secret="s", ca_pem=other.ca.read_text())
        right = Oidc(issuer=issuer, client_id="c", client_secret="s", ca_pem=served.ca.read_text())
        import asyncio

        with pytest.raises(OidcError, match="cannot be reached"):
            asyncio.run(OidcClient(wrong, PUBLIC, "mood-editors").discovery())
        with pytest.raises(OidcError, match="answered 404"):  # trusted; just not a provider
            asyncio.run(OidcClient(right, PUBLIC, "mood-editors").discovery())
    store.close()
