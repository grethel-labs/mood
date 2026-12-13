"""The service contract of the Grethel Labs repositories, for a running mood service.

    bin/service OPERATION --config PATH [--format human|json]

validate  check the configuration file; connects nowhere
plan      read the service and say what apply would change (schedules, wallpapers)
apply     put the configured schedules and wallpaper sources where they differ
status    version of the API, time zone, scopes and their moods
health    /healthz over verified TLS, the palette and the mood of home, with the token

Exit codes: 0 done (healthy), 1 failed (unhealthy), 2 invalid configuration,
3 not implemented (backup, restore, upgrade, destroy: OpsTend backs up the volume and
replaces the image). The token is a reference (env:, file: or openbao:) resolved only
while the operation runs; no output contains it. Standard library only, so it runs
from a checkout without the service's dependencies.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import ssl
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mood.palette import InvalidError
from mood.schedule import check_rules
from mood.wallpapers import check_selection

OPERATIONS = ("validate", "plan", "apply", "status", "health")
NOT_IMPLEMENTED = ("backup", "restore", "upgrade", "destroy")
_ENV = re.compile(r"[A-Z_][A-Z0-9_]{0,127}\Z")
_BAO_REF = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+#[A-Za-z0-9_.-]+\Z")


class ContractError(Exception):
    """Something did not work; the message never contains a secret."""


class InvalidConfigError(ContractError):
    """The configuration is not usable: exit code 2."""


@dataclass(frozen=True)
class Settings:
    url: str
    ca_file: str | None
    token_ref: str
    openbao: dict[str, Any] | None
    schedules: list[dict[str, str]] | None
    wallpapers: dict[str, Any] | None


def _object(value: object, where: str, required: set[str], optional: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidConfigError(f"{where}: expected an object")
    unknown = set(value) - required - optional
    if unknown:
        raise InvalidConfigError(f"{where}: unknown {', '.join(sorted(unknown))}")
    missing = required - set(value)
    if missing:
        raise InvalidConfigError(f"{where}: missing {', '.join(sorted(missing))}")
    return value


def _https(value: object, where: str) -> str:
    parts = urllib.parse.urlsplit(str(value))
    if not isinstance(value, str) or parts.scheme != "https" or not parts.hostname:
        raise InvalidConfigError(f"{where}: an https address")
    if parts.username or parts.query or parts.fragment:
        raise InvalidConfigError(f"{where}: no user, query or fragment")
    return value.rstrip("/")


def _ref(value: object, where: str, bao: bool) -> str:
    ref = _object(value, where, {"ref"}, set())["ref"]
    kind, _, rest = str(ref).partition(":")
    if kind == "env" and _ENV.match(rest):
        return str(ref)
    if kind == "file" and rest.startswith("/") and "\n" not in rest:
        return str(ref)
    if kind == "openbao" and _BAO_REF.match(rest):
        if not bao:
            raise InvalidConfigError(f"{where}: an openbao: reference needs the openbao section")
        return str(ref)
    raise InvalidConfigError(f"{where}: env:NAME, file:/absolute/path or openbao:MOUNT/PATH#FIELD")


def _openbao(value: object) -> dict[str, Any]:
    found = _object(value, "openbao", {"url"}, {"tls_ca", "token", "approle"})
    _https(found["url"], "openbao.url")
    if not isinstance(found.get("tls_ca"), str) or not found["tls_ca"].startswith("/"):
        raise InvalidConfigError(
            "openbao.tls_ca: the absolute path of its authority; TLS is always verified"
        )
    if ("token" in found) == ("approle" in found):
        raise InvalidConfigError("openbao: set exactly one of token and approle")
    if "token" in found:
        _ref(found["token"], "openbao.token", bao=False)
    else:
        approle = _object(found["approle"], "openbao.approle", {"role_id", "secret_id"}, set())
        for key in ("role_id", "secret_id"):
            _ref(approle[key], f"openbao.approle.{key}", bao=False)
    return found


def load(path: Path) -> Settings:
    try:
        body = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise InvalidConfigError(f"{path}: not a readable JSON file") from exc
    top = _object(
        body,
        "configuration",
        {"version", "service", "token"},
        {"openbao", "schedules", "wallpapers"},
    )
    if top["version"] != 1:
        raise InvalidConfigError("version: 1")
    service = _object(top["service"], "service", {"url"}, {"ca_file"})
    ca = service.get("ca_file")
    if ca is not None and (not isinstance(ca, str) or not ca.startswith("/")):
        raise InvalidConfigError("service.ca_file: an absolute path")
    bao = _openbao(top["openbao"]) if "openbao" in top else None
    try:
        rules = check_rules(top["schedules"]) if "schedules" in top else None
        selection = check_selection(top["wallpapers"]) if "wallpapers" in top else None
    except InvalidError as exc:
        raise InvalidConfigError(str(exc)) from exc
    return Settings(
        url=_https(service["url"], "service.url"),
        ca_file=ca,
        token_ref=_ref(top["token"], "token", bao=bao is not None),
        openbao=bao,
        schedules=rules,
        wallpapers=selection,
    )


# -- secrets, resolved at run time ----------------------------------------------------------


def _context(ca_file: str | None) -> ssl.SSLContext:
    context = ssl.create_default_context(cafile=ca_file)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def _call(
    url: str,
    ca: str | None,
    method: str = "GET",
    body: Any = None,
    headers: Mapping[str, str] | None = None,
) -> tuple[int, Any]:
    """One HTTPS request; the certificate is always verified."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ContractError("only https addresses are used")
    data = json.dumps(body).encode() if body is not None else None
    sent = {"accept": "application/json", **(headers or {})}
    if data is not None:
        sent["content-type"] = "application/json"
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    connection = http.client.HTTPSConnection(
        parts.hostname, parts.port or 443, timeout=20, context=_context(ca)
    )
    try:
        connection.request(method, path or "/", body=data, headers=sent)
        response = connection.getresponse()
        raw = response.read()
    except ssl.SSLCertVerificationError as exc:
        raise ContractError(
            f"{parts.netloc}: certificate not trusted ({exc.verify_message})"
        ) from None
    except (OSError, http.client.HTTPException) as exc:
        raise ContractError(f"{parts.netloc}: {type(exc).__name__}") from None
    finally:
        connection.close()
    try:
        return response.status, json.loads(raw) if raw else None
    except ValueError:
        return response.status, None


