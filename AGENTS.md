# Working on this repository

mood keeps the current mood of a home (one of 40 moods, or custom colours) per scope
and lets screens, lights and OpsTend follow it live. Read `README.md`, the design in
`docs/superpowers/specs/2026-12-13-mood-service-design.md` and `docs/api.md` first;
`CONTRIBUTING.md` has the rules and the release steps.

## Before every push

```sh
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
python3 bin/service validate --config examples/mood.json
```

The image test needs Docker or Podman: `docker build -t mood:ci . && scripts/image_smoke.sh mood:ci`
(`CONTAINER_ENGINE=podman` for Podman).

## Things that are easy to get wrong

- **The mood document is version 1 and belongs to its consumers.** The workstation
  validates it with `guest/mood.py`; `tests/workstation_mood.py` is a verbatim copy and
  every document the service makes is checked with it. Do not edit the copy to make a
  test pass. A new required field or a changed meaning needs version 2.
- **Revisions never go down** for a scope, also when a room goes back to following
  `home` (`Store.follow_home` takes a new number). Consumers drop documents whose
  revision is not higher than the last.
- **The palette is the owner's.** `src/mood/data/palette.json` comes unchanged from the
  workstation repository. Ids are stable; never rename or remove one.
- **The photos are not in Git.** `src/mood/data/photos.json` with its SHA-256 values is
  the trust anchor; never commit JPEGs or the archive. `docs/photos.md` has the credits;
  keep them when anything about the photos changes.
- **HTTPS only, certificates always checked.** There is no setting for plain HTTP or
  for switching certificate checks off, and there must not be one.
- **The home network may read, never write.** Forwarded headers are not believed
  (`proxy_headers=False`); keep it so.
- **Tokens and sessions are stored as SHA-256 hashes.** Clear text is printed once by
  `mood token add` and never logged. Secrets in `Config` have `repr=False`.
- **`bin/service` uses the standard library only** and resolves secret references
  (`env:`, `file:`, `openbao:`) only while an operation runs. No output contains a
  resolved value.
- **No `BaseHTTPMiddleware`**: it breaks the event streams. `Guard` in `api.py` is plain
  ASGI.
- **Tests run without network** and with warnings as errors; an unclosed SQLite
  connection fails the run. Close what you open.
- **The adapter's settings are variables the service reads**; `tests/test_adapter.py`
  checks it. OpsTend's check refuses `lan: true` or internet egress in an adapter: wider
  access is for a person to allow.
- **The repository is public.** No real addresses, names of hosts, tokens or personal
  data in code, tests, examples or commits; examples use `example.test`, `192.0.2.0/24`
  and `192.168.1.0/24`.

## Writing

English, short, plain. State what is built and tested. Say what was not tried. No
statements about later versions. `README.de.md` follows `README.md`.

## Layout

```
src/mood/            the service: api, auth, oidc, store, palette, schedule, scheduler,
                     wallpapers, hub, tls, config, cli, contract (bin/service)
src/mood/data/       palette.json, photos.json (the manifest of the photos)
src/mood/web/        the page
tests/               pytest; a stand-in OpenID Connect provider and OpenBao
scripts/             pack_photos.py, image_smoke.sh
docs/                api, operations, contract, photos; superpowers/ has design and plan
integration/opstend/ adapter manifest for OpsTend and a copy of its schema
config/, examples/   schema and example of the bin/service configuration
```
