"""Settings, from environment variables (``MOOD_*``). Nothing here is ever logged whole:
the secrets are kept out of ``repr``."""

from __future__ import annotations

import ipaddress
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_PORT = 8446
Network = ipaddress.IPv4Network | ipaddress.IPv6Network


class ConfigError(ValueError):
    """A setting is not usable; the message names the variable, never a secret value."""


def _https_url(name: str, value: str) -> str:
    value = value.strip().rstrip("/")
    parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise ConfigError(f"{name}: an https address without user, query or fragment")
    return value


def _networks(value: str) -> tuple[Network, ...]:
    out: list[Network] = []
    for part in (p.strip() for p in value.split(",")):
        if not part:
            continue
        try:
            out.append(ipaddress.ip_network(part, strict=False))
        except ValueError as exc:
            raise ConfigError(f"MOOD_READ_NETWORKS: {part!r} is not a network") from exc
    return tuple(out)


def _bool(name: str, value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("", "0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name}: true or false")


@dataclass(frozen=True)
class Oidc:
    issuer: str
    client_id: str
    client_secret: str = field(repr=False)
    ca_file: Path | None = None
    ca_pem: str | None = None
    groups_claim: str = "groups"
    scopes: tuple[str, ...] = ("openid", "profile", "email")


def _oidc(env: Mapping[str, str]) -> Oidc:
    def get(name: str, default: str = "") -> str:
        return env.get(name, default).strip()

    missing = [
        n
        for n in ("MOOD_OIDC_CLIENT_ID", "MOOD_OIDC_CLIENT_SECRET", "MOOD_PUBLIC_URL")
        if not get(n)
    ]
    if missing:
        raise ConfigError("sign-in needs " + ", ".join(missing))
    ca = get("MOOD_OIDC_CA_FILE")
    ca_pem = env.get("MOOD_OIDC_CA_PEM", "").strip() or None
    if ca and ca_pem:
        raise ConfigError("MOOD_OIDC_CA_FILE or MOOD_OIDC_CA_PEM, not both")
    if ca_pem and "-----BEGIN CERTIFICATE-----" not in ca_pem:
        raise ConfigError("MOOD_OIDC_CA_PEM: a PEM certificate")
    scopes = tuple(get("MOOD_OIDC_SCOPES", "openid profile email").split())
    if "openid" not in scopes:
        raise ConfigError("MOOD_OIDC_SCOPES: must include openid")
    return Oidc(
        issuer=_https_url("MOOD_OIDC_ISSUER", get("MOOD_OIDC_ISSUER")),
        client_id=get("MOOD_OIDC_CLIENT_ID"),
        client_secret=get("MOOD_OIDC_CLIENT_SECRET"),
        ca_file=Path(ca) if ca else None,
        ca_pem=ca_pem,
        groups_claim=get("MOOD_OIDC_GROUPS_CLAIM", "groups") or "groups",
        scopes=scopes,
    )


@dataclass(frozen=True)
class Config:
    data_dir: Path = Path("/data")
    host: str = "127.0.0.1"  # the image sets MOOD_HOST to listen on every address
    port: int = DEFAULT_PORT
    public_url: str = ""
    time_zone: str = "UTC"
    read_networks: tuple[Network, ...] = ()
    editors_group: str = "mood-editors"
    session_hours: float = 8.0
    oidc: Oidc | None = None
    opstend_token: str = field(default="", repr=False)
    tls_cert_file: Path | None = None
    tls_key_file: Path | None = None
    tls_auto: bool = False
    tls_names: tuple[str, ...] = ()

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.time_zone)

    @property
    def database(self) -> Path:
        return self.data_dir / "mood.db"

    @property
    def origin(self) -> str:
        parts = urlsplit(self.public_url)
        return f"{parts.scheme}://{parts.netloc}" if self.public_url else ""

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Config:
        def get(name: str, default: str = "") -> str:
            return env.get(name, default).strip()

        try:
            port = int(get("MOOD_PORT", str(DEFAULT_PORT)))
        except ValueError as exc:
            raise ConfigError("MOOD_PORT: a port number") from exc
        if not 1 <= port <= 65535:
            raise ConfigError("MOOD_PORT: a port number")
        zone = get("MOOD_TIME_ZONE", "UTC") or "UTC"
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ConfigError(f"MOOD_TIME_ZONE: {zone!r} is not an IANA time zone") from exc
        try:
            hours = float(get("MOOD_SESSION_HOURS", "8"))
        except ValueError as exc:
            raise ConfigError("MOOD_SESSION_HOURS: a number of hours") from exc
        if not 0.25 <= hours <= 168:
            raise ConfigError("MOOD_SESSION_HOURS: from 0.25 to 168")
        group = get("MOOD_EDITORS_GROUP", "mood-editors")
        if not group or len(group) > 255:
            raise ConfigError("MOOD_EDITORS_GROUP: the name of a group")
        public_url = get("MOOD_PUBLIC_URL")
        if public_url:
            public_url = _https_url("MOOD_PUBLIC_URL", public_url)
        oidc = _oidc(env) if get("MOOD_OIDC_ISSUER") else None
        cert, key = get("MOOD_TLS_CERT_FILE"), get("MOOD_TLS_KEY_FILE")
        if bool(cert) != bool(key):
            raise ConfigError("MOOD_TLS_CERT_FILE and MOOD_TLS_KEY_FILE go together")
        return cls(
            data_dir=Path(get("MOOD_DATA_DIR", "/data") or "/data"),
            host=get("MOOD_HOST", "127.0.0.1") or "127.0.0.1",
            port=port,
            public_url=public_url,
            time_zone=zone,
            read_networks=_networks(get("MOOD_READ_NETWORKS")),
            editors_group=group,
            session_hours=hours,
            oidc=oidc,
            opstend_token=get("MOOD_OPSTEND_TOKEN"),
            tls_cert_file=Path(cert) if cert else None,
            tls_key_file=Path(key) if key else None,
            tls_auto=_bool("MOOD_TLS_AUTO", get("MOOD_TLS_AUTO")),
            tls_names=tuple(n.strip() for n in get("MOOD_TLS_NAMES").split(",") if n.strip()),
        )
