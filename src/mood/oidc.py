"""Signing people in with OpenID Connect (the identity service, authentik).

Authorization Code flow with PKCE (S256), ``state`` bound to the browser by a cookie,
``nonce``. The ID token comes straight from the token endpoint and is still checked
against the provider's published keys (asymmetric algorithms only), with issuer,
audience, ``azp``, expiry and nonce. The token, key and userinfo endpoints must be on
the issuer's host. Every connection verifies the provider's certificate: against
``MOOD_OIDC_CA_FILE`` or ``MOOD_OIDC_CA_PEM`` when given, else against the system's
authorities. Nothing turns that off.

Whether a person may change the mood is decided by the group claim (``groups``, from the
``profile`` scope in authentik): the editors group must be in it. The group lives in the
Directory (FreeIPA); authentik takes it from there.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import ssl
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

import httpx
import jwt

from mood.config import Oidc
from mood.text import one_line

ALGORITHMS = (
    "RS256",
    "RS384",
    "RS512",
    "PS256",
    "PS384",
    "PS512",
    "ES256",
    "ES384",
    "ES512",
    "EdDSA",
)
PENDING_SECONDS = 600
MAX_PENDING = 1000
CACHE_SECONDS = 3600
CALLBACK = "/auth/callback"


class OidcError(Exception):
    """Why signing in did not work, in a sentence that is safe to show."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class Pending:
    verifier: str
    nonce: str
    browser: str
    created: float = field(default_factory=time.monotonic)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _host(url: str) -> str:
    return urlsplit(url).netloc.lower()


