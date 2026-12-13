# mood

<p align="center"><b>English</b> · <a href="README.de.md">Deutsch</a></p>

<p align="center"><b>One mood for the whole home.</b></p>

mood keeps the current mood of a home: one of the owner's 40 moods (or custom colours)
for the whole home and, if wanted, for single rooms. Screens, lights, the workstation
and OpsTend read it and follow every change live. Time-of-day schedules move the home
from dawn to night; a person in the right group, or a device with a token, changes it
by hand.

**Status: 0.1.0, not released yet.** What was tried:

- **Unit and API tests** (pytest, no network): the mood document, revisions across
  rooms, schedules over daylight-saving changes, long poll and server-sent events,
  tokens, the sign-in of people against a stand-in OpenID Connect provider, TLS, the
  photo install, and `bin/service` against a running server and a stand-in OpenBao.
  Every document the service makes is checked with a copy of the workstation's own
  validator.
- **The image**, built with Podman and started read-only by `scripts/image_smoke.sh`:
  HTTPS with its own authority, a token made inside the container, a mood set and read.
- **The owner's 40 photos**, packed with `scripts/pack_photos.py` and installed with
  `mood photos install`: all 40 hashes matched.
- **Not tried:** a real FreeIPA and authentik, an installation by OpsTend, the page in
  a real browser, the release workflow, arm64, and a consumer that follows the service
  (the workstation does not yet).

[API](docs/api.md) · [Operations](docs/operations.md) · [bin/service](docs/contract.md) · [Photos](docs/photos.md) · [OpsTend adapter](integration/opstend/README.md) · [Design](docs/superpowers/specs/2026-12-13-mood-service-design.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

## What it is

- **The palette.** 40 moods with stable ids, English and German labels, five colours
  and a motion intensity (`GET /v1/palette`), or `custom` with five colours of your own.
- **The mood document** (`application/vnd.grethel.mood+json`, version 1), the format the
  workstation already reads: `id`, `colors`, `motion`, `revision`, `changed_at`, `scope`.
- **Rooms.** `home` always exists. Any other name (`living-room`, `office`, …) follows
  `home` until someone sets it, and can go back to following it.
- **Live.** `GET /v1/scopes/{scope}/events` (server-sent events) or a long poll with
  `?wait=30&after=REV`; the `ETag` is the revision.
- **Schedules.** Rules like `{"scope": "home", "at": "07:00", "mood": "morning"}` in one
  time zone. A manual change stays until the next scheduled time.
- **Wallpapers.** Per mood the consumer draws its wallpaper from the colours
  (`generated`) or shows the owner's photo for it (`photo`, from Unsplash, with
  credits). The photos are not in the repository or the image
  ([why](docs/photos.md)).
- **Who may change it.** People sign in with OpenID Connect (the identity service of
  grethel-labs, whose groups come from the Directory) and must be in the group
  `mood-editors`. Devices and automations use tokens; the service keeps only their
  hashes. Home networks can be allowed to read without a token. HTTPS only.

## Run it

From a checkout, with Python 3.13 and [uv](https://docs.astral.sh/uv/):

```sh
uv sync
export MOOD_DATA_DIR=./data MOOD_TLS_AUTO=true MOOD_TLS_NAMES=localhost MOOD_TIME_ZONE=Europe/Berlin
TOKEN=$(uv run mood token add --scope write me | head -1)   # printed once
uv run mood connection | python3 -c 'import json,sys; print(json.load(sys.stdin)["ca"])' > ca.pem
uv run mood serve &                                         # https://localhost:8446
curl --cacert ca.pem -H "Authorization: Bearer $TOKEN" https://localhost:8446/v1/scopes/home/mood
curl --cacert ca.pem -H "Authorization: Bearer $TOKEN" -X PUT \
     -H 'Content-Type: application/json' -d '{"id": "ocean"}' \
     https://localhost:8446/v1/scopes/living-room/mood
```

The settings are in [docs/operations.md](docs/operations.md). In OpsTend the service is
an application: [integration/opstend](integration/opstend/README.md).

## Licence

Apache-2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)). The mood photos are not part of this
repository; they are under the [Unsplash License](https://unsplash.com/license) and
credited in [docs/photos.md](docs/photos.md).