def _bao_token(bao: Mapping[str, Any], env: Mapping[str, str]) -> str:
    if "token" in bao:
        return resolve(bao["token"]["ref"], None, env)
    approle = bao["approle"]
    status, answer = _call(
        f"{bao['url']}/v1/auth/approle/login",
        bao["tls_ca"],
        "POST",
        {
            "role_id": resolve(approle["role_id"]["ref"], None, env),
            "secret_id": resolve(approle["secret_id"]["ref"], None, env),
        },
    )
    token = ((answer or {}).get("auth") or {}).get("client_token")
    if status != 200 or not isinstance(token, str):
        raise ContractError(f"OpenBao refused the AppRole login ({status})")
    return token


def resolve(ref: str, bao: Mapping[str, Any] | None, env: Mapping[str, str]) -> str:
    kind, _, rest = ref.partition(":")
    if kind == "env":
        if not env.get(rest):
            raise ContractError(f"the environment variable {rest} is not set")
        return env[rest]
    if kind == "file":
        try:
            return Path(rest).read_text("utf-8").strip()
        except OSError:
            raise ContractError(f"{rest} cannot be read") from None
    if kind == "openbao" and bao is not None:
        location, _, field = rest.partition("#")
        mount, _, path = location.partition("/")
        quoted = f"{urllib.parse.quote(mount)}/data/{urllib.parse.quote(path)}"
        status, answer = _call(
            f"{bao['url']}/v1/{quoted}",
            bao["tls_ca"],
            headers={"x-vault-token": _bao_token(bao, env)},
        )
        value = (((answer or {}).get("data") or {}).get("data") or {}).get(field)
        if status != 200 or not isinstance(value, str):
            raise ContractError(f"OpenBao has no field {field} at {mount}/{path} ({status})")
        return value
    raise ContractError(f"cannot resolve a {kind} reference")