class OidcClient:
    def __init__(
        self,
        settings: Oidc,
        public_url: str,
        editors_group: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.redirect_uri = public_url.rstrip("/") + CALLBACK
        self.editors_group = editors_group
        self.transport = transport
        self.pending: dict[str, Pending] = {}
        self._discovery: tuple[float, dict[str, Any]] | None = None
        self._keys: tuple[float, dict[str, Any]] | None = None

    def _http(self) -> httpx.AsyncClient:
        verify: ssl.SSLContext | bool = True
        if self.settings.ca_file is not None:
            verify = ssl.create_default_context(cafile=str(self.settings.ca_file))
        elif self.settings.ca_pem:
            verify = ssl.create_default_context(cadata=self.settings.ca_pem)
        return httpx.AsyncClient(
            timeout=15, verify=verify, transport=self.transport, follow_redirects=False
        )

    async def _get(self, url: str, **headers: str) -> dict[str, Any]:
        try:
            async with self._http() as client:
                response = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise OidcError(
                f"the identity provider cannot be reached ({type(exc).__name__})"
            ) from exc
        if response.status_code != 200:
            raise OidcError(f"the identity provider answered {response.status_code}")
        try:
            found = response.json()
        except ValueError as exc:
            raise OidcError("the identity provider did not answer with JSON") from exc
        if not isinstance(found, dict):
            raise OidcError("the identity provider did not answer with JSON")
        return found

    async def discovery(self) -> dict[str, Any]:
        if self._discovery and time.monotonic() - self._discovery[0] < CACHE_SECONDS:
            return self._discovery[1]
        issuer = self.settings.issuer
        found = await self._get(f"{issuer}/.well-known/openid-configuration")
        if str(found.get("issuer", "")).rstrip("/") != issuer:
            raise OidcError("the provider names another issuer than the one configured")
        for needed in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not str(found.get(needed, "")).startswith("https://"):
                raise OidcError(f"the provider names no https address for {needed}")
        for server_side in ("token_endpoint", "jwks_uri", "userinfo_endpoint"):
            value = found.get(server_side)
            if value is not None and _host(str(value)) != _host(issuer):
                raise OidcError(f"the provider's {server_side} is not on the issuer's host")
        self._discovery = (time.monotonic(), found)
        return found

    async def _key_set(self, refresh: bool) -> dict[str, Any]:
        if not refresh and self._keys and time.monotonic() - self._keys[0] < CACHE_SECONDS:
            return self._keys[1]
        found = await self._get((await self.discovery())["jwks_uri"])
        self._keys = (time.monotonic(), found)
        return found

    async def start(self) -> tuple[str, str]:
        """Where to send the browser, and the value for its sign-in cookie."""
        now = time.monotonic()
        self.pending = {k: p for k, p in self.pending.items() if now - p.created < PENDING_SECONDS}
        if len(self.pending) >= MAX_PENDING:
            raise OidcError("too many sign-ins at once; try again in a few minutes")
        found = await self.discovery()
        state, nonce, verifier, browser = (secrets.token_urlsafe(32) for _ in range(4))
        self.pending[state] = Pending(verifier, nonce, browser)
        query = {
            "response_type": "code",
            "client_id": self.settings.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": " ".join(self.settings.scopes),
            "state": state,
            "nonce": nonce,
            "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
            "code_challenge_method": "S256",
        }
        return f"{found['authorization_endpoint']}?{urlencode(query)}", browser

    async def finish(self, state: str, code: str, browser: str) -> dict[str, Any]:
        """The checked claims of the person who signed in."""
        pending = self.pending.pop(state, None)
        if pending is None or time.monotonic() - pending.created > PENDING_SECONDS:
            raise OidcError("this sign-in has expired; start again")
        if not browser or not secrets.compare_digest(pending.browser, browser):
            raise OidcError("this sign-in was started in another browser; start again")
        found = await self.discovery()
        client_id = quote(self.settings.client_id, safe="")
        pair = f"{client_id}:{quote(self.settings.client_secret, safe='')}"
        try:
            async with self._http() as client:
                response = await client.post(
                    found["token_endpoint"],
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": self.redirect_uri,
                        "code_verifier": pending.verifier,
                    },
                    headers={
                        "accept": "application/json",
                        "authorization": "Basic " + base64.b64encode(pair.encode()).decode(),
                    },
                )
        except httpx.HTTPError as exc:
            raise OidcError(
                f"the identity provider cannot be reached ({type(exc).__name__})"
            ) from exc
        if response.status_code != 200:
            raise OidcError(f"the identity provider refused the sign-in ({response.status_code})")
        try:
            tokens = response.json()
        except ValueError as exc:
            raise OidcError("the identity provider did not answer with JSON") from exc
        claims = await self.verify(str(tokens.get("id_token", "")), pending.nonce)
        if (
            self.settings.groups_claim not in claims
            and found.get("userinfo_endpoint")
            and tokens.get("access_token")
        ):
            info = await self._get(
                found["userinfo_endpoint"], authorization=f"Bearer {tokens['access_token']}"
            )
            if info.get("sub") == claims["sub"]:
                claims = {**info, **claims}
        return claims

    async def verify(self, token: str, nonce: str) -> dict[str, Any]:
        if not token:
            raise OidcError("the identity provider sent no ID token")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise OidcError("the ID token cannot be read") from exc
        algorithm = header.get("alg")
        if algorithm not in ALGORITHMS:
            raise OidcError("the ID token is not signed with an accepted algorithm")
        key = await self._key(header.get("kid"), algorithm)
        discovery = await self.discovery()
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                key=key,
                algorithms=[algorithm],
                audience=self.settings.client_id,
                issuer=discovery["issuer"],
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
                leeway=60,
            )
        except jwt.PyJWTError as exc:
            raise OidcError("the ID token is not valid") from exc
        if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
            raise OidcError("the ID token belongs to another sign-in")
        audience = claims["aud"]
        if (
            isinstance(audience, list)
            and len(audience) > 1
            and claims.get("azp") != self.settings.client_id
        ):
            raise OidcError("the ID token was issued to another application")
        return claims

    async def _key(self, kid: str | None, algorithm: str) -> Any:
        for refresh in (False, True):  # an unknown key is fetched once
            for entry in (await self._key_set(refresh)).get("keys", []):
                if isinstance(entry, dict) and (kid is None or entry.get("kid") == kid):
                    try:
                        return jwt.PyJWK(entry, algorithm=algorithm).key
                    except jwt.PyJWTError:
                        continue
        raise OidcError("the provider does not publish the key of this ID token")

    def groups(self, claims: dict[str, Any]) -> list[str]:
        value: Any = claims
        for part in self.settings.groups_claim.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if isinstance(value, str):
            return [value]
        return [str(g) for g in value] if isinstance(value, list) else []

    def member(self, claims: dict[str, Any]) -> bool:
        return self.editors_group in self.groups(claims)

    @staticmethod
    def display_name(claims: dict[str, Any]) -> str:
        for key in ("preferred_username", "name", "email", "sub"):
            if claims.get(key):
                return one_line(str(claims[key]))[:64]
        return "someone"
