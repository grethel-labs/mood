"""The command line: the server, tokens, sessions, connection data and photos.

Exit codes: 0 done, 1 refused or failed, 2 invalid settings or arguments. Tokens are
printed once, on the first line of standard output, and nowhere else.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import ssl
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI

from mood import __version__, tls
from mood.api import create_app
from mood.config import Config, ConfigError
from mood.store import TOKEN_SCOPES, Store, TokenError
from mood.wallpapers import Photos

log = logging.getLogger("mood")


def _certificate(config: Config) -> tuple[str, str]:
    if config.tls_cert_file is not None and config.tls_key_file is not None:
        for path in (config.tls_cert_file, config.tls_key_file):
            if not path.is_file():
                raise ConfigError(f"{path} does not exist")
        return str(config.tls_cert_file), str(config.tls_key_file)
    if config.tls_auto:
        files = tls.Files(config.data_dir / "tls")
        try:
            changed = tls.ensure(files, tls.names_for(list(config.tls_names)))
        except tls.TlsError as exc:
            raise ConfigError(f"MOOD_TLS_NAMES: {exc}") from exc
        if "authority" in changed:
            log.warning("made a new authority; clients need it again (mood connection)")
        return str(files.cert), str(files.key)
    raise ConfigError(
        "HTTPS only: set MOOD_TLS_CERT_FILE and MOOD_TLS_KEY_FILE, or MOOD_TLS_AUTO=true"
    )


def prepare(env: Mapping[str, str]) -> tuple[Config, FastAPI, uvicorn.Config]:
    """Everything ``serve`` runs, without running it."""
    config = Config.from_env(env)
    certificate, key = _certificate(config)
    store = Store(config.database)
    app = create_app(config, store)
    server = uvicorn.Config(
        app,
        host=config.host,
        port=config.port,
        ssl_certfile=certificate,
        ssl_keyfile=key,
        proxy_headers=False,  # the client's address decides about reading from the home network
        server_header=False,
        log_level="info",
        timeout_graceful_shutdown=5,
    )
    return config, app, server


def _serve(env: Mapping[str, str]) -> int:
    _, _, settings = prepare(env)
    settings.load()
    if settings.ssl is not None:
        settings.ssl.minimum_version = ssl.TLSVersion.TLSv1_2
    uvicorn.Server(settings).run()
    return 0


def _store(env: Mapping[str, str]) -> Store:
    return Store(Config.from_env(env).database)


def _token(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    store = _store(env)
    try:
        if args.action == "add":
            clear = store.add_token(args.name, args.scope)
            sys.stdout.write(clear + "\n")
            sys.stdout.flush()
            print(
                f"made the {args.scope} token of {args.name}; it is shown only now", file=sys.stderr
            )
        elif args.action == "revoke":
            if not store.revoke_token(args.name) and not args.if_exists:
                print(f"{args.name} has no token", file=sys.stderr)
                return 1
        else:
            print(json.dumps(store.tokens(), indent=1))
    except TokenError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        store.close()
    return 0


def _connection(env: Mapping[str, str]) -> int:
    config = Config.from_env(env)
    found: dict[str, Any] = {"url": config.public_url}
    if config.tls_auto:
        files = tls.Files(config.data_dir / "tls")
        tls.ensure(files, tls.names_for(list(config.tls_names)))
        if not found["url"]:
            found["url"] = tls.url(tls.names_for(list(config.tls_names))[0], config.port)
        found["ca"] = files.ca.read_text("ascii")
    print(json.dumps(found, indent=1))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mood", description=__doc__)
    parser.add_argument("--version", action="store_true", help="print the version")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the HTTPS server")
    commands.add_parser("connection", help="address and authority for clients, as JSON")
    token = commands.add_parser("token", help="client tokens").add_subparsers(
        dest="action", required=True
    )
    add = token.add_parser("add", help="make a token and print it once")
    add.add_argument("--scope", choices=TOKEN_SCOPES, default="read")
    add.add_argument("name")
    revoke = token.add_parser("revoke", help="switch a token off at once")
    revoke.add_argument("--if-exists", action="store_true", help="no token is not an error")
    revoke.add_argument("name")
    token.add_parser("list", help="names, scopes and dates; never the tokens")
    sessions = commands.add_parser("sessions", help="sessions of people").add_subparsers(
        dest="action", required=True
    )
    sessions.add_parser("revoke", help="end every session now")
    photos = commands.add_parser("photos", help="the mood photos").add_subparsers(
        dest="action", required=True
    )
    install = photos.add_parser("install", help="from a folder or a tar archive, checked")
    install.add_argument("path", type=Path)
    photos.add_parser("status", help="how many photos are installed")
    return parser


def _photos(args: argparse.Namespace, env: Mapping[str, str]) -> int:
    photos = Photos(Config.from_env(env).data_dir / "photos")
    if args.action == "status":
        print(json.dumps(photos.status()))
        return 0
    if not args.path.exists():
        raise ConfigError(f"{args.path} does not exist")
    print(json.dumps(photos.install(args.path), indent=1))
    return 0


def _sessions(env: Mapping[str, str]) -> int:
    store = _store(env)
    print(f"ended {store.end_sessions()} sessions")
    store.close()
    return 0


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    parser = _parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.version:
        print(f"mood {__version__}")
        return 0
    commands = {
        "serve": lambda: _serve(env),
        "connection": lambda: _connection(env),
        "token": lambda: _token(args, env),
        "sessions": lambda: _sessions(env),
        "photos": lambda: _photos(args, env),
    }
    if args.command not in commands:
        parser.print_help()
        return 2
    try:
        return commands[args.command]()
    except ConfigError as exc:
        print(f"invalid settings: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
