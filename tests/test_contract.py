"""bin/service against a real HTTPS server, with the token from env, file or OpenBao."""

import json
import ssl
import subprocess
import sys
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest
import yaml

from helpers import make, running
from mood import contract, tls

ROOT = Path(__file__).resolve().parents[1]
RULES = [
    {"scope": "home", "at": "06:30", "mood": "dawn"},
    {"scope": "kids", "at": "19:00", "mood": "calm"},
]


@pytest.fixture
def certs(tmp_path: Path) -> tls.Files:
    files = tls.Files(tmp_path / "tls")
    tls.ensure(files, tls.names_for([]), datetime.now(UTC))
    return files


@pytest.fixture
def server(tmp_path: Path, certs: tls.Files) -> Iterator[tuple[str, str]]:
    app, store = make(tmp_path / "data")
    token = store.add_token("contract", "write")
    with running(app, ssl_certfile=str(certs.cert), ssl_keyfile=str(certs.key)) as base:
        yield base.replace("127.0.0.1", "localhost"), token
    store.close()


def config(tmp_path: Path, url: str, ca: Path, token_ref: str, **extra: Any) -> Path:
    path = tmp_path / "mood.json"
    body = {
        "version": 1,
        "service": {"url": url, "ca_file": str(ca)},
        "token": {"ref": token_ref},
        **extra,
    }
    path.write_text(json.dumps(body))
    return path


def run(*args: str, env: dict[str, str] | None = None) -> tuple[int, Any, str]:
    done = subprocess.run(
        [sys.executable, str(ROOT / "bin" / "service"), *args, "--format", "json"],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", **(env or {})},
        timeout=60,
        check=False,
    )
    return done.returncode, json.loads(done.stdout) if done.stdout.strip() else None, done.stderr


def test_validate_needs_no_connection(tmp_path: Path, certs: tls.Files) -> None:
    path = config(
        tmp_path, "https://mood.example.test:8446", certs.ca, "env:MOOD_TOKEN", schedules=RULES
    )
    code, out, _ = run("validate", "--config", str(path))
    assert code == 0
    assert out["result"] == "valid"


@pytest.mark.parametrize(
    "change",
    [
        {"service": {"url": "http://mood.example.test"}},
        {"service": {"url": "https://mood.example.test", "verify": False}},
        {"token": {"ref": "plain-text-token"}},
        {"token": {"ref": "openbao:opstend/apps/mood/clients/x#token"}},
        {"schedules": [{"scope": "home", "at": "25:00", "mood": "dawn"}]},
        {"wallpapers": {"default": "slideshow", "overrides": {}}},
        {"version": 2},
        {"extra": True},
    ],
)
def test_invalid_configurations(tmp_path: Path, certs: tls.Files, change: dict[str, Any]) -> None:
    path = config(tmp_path, "https://mood.example.test", certs.ca, "env:MOOD_TOKEN")
    body = {**json.loads(path.read_text()), **change}
    path.write_text(json.dumps(body))
    code, out, _ = run("validate", "--config", str(path))
    assert code == 2
    assert out["result"] == "invalid"


def test_plan_apply_status_health(
    tmp_path: Path, certs: tls.Files, server: tuple[str, str]
) -> None:
    url, token = server
    wallpapers = {"default": "generated", "overrides": {"night": "photo"}}
    path = config(tmp_path, url, certs.ca, "env:MOOD_TOKEN", schedules=RULES, wallpapers=wallpapers)
    env = {"MOOD_TOKEN": token}
    code, plan, _ = run("plan", "--config", str(path), env=env)
    assert code == 0
    assert [s["change"] for s in plan["steps"]] == ["schedules", "wallpapers"]
    code, applied, _ = run("apply", "--config", str(path), env=env)
    assert code == 0
    assert applied["result"] == "applied"
    code, again, _ = run("plan", "--config", str(path), env=env)
    assert again["steps"] == []
    code, status, _ = run("status", "--config", str(path), env=env)
    assert code == 0
    assert status["scopes"][0]["scope"] == "home"
    assert status["time_zone"] == "UTC"
    code, health, _ = run("health", "--config", str(path), env=env)
    assert code == 0
    assert health["result"] == "healthy"
    for output in (plan, applied, status, health):
        assert token not in json.dumps(output)


