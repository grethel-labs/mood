"""Who is asking, and what they may do.

In this order: a bearer token (devices, automations, OpsTend), a session of a person who
signed in as a member of the editors group, an address of the home network (read only).
A token that is sent but not known is refused, wherever it comes from.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from fastapi import HTTPException, Request

from mood.config import Config
from mood.store import Store

SESSION_COOKIE = "mood_session"
UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True)
class Principal:
    kind: str  # token, person, network or none
    name: str
    read: bool
    write: bool


NOBODY = Principal("none", "", read=False, write=False)


def _from_network(request: Request, config: Config) -> bool:
    if not config.read_networks or request.client is None:
        return False
    try:
        address = ipaddress.ip_address(request.client.host)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return any(address in network for network in config.read_networks)


def identify(request: Request, store: Store, config: Config) -> Principal:
    header = request.headers.get("authorization")
    if header is not None:
        scheme, _, value = header.partition(" ")
        found = store.token_scope(value.strip()) if scheme.lower() == "bearer" else None
        if found is None:
            raise HTTPException(401, "unknown token", headers={"WWW-Authenticate": "Bearer"})
        name, scope = found
        return Principal("token", name, read=True, write=scope == "write")
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        session = store.session(cookie)
        if session is not None:
            return Principal("person", session["name"], read=True, write=True)
    if _from_network(request, config):
        return Principal("network", "", read=True, write=False)
    return NOBODY


def require(request: Request, store: Store, config: Config, *, write: bool) -> Principal:
    who = identify(request, store, config)
    if not who.read:
        raise HTTPException(
            401, "a token or a sign-in is needed", headers={"WWW-Authenticate": "Bearer"}
        )
    if write and not who.write:
        raise HTTPException(
            403 if who.kind == "token" else 401, "this needs the right to change the mood"
        )
    # A browser sends the session cookie with any request to this address; only the
    # service's own page may change something with it.
    if (
        who.kind == "person"
        and request.method in UNSAFE
        and (not config.origin or request.headers.get("origin") != config.origin)
    ):
        raise HTTPException(403, "a change with a sign-in must come from the service's own page")
    return who
