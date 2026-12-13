# Mood service 0.1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The first release of `grethel-labs/mood`: palette, mood per scope with
inheritance, live updates (SSE, long poll), schedules, tokens and sign-in of
`mood-editors`, a small page, the `bin/service` contract, an image built in CI and the
OpsTend adapter.

**Architecture:** One Python package `mood` (src layout, uv). FastAPI on uvicorn with TLS,
a SQLite store behind one lock, an in-process hub that wakes event streams and long
polls, an asyncio scheduler task. People sign in with OpenID Connect (httpx + PyJWT);
devices use bearer tokens whose hashes are in the store. `bin/service` is a separate,
standard-library client of the API.

**Tech Stack:** Python 3.13, FastAPI, uvicorn, httpx, PyJWT[crypto], cryptography,
tzdata; ruff, mypy strict, pytest; Docker image on `python:3.13-alpine` by digest.

**Spec:** `docs/superpowers/specs/2026-12-13-mood-service-design.md`

## Global Constraints

- Mood document version 1, exactly the workstation's rules (`guest/mood.py`): id
  `^[a-z][a-z0-9_]{0,40}$`, colours `#RRGGBB` upper-cased, five roles
  `background, primary, accent, highlight, foreground`, `motion.intensity` 0..100, labels
  `en`/`de` ≤ 60 characters without `<`.
- Scope names `^[a-z0-9-]{1,40}$`; `home` always exists.
- Default schedule for `home`: dawn 05:00, morning 07:00, daytime 10:00, evening 18:00,
  night 22:00.
- Editors group setting `MOOD_EDITORS_GROUP`, default `mood-editors`.
- Client tokens in OpenBao at `opstend/apps/mood/clients/<name>`; only SHA-256 hashes in
  the service.
- HTTPS only; certificate verification can never be switched off.
- Shared actions pinned at `83101af701bfceec136f5d0283677486af32466d # v1`; first
  version 0.1.0; `exclude-newer` two weeks back.
- No secret, real address or personal data in the repository.

## Review Focus

- A room set while `home` has a higher revision, then reset: its consumer must still see
  a higher revision → `test_store.py::test_revisions_never_go_down_for_a_scope`.
- A restart right after a manual change must not undo it, and DST days must not fire a
  rule twice → `test_schedule.py::test_restart_keeps_manual_change`,
  `test_schedule.py::test_dst_day_fires_once`.
- A cookie-authenticated PUT from another site → refused by the Origin check,
  `test_api_auth.py::test_session_write_needs_same_origin`.
- A person signed in but not in the group → no session at all,
  `test_oidc.py::test_not_in_group_gets_no_session`.
- A revoked token in a running server → refused on the next request,
  `test_api_auth.py::test_revoked_token_stops_at_once`.

---

### Task 1: Repository scaffold

**Files:** `pyproject.toml`, `uv.lock`, `.gitignore`, `src/mood/__init__.py`,
`src/mood/py.typed`, `tests/conftest.py`.

- [ ] `pyproject.toml` like advisories (ruff rule set, mypy strict, pytest
  `filterwarnings = error`), dependencies fastapi, uvicorn, httpx, pyjwt[crypto],
  cryptography, tzdata; script `mood = "mood.cli:main"`; `__version__ = "0.1.0.dev0"`.
- [ ] `uv lock`, `uv sync`; `uv run pytest` runs (no tests yet).
- [ ] Commit.

### Task 2: Palette and documents

**Files:** `src/mood/data/palette.json` (copy of workstation `guest/moods.json`),
`src/mood/palette.py`, `tests/test_palette.py`, `tests/workstation_mood.py` (the
workstation validator, copied verbatim, for the compatibility test).

**Interfaces:**
- Produces: `Invalid(ValueError)`; `load_palette() -> dict`;
  `document(choice: dict, *, revision: int, scope: str, changed_at: str) -> dict`
  (choice is `{"id": …}` or the custom form; raises `Invalid`);
  `choice_of(doc: dict) -> dict`; `check_scope(name: str) -> str`.

- [ ] Tests: 40 moods, `cyber.primary == "#32DBE8"`; `document({"id": "ocean"}, …)`
  equals the design example; custom with lower-case colours is upper-cased and motion
  defaults to 35; bad id, missing role, `#12345`, intensity 101, `True` as intensity,
  unknown key → `Invalid`; every document passes the workstation `validate`; scopes
  `home`, `living-room` ok, `Living`, `a_b`, 41 characters → `Invalid`.
- [ ] Implement; tests pass; commit.

### Task 3: Store

**Files:** `src/mood/store.py`, `tests/test_store.py`.

**Interfaces:**
- Produces: `Store(path: Path)`; `.mood(scope) -> dict` (effective document);
  `.set(scope, choice, *, by: str) -> list[dict]` (changed effective documents, the set
  scope first); `.follow_home(scope) -> dict`; `.scopes() -> list[dict]`;
  `.revision -> int`; tokens `.add_token(name, scope) -> str`,
  `.revoke_token(name) -> bool`, `.tokens() -> list[dict]`,
  `.token_scope(clear: str) -> tuple[str, str] | None`,
  `.ensure_token(name, clear, scope)`; sessions `.add_session(subject, name, hours) -> str`,
  `.session(clear) -> dict | None`, `.end_session(clear)`, `.end_sessions() -> int`;
  schedule `.schedule() -> list[dict]`, `.set_schedule(rules)`, `.fired(scope) -> str | None`,
  `.set_fired(scope, at_iso)`. `StoreFull(Exception)` past 200 scopes.

