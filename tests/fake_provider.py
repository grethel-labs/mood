"""A stand-in OpenID Connect provider (authentik's shape), served to the service through
httpx's mock transport. Tests change its fields to make it misbehave."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "https://auth.example.test/application/o/mood/"
CLIENT_ID = "mood-client"
CLIENT_SECRET = "a-client-secret-for-tests-only"


class Provider:
    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.published: rsa.RSAPrivateKey | None = None  # another key than the signing one
        self.kid = "k1"
        self.groups: list[str] | None = ["mood-editors", "family"]
        self.userinfo_groups: list[str] | None = None
        self.claims: dict[str, Any] = {}  # overrides of the ID token's claims
        self.algorithm = "RS256"
        self.token_endpoint = "https://auth.example.test/application/o/token/"
        self.codes: dict[str, dict[str, str]] = {}
        self.requests: list[httpx.Request] = []

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def authorize(self, url: str) -> str:
        """What the provider does in the browser: a code for this request."""
        query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert query["response_type"] == "code"
        assert query["client_id"] == CLIENT_ID
        assert query["code_challenge_method"] == "S256"
        code = secrets.token_urlsafe(16)
        self.codes[code] = query
        return code

    def _id_token(self, request: dict[str, str]) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": "a1b2c3",
            "iat": now,
            "exp": now + 300,
            "nonce": request["nonce"],
            "preferred_username": "anna",
        }
        if self.groups is not None:
            claims["groups"] = self.groups
        claims.update(self.claims)
        claims = {k: v for k, v in claims.items() if v is not None}
        if self.algorithm == "none":
            header = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=")
            body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=")
            return (header + b"." + body + b".").decode()
        if self.algorithm == "HS256":
            return jwt.encode(claims, CLIENT_SECRET + "-padding-to-32-bytes!", algorithm="HS256")
        return jwt.encode(claims, self.key, algorithm=self.algorithm, headers={"kid": self.kid})

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if url == ISSUER + ".well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": ISSUER,
                    "authorization_endpoint": "https://auth.example.test/application/o/authorize/",
                    "token_endpoint": self.token_endpoint,
                    "userinfo_endpoint": "https://auth.example.test/application/o/userinfo/",
                    "jwks_uri": ISSUER + "jwks/",
                    "id_token_signing_alg_values_supported": ["RS256"],
                },
            )
        if url == ISSUER + "jwks/":
            shown = self.published or self.key
            public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(shown.public_key()))
            kid = "k1" if self.published else self.kid
            return httpx.Response(200, json={"keys": [{**public, "kid": kid, "alg": "RS256"}]})
        if url == self.token_endpoint and request.method == "POST":
            basic = base64.b64decode(request.headers["authorization"].split()[1]).decode()
            if basic != f"{CLIENT_ID}:{CLIENT_SECRET}":
                return httpx.Response(401, json={"error": "invalid_client"})
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            asked = self.codes.pop(form.get("code", ""), None)
            if asked is None or form["redirect_uri"] != asked["redirect_uri"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest())
                .decode()
                .rstrip("=")
            )
            if challenge != asked["code_challenge"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(
                200,
                json={
                    "id_token": self._id_token(asked),
                    "access_token": "at",
                    "token_type": "Bearer",
                },
            )
        if url == "https://auth.example.test/application/o/userinfo/":
            return httpx.Response(200, json={"sub": "a1b2c3", "groups": self.userinfo_groups or []})
        return httpx.Response(404)
