"""The service's state in one SQLite file.

* one revision counter for the whole service;
* scopes: ``home`` and every scope that was set, with its own choice (or none: it
  follows ``home`` again) and the revision of its last change;
* client tokens and sessions, as SHA-256 hashes only;
* the schedule and the occurrence each scope last got from it.

The server and the command line may use the same file at once (WAL, busy timeout);
within one process a lock serialises every call.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from mood.palette import HOME, InvalidError, check_scope, document, first_mood, normalise

MAX_SCOPES = 200
TOKEN_SCOPES = ("read", "write")
ISSUED_PREFIX = "mood_"
MIN_SUPPLIED_TOKEN = 24
_TOKEN_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\Z")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS scopes (
    name TEXT PRIMARY KEY,
    choice TEXT,
    revision INTEGER NOT NULL,
    changed_at TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tokens (
    name TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    digest TEXT NOT NULL UNIQUE,
    created TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sessions (
    digest TEXT PRIMARY KEY,
    subject TEXT NOT NULL,
    name TEXT NOT NULL,
    expires TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fired (scope TEXT PRIMARY KEY, at TEXT NOT NULL) WITHOUT ROWID;
"""


class StoreFullError(Exception):
    """No room for another scope."""


class TokenError(ValueError):
    """A token operation was refused; the message says why."""


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def digest_of(clear: str) -> str:
    return hashlib.sha256(clear.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


class Store:
    def __init__(self, path: Path, clock: Callable[[], datetime] = _now) -> None:
        self.path = path
        self.clock = clock
        self._lock = threading.RLock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._db.execute("PRAGMA busy_timeout=10000")
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)
        with self._write() as db:
            db.execute(
                "INSERT OR IGNORE INTO scopes VALUES (?, ?, 0, ?)",
                (HOME, json.dumps({"id": first_mood()}), iso(self.clock())),
            )
        path.chmod(0o600)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def _one(self, sql: str, *args: Any) -> Any:
        with self._lock:
            return self._db.execute(sql, args).fetchone()

    # -- moods ----------------------------------------------------------------------------

    @property
    def revision(self) -> int:
        row = self._one("SELECT value FROM meta WHERE key = 'revision'")
        return int(row[0]) if row else 0

    def _next(self, db: sqlite3.Connection) -> int:
        row = db.execute("SELECT value FROM meta WHERE key = 'revision'").fetchone()
        value = (int(row[0]) if row else 0) + 1
        db.execute("INSERT OR REPLACE INTO meta VALUES ('revision', ?)", (str(value),))
        return value

    def mood(self, scope: str) -> dict[str, Any]:
        """The effective mood of a scope: its own, or that of home."""
        check_scope(scope)
        with self._lock:
            home = self._db.execute(
                "SELECT choice, revision, changed_at FROM scopes WHERE name = ?", (HOME,)
            ).fetchone()
            own = self._db.execute(
                "SELECT choice, revision, changed_at FROM scopes WHERE name = ?", (scope,)
            ).fetchone()
        if own is not None and own[0] is not None:
            choice, revision, changed_at = json.loads(own[0]), own[1], own[2]
        else:
            choice, revision, changed_at = json.loads(home[0]), home[1], home[2]
            if own is not None and own[1] > revision:
                revision, changed_at = own[1], own[2]
        return document(choice, revision=revision, scope=scope, changed_at=changed_at)

    def set(self, scope: str, choice: object) -> dict[str, Any]:
        check_scope(scope)
        checked = normalise(choice)
        with self._write() as db:
            known = db.execute("SELECT 1 FROM scopes WHERE name = ?", (scope,)).fetchone()
            if known is None:
                count = db.execute("SELECT count(*) FROM scopes").fetchone()[0]
                if count >= MAX_SCOPES:
                    raise StoreFullError(f"there are {MAX_SCOPES} scopes already")
            db.execute(
                "INSERT OR REPLACE INTO scopes VALUES (?, ?, ?, ?)",
                (scope, json.dumps(checked), self._next(db), iso(self.clock())),
            )
        return self.mood(scope)

    def follow_home(self, scope: str) -> dict[str, Any]:
        check_scope(scope)
        if scope == HOME:
            raise InvalidError("home follows nothing")
        with self._write() as db:
            row = db.execute("SELECT choice FROM scopes WHERE name = ?", (scope,)).fetchone()
            if row is not None and row[0] is not None:
                db.execute(
                    "UPDATE scopes SET choice = NULL, revision = ?, changed_at = ? WHERE name = ?",
                    (self._next(db), iso(self.clock()), scope),
                )
        return self.mood(scope)

    def scopes(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT name, choice IS NULL, revision FROM scopes ORDER BY name != 'home', name"
            ).fetchall()
        return [{"scope": n, "follows_home": bool(f), "revision": r} for n, f, r in rows]

    # -- tokens ---------------------------------------------------------------------------

    @staticmethod
    def _check_token(name: str, scope: str) -> None:
        if not _TOKEN_NAME.match(name):
            raise TokenError("a token name is 1 to 63 of a-z, 0-9 and -, starting with a-z or 0-9")
        if scope not in TOKEN_SCOPES:
            raise TokenError("a token's scope is read or write")

    def add_token(self, name: str, scope: str) -> str:
        """A new token; its clear text is returned once and never stored."""
        self._check_token(name, scope)
        clear = ISSUED_PREFIX + secrets.token_urlsafe(32)
        with self._write() as db:
            if db.execute("SELECT 1 FROM tokens WHERE name = ?", (name,)).fetchone():
                raise TokenError(f"{name} has a token already; revoke it first")
            db.execute(
                "INSERT INTO tokens VALUES (?, ?, ?, ?)",
                (name, scope, digest_of(clear), iso(self.clock())),
            )
        return clear

    def ensure_token(self, name: str, clear: str, scope: str) -> None:
        """Keep a token given from outside (a secret setting) under ``name``."""
        self._check_token(name, scope)
        if len(clear) < MIN_SUPPLIED_TOKEN:
            raise TokenError(f"a supplied token has at least {MIN_SUPPLIED_TOKEN} characters")
        with self._write() as db:
            db.execute("DELETE FROM tokens WHERE name = ? OR digest = ?", (name, digest_of(clear)))
            db.execute(
                "INSERT INTO tokens VALUES (?, ?, ?, ?)",
                (name, scope, digest_of(clear), iso(self.clock())),
            )

    def revoke_token(self, name: str) -> bool:
        with self._write() as db:
            return db.execute("DELETE FROM tokens WHERE name = ?", (name,)).rowcount > 0

    def tokens(self) -> list[dict[str, str]]:
        with self._lock:
            rows = self._db.execute("SELECT name, scope, created FROM tokens ORDER BY name")
            return [{"name": n, "scope": s, "created": c} for n, s, c in rows.fetchall()]

    def token_scope(self, clear: str) -> tuple[str, str] | None:
        row = self._one("SELECT name, scope FROM tokens WHERE digest = ?", digest_of(clear))
        return (row[0], row[1]) if row else None

    # -- sessions -------------------------------------------------------------------------

    def add_session(self, subject: str, name: str, hours: float) -> str:
        clear = secrets.token_urlsafe(32)
        now = self.clock()
        with self._write() as db:
            db.execute("DELETE FROM sessions WHERE expires <= ?", (iso(now),))
            db.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?)",
                (digest_of(clear), subject, name, iso(now + timedelta(hours=hours))),
            )
        return clear

    def session(self, clear: str) -> dict[str, str] | None:
        row = self._one(
            "SELECT subject, name FROM sessions WHERE digest = ? AND expires > ?",
            digest_of(clear),
            iso(self.clock()),
        )
        return {"subject": row[0], "name": row[1]} if row else None

    def end_session(self, clear: str) -> None:
        with self._write() as db:
            db.execute("DELETE FROM sessions WHERE digest = ?", (digest_of(clear),))

    def end_sessions(self) -> int:
        with self._write() as db:
            return db.execute("DELETE FROM sessions").rowcount

    # -- schedule -------------------------------------------------------------------------

    def schedule(self) -> list[dict[str, str]] | None:
        row = self._one("SELECT value FROM meta WHERE key = 'schedule'")
        return json.loads(row[0]) if row else None

    def set_schedule(self, rules: list[dict[str, str]]) -> None:
        with self._write() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('schedule', ?)", (json.dumps(rules),))

    def wallpapers(self) -> dict[str, Any] | None:
        row = self._one("SELECT value FROM meta WHERE key = 'wallpapers'")
        return json.loads(row[0]) if row else None

    def set_wallpapers(self, selection: dict[str, Any]) -> None:
        with self._write() as db:
            db.execute(
                "INSERT OR REPLACE INTO meta VALUES ('wallpapers', ?)", (json.dumps(selection),)
            )

    def fired(self) -> dict[str, str]:
        with self._lock:
            return dict(self._db.execute("SELECT scope, at FROM fired").fetchall())

    def set_fired(self, scope: str, at: str) -> None:
        with self._write() as db:
            db.execute("INSERT OR REPLACE INTO fired VALUES (?, ?)", (scope, at))