def test_health_fails_without_trust_or_with_a_wrong_token(
    tmp_path: Path, certs: tls.Files, server: tuple[str, str]
) -> None:
    url, token = server
    other = tls.Files(tmp_path / "other")
    tls.ensure(other, tls.names_for([]), datetime.now(UTC))
    path = config(tmp_path, url, other.ca, "env:MOOD_TOKEN")
    code, out, _ = run("health", "--config", str(path), env={"MOOD_TOKEN": token})
    assert code == 1
    assert out["result"] == "unhealthy"
    assert "certificate" in out["reason"].lower()
    path = config(tmp_path, url, certs.ca, "env:MOOD_TOKEN")
    code, out, _ = run("health", "--config", str(path), env={"MOOD_TOKEN": "mood_wrong"})
    assert code == 1
    assert "mood_wrong" not in json.dumps(out)


def test_not_implemented(tmp_path: Path, certs: tls.Files) -> None:
    path = config(tmp_path, "https://mood.example.test", certs.ca, "env:MOOD_TOKEN")
    code, out, _ = run("backup", "--config", str(path))
    assert code == 3
    assert out["result"] == "not_implemented"


class FakeBao(BaseHTTPRequestHandler):
    secrets: ClassVar[dict[str, dict[str, str]]] = {}

    def log_message(self, *args: object) -> None:
        pass

    def _send(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if self.path == "/v1/auth/approle/login" and body == {"role_id": "r", "secret_id": "s"}:
            self._send(200, {"auth": {"client_token": "bao-token"}})
        else:
            self._send(400, {"errors": ["no"]})

    def do_GET(self) -> None:
        if self.headers.get("x-vault-token") != "bao-token":
            self._send(403, {"errors": ["permission denied"]})
        elif self.path in self.secrets:
            self._send(200, {"data": {"data": self.secrets[self.path]}})
        else:
            self._send(404, {"errors": []})


def test_the_token_comes_from_openbao_at_run_time(
    tmp_path: Path, certs: tls.Files, server: tuple[str, str]
) -> None:
    url, token = server
    FakeBao.secrets = {"/v1/opstend/data/apps/mood/clients/contract": {"token": token}}
    bao = ThreadingHTTPServer(("127.0.0.1", 0), FakeBao)
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certs.cert, certs.key)
    bao.socket = context.wrap_socket(bao.socket, server_side=True)
    threading.Thread(target=bao.serve_forever, daemon=True).start()
    secret_file = tmp_path / "secret-id"
    secret_file.write_text("s\n")
    openbao = {
        "url": f"https://localhost:{bao.server_address[1]}",
        "tls_ca": str(certs.ca),
        "approle": {
            "role_id": {"ref": "env:BAO_ROLE"},
            "secret_id": {"ref": f"file:{secret_file}"},
        },
    }
    path = config(
        tmp_path, url, certs.ca, "openbao:opstend/apps/mood/clients/contract#token", openbao=openbao
    )
    code, out, err = run("health", "--config", str(path), env={"BAO_ROLE": "r"})
    bao.shutdown()
    bao.server_close()
    assert code == 0, err
    assert out["result"] == "healthy"
    assert token not in json.dumps(out) + err


def test_references_resolve_and_never_show_their_value(tmp_path: Path) -> None:
    secret = tmp_path / "t"
    secret.write_text("value-from-file\n")
    assert contract.resolve("env:X", None, {"X": "v"}) == "v"
    assert contract.resolve(f"file:{secret}", None, {}) == "value-from-file"
    with pytest.raises(contract.ContractError) as caught:
        contract.resolve("env:MISSING", None, {})
    assert "MISSING" in str(caught.value)


def test_the_example_follows_the_schema_and_the_rules() -> None:
    import jsonschema

    example = json.loads((ROOT / "examples" / "mood.json").read_text())
    jsonschema.validate(example, json.loads((ROOT / "config" / "schema.json").read_text()))
    settings = contract.load(ROOT / "examples" / "mood.json")
    assert settings.token_ref == "openbao:opstend/apps/mood/clients/contract#token"


def test_service_yaml_names_the_operations_of_bin_service() -> None:
    declared = yaml.safe_load((ROOT / "service.yaml").read_text(encoding="utf-8"))
    assert declared["name"] == "mood"
    assert tuple(declared["capabilities"]["implemented"]) == contract.OPERATIONS
    assert tuple(declared["capabilities"]["not_implemented"]) == contract.NOT_IMPLEMENTED
