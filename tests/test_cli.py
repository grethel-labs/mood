import json
from pathlib import Path

import pytest

from mood import __version__, cli
from mood.store import Store


def env(tmp_path: Path, **extra: str) -> dict[str, str]:
    return {"MOOD_DATA_DIR": str(tmp_path), **extra}


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--version"], {}) == 0
    assert capsys.readouterr().out.strip() == f"mood {__version__}"


def test_tokens(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["token", "add", "--scope", "write", "--", "wled-kitchen"], env(tmp_path)) == 0
    out, err = capsys.readouterr()
    token = out.splitlines()[0]
    assert token.startswith("mood_")
    assert token not in err
    store = Store(tmp_path / "mood.db")
    assert store.token_scope(token) == ("wled-kitchen", "write")
    assert cli.main(["token", "add", "wled-kitchen"], env(tmp_path)) == 1
    capsys.readouterr()
    assert cli.main(["token", "list"], env(tmp_path)) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed == [{"name": "wled-kitchen", "scope": "write", "created": listed[0]["created"]}]
    assert cli.main(["token", "revoke", "--", "wled-kitchen"], env(tmp_path)) == 0
    assert store.token_scope(token) is None
    assert cli.main(["token", "revoke", "wled-kitchen"], env(tmp_path)) == 1
    assert cli.main(["token", "revoke", "--if-exists", "--", "wled-kitchen"], env(tmp_path)) == 0
    assert cli.main(["token", "add", "--scope", "admin", "x"], env(tmp_path)) == 2
    store.close()


def test_sessions_revoke(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    store = Store(tmp_path / "mood.db")
    store.add_session("s", "anna", 8)
    assert cli.main(["sessions", "revoke"], env(tmp_path)) == 0
    assert "1" in capsys.readouterr().out
    store.close()


def test_serve_refuses_plain_http(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["serve"], env(tmp_path)) == 2
    assert "HTTPS" in capsys.readouterr().err


def test_bad_settings_are_named(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["serve"], env(tmp_path, MOOD_TIME_ZONE="Mars/Base")) == 2
    assert "MOOD_TIME_ZONE" in capsys.readouterr().err


def test_serve_is_prepared_with_its_own_authority(tmp_path: Path) -> None:
    config, app, server = cli.prepare(
        env(tmp_path, MOOD_TLS_AUTO="true", MOOD_TLS_NAMES="mood.example.test")
    )
    assert server.ssl_certfile == str(tmp_path / "tls" / "tls.crt")
    assert server.proxy_headers is False
    assert server.server_header is False
    assert config.port == 8446
    app.state.service.store.close()


def test_connection(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings = env(tmp_path, MOOD_TLS_AUTO="true", MOOD_TLS_NAMES="192.0.2.10")
    assert cli.main(["connection"], settings) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["url"] == "https://192.0.2.10:8446"
    assert found["ca"].startswith("-----BEGIN CERTIFICATE-----")
    assert "PRIVATE" not in found["ca"]