# -- operations -----------------------------------------------------------------------------


class Client:
    def __init__(self, settings: Settings, env: Mapping[str, str]) -> None:
        self.settings = settings
        self._auth = {
            "authorization": "Bearer " + resolve(settings.token_ref, settings.openbao, env)
        }

    def call(self, method: str, path: str, body: Any = None) -> Any:
        status, answer = _call(
            self.settings.url + path, self.settings.ca_file, method, body, self._auth
        )
        if status != 200:
            raise ContractError(f"{method} {path}: the service answered {status}")
        return answer


def _steps(client: Client) -> list[dict[str, Any]]:
    wanted = client.settings
    steps: list[dict[str, Any]] = []
    if (
        wanted.schedules is not None
        and client.call("GET", "/v1/schedules")["rules"] != wanted.schedules
    ):
        steps.append({"change": "schedules", "rules": len(wanted.schedules)})
    if wanted.wallpapers is not None:
        now = client.call("GET", "/v1/wallpapers")
        if {"default": now["default"], "overrides": now["overrides"]} != wanted.wallpapers:
            steps.append({"change": "wallpapers"})
    return steps


def operate(
    operation: str, settings: Settings, env: Mapping[str, str]
) -> tuple[int, dict[str, Any]]:
    client = Client(settings, env)
    if operation in ("plan", "apply"):
        steps = _steps(client)
        if operation == "apply":
            for step in steps:
                if step["change"] == "schedules":
                    client.call("PUT", "/v1/schedules", {"rules": settings.schedules})
                else:
                    client.call("PUT", "/v1/wallpapers", settings.wallpapers)
            return 0, {"result": "applied" if steps else "unchanged", "steps": steps}
        return 0, {"result": "planned", "steps": steps}
    if operation == "status":
        scopes = client.call("GET", "/v1/scopes")["scopes"]
        for scope in scopes:
            scope["mood"] = client.call("GET", f"/v1/scopes/{scope['scope']}/mood")["id"]
        zone = client.call("GET", "/v1/schedules")["time_zone"]
        return 0, {"result": "ok", "time_zone": zone, "scopes": scopes}
    client.call("GET", "/healthz")
    moods = len(client.call("GET", "/v1/palette")["moods"])
    home = client.call("GET", "/v1/scopes/home/mood")
    return 0, {
        "result": "healthy",
        "palette": moods,
        "home": home["id"],
        "revision": home["revision"],
    }


def _show(result: dict[str, Any], form: str) -> None:
    if form == "json":
        print(json.dumps(result, indent=1))
        return
    for key, value in result.items():
        print(f"{key}: {value if not isinstance(value, list | dict) else json.dumps(value)}")


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(
        prog="bin/service",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("operation", choices=OPERATIONS + NOT_IMPLEMENTED)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--format", choices=("human", "json"), default="human")
    args = parser.parse_args(argv)
    result: dict[str, Any] = {"service": "mood", "operation": args.operation}
    if args.operation in NOT_IMPLEMENTED:
        _show({**result, "result": "not_implemented"}, args.format)
        return 3
    try:
        settings = load(args.config)
        if args.operation == "validate":
            code, found = 0, {"result": "valid"}
        else:
            code, found = operate(args.operation, settings, env)
    except InvalidConfigError as exc:
        code, found = 2, {"result": "invalid", "reason": str(exc)}
    except ContractError as exc:
        failed = "unhealthy" if args.operation == "health" else "failed"
        code, found = 1, {"result": failed, "reason": str(exc)}
    _show({**result, **found}, args.format)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