- [ ] Tests: a fresh store has no mood until the scheduler or a caller sets one; `home`
  then answers the palette's first mood (`calm`) at revision 0. `set("home")` raises revision for `home`
  and every following scope; `set("kitchen")` changes only `kitchen`;
  `test_revisions_never_go_down_for_a_scope`; follow_home of `home` → `Invalid`; tokens
  stored as hashes (no clear text in the file), revoked → `None`; `test_revoked_token_…`
  at store level; sessions expire; 201st scope → `StoreFull`.
- [ ] Implement with `sqlite3` (WAL, one `threading.Lock`); commit.

### Task 4: Schedule

**Files:** `src/mood/schedule.py`, `tests/test_schedule.py`.

**Interfaces:**
- Produces: `DEFAULT_RULES: list[dict]`; `check_rules(rules, palette) -> list[dict]`
  (raises `Invalid`); `due(rules, zone: ZoneInfo, now: datetime, fired: dict[str, str|None])
  -> list[tuple[str, str, str]]` (scope, mood, occurrence ISO) — the latest occurrence per
  scope that is after its `fired`.

- [ ] Tests: at 08:00 Berlin with nothing fired → home/morning; fired at today 07:00 → [];
  at 04:00 → yesterday's night; `test_restart_keeps_manual_change`;
  `test_dst_day_fires_once` (2026-03-29 and 2026-10-25 in Europe/Berlin); bad `at`,
  unknown mood, bad scope, 101 rules → `Invalid`.
- [ ] Implement; commit.

### Task 5: API, hub and authorisation

**Files:** `src/mood/config.py`, `src/mood/hub.py`, `src/mood/auth.py`, `src/mood/api.py`,
`tests/test_api.py`, `tests/test_api_auth.py`, `tests/test_events.py`.

**Interfaces:**
- Produces: `Config.from_env(env) -> Config`; `create_app(config, store, *, oidc=None,
  clock=…) -> FastAPI`; `Hub.publish(docs)`, `Hub.wait(scope, after, timeout)`,
  `Hub.stream(scope)`.

- [ ] Tests: palette/mood/scopes need read; ETag and 304; PUT returns document and
  bumps revision; `If-Match` mismatch → 412; DELETE home → 400; long poll returns on a
  change from another task and 304 on timeout; SSE yields the current document then the
  next change; network read without token, never write; write with a read token → 403;
  `test_session_write_needs_same_origin`; `test_revoked_token_stops_at_once`; body over
  8 KiB → 413; schedules GET/PUT validated.
- [ ] Implement; commit.

### Task 6: OpenID Connect sign-in

**Files:** `src/mood/oidc.py`, `tests/fake_provider.py`, `tests/test_oidc.py`.

- [ ] Tests with an httpx `MockTransport` provider (RSA key, JWKS): the full flow gives a
  session cookie and `/v1/me` says `can_edit`; wrong nonce, wrong audience, expired,
  `alg: none`/HS256, token endpoint on another host, state from another browser → no
  session; `test_not_in_group_gets_no_session`; logout ends the session.
- [ ] Implement; commit.

### Task 7: Scheduler task, TLS, CLI and page

**Files:** `src/mood/scheduler.py`, `src/mood/tls.py` (from advisories), `src/mood/cli.py`,
`src/mood/web/{index.html,app.js,app.css}`, tests `test_cli.py`, `test_tls.py`,
`test_scheduler.py`.

- [ ] `mood serve`, `mood token add|list|revoke`, `mood sessions revoke`, `mood connection`,
  `mood --version`; serve refuses to start without TLS; a real HTTPS server on a free
  port answers `/healthz` with the made authority (test).
- [ ] Commit.

### Task 8: `bin/service` contract

**Files:** `bin/service`, `src/mood/contract.py`, `src/mood/secretref.py`,
`config/schema.json`, `examples/mood.json`, `tests/test_contract.py`.

- [ ] validate (exit 0/2), plan/apply against a running test server over TLS, status,
  health (0/1); token references env/file/openbao (fake OpenBao over TLS); no token in
  any output.
- [ ] Commit.

### Task 8b: Wallpaper sources (owner decision "Beides behalten")

**Files:** `src/mood/data/photos.json`, `src/mood/wallpapers.py`, `scripts/pack_photos.py`,
`docs/photos.md`, tests `test_wallpapers.py`; store, API and CLI additions.

**Interfaces:**
- Produces: `Photos(folder: Path)`; `.manifest() -> dict`; `.available(mood) -> bool`
  (hash checked once per file change); `.install(source: Path) -> dict` (dir or tar;
  only manifest files with the right hash); `choose(selection, mood_id, photos) -> dict`.
  Store: `.wallpapers() -> dict`, `.set_wallpapers(selection)`.

- [ ] Tests: 40 manifest entries, one per palette mood; default is generated; an override
  to photo without the file → generated with `reason`; with the file → photo with URL
  and credit; a file with the wrong hash is not installed and not served; a tar with
  other members (`../x`, links, unknown names) installs only the known photos;
  `custom` is always generated; PUT with a bad source → 400.
- [ ] Commit.

### Task 9: Image, adapter, CI, release, docs

**Files:** `Dockerfile`, `scripts/image_smoke.sh`, `integration/opstend/{adapter.yaml,README.md}`,
`.github/workflows/{ci,codeql,pr,release}.yml`, `README.md`, `README.de.md`, `AGENTS.md`,
`CHANGELOG.md`, `SECURITY.md`, `CONTRIBUTING.md`, `NOTICE`, `docs/api.md`,
`docs/operations.md`, `service.yaml`, `tests/test_adapter.py`.

- [ ] Adapter test: image tag equals the version, settings' env names exist in
  `Config`, actions run commands the CLI has.
- [ ] Image smoke test in CI: starts with auto TLS, `/healthz` over the made authority,
  token add, PUT, GET.
- [ ] Push, open the pull request, make CI green.
