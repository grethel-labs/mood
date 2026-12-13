# API

HTTPS only, JSON in and out. Every call except `/healthz`, `/v1/me` and the sign-in
pages needs the right to read; changes need the right to write
([who may do what](#who-may-do-what)). The interactive API description of FastAPI is
switched off.

| Call | Purpose | Needs |
| --- | --- | --- |
| `GET /healthz` | `{"status": "ok"}`, no data | nothing |
| `GET /v1/me` | who is asking and what they may do | nothing |
| `GET /v1/palette` | the palette | read |
| `GET /v1/scopes` | the scopes the service knows, `home` first | read |
| `GET /v1/scopes/{scope}/mood` | the effective mood of a scope | read |
| `PUT /v1/scopes/{scope}/mood` | set the mood of a scope | write |
| `DELETE /v1/scopes/{scope}/mood` | a room follows `home` again | write |
| `GET /v1/scopes/{scope}/events` | server-sent events of the scope's mood | read |
| `GET /v1/schedules`, `PUT /v1/schedules` | the time-of-day rules | read, write |
| `GET /v1/wallpapers`, `PUT /v1/wallpapers` | the wallpaper source per mood | read, write |
| `GET /v1/scopes/{scope}/wallpaper` | the wallpaper of the scope's current mood | read |
| `GET /v1/photos/{mood}.jpg` | an installed photo | read |
| `GET /` | a small page with the palette | nothing (the page asks the API) |
| `GET /auth/login`, `GET /auth/callback`, `POST /auth/logout` | sign-in of people | — |

Errors are `{"detail": "…"}` with 400 (invalid), 401 (no or unknown token, no sign-in),
403 (no right to write, or a change with a sign-in from another page), 404, 409 (200
scopes reached), 412 (`If-Match` did not match), 413 (body over 8 KiB), 415 (not JSON)
or 503 (200 event streams open).

## The mood

A scope is `home` or a name of 1 to 40 of `a-z`, `0-9` and `-`. A scope that was never
set, or was set back with `DELETE`, follows `home`.

```http
GET /v1/scopes/living-room/mood
```

```json
{"version": 1, "id": "ocean", "labels": {"en": "Ocean", "de": "Ozean"},
 "colors": {"background": "#0C151B", "primary": "#59B4CB", "accent": "#88D1E0",
            "highlight": "#D6F3F7", "foreground": "#EFFBFC"},
 "motion": {"intensity": 40}, "revision": 17,
 "changed_at": "2026-12-13T10:00:00Z", "scope": "living-room"}
```

The media type is `application/vnd.grethel.mood+json`; the `ETag` is the revision in
quotes; `Cache-Control: no-store`. With `If-None-Match` equal to the `ETag` the answer
is 304.

**Revisions.** There is one counter for the whole service. A change takes the next
number, and every scope whose mood it changes shows that number: a change of `home`
shows up in every room that follows it. A room that goes back to following `home` gets
a new number too, so a consumer never sees the revision of a scope go down. A consumer
applies a document only when its revision is higher than the last it applied.

**Setting it.** `PUT` with a palette id, or `custom` with five colours and an optional
motion intensity (0 to 100):

```json
{"id": "ocean"}
{"id": "custom", "colors": {"background": "#101010", "primary": "#C04040",
 "accent": "#E08040", "highlight": "#F0D0B0", "foreground": "#FFFFFF"},
 "motion": {"intensity": 20}}
```

`If-Match: "17"` makes the change only when the current revision is 17. The answer is
the new document.

**Long poll.** `GET /v1/scopes/{scope}/mood?after=17&wait=30` answers as soon as the
revision is above 17, or with 304 after `wait` seconds (at most 60).

**Events.** `GET /v1/scopes/{scope}/events` is a stream of server-sent events: first the
current document, then one event per change. Each event is `event: mood`, `id:` the
revision, and `data:` the document on one line. A comment line is sent every 15
seconds while nothing changes.

```
event: mood
id: 17
data: {"version": 1, "id": "ocean", …}
```

`GET /v1/scopes` lists `{"scope", "follows_home", "revision"}` for `home` and every
room that was ever set.

## Schedules

```json
{"time_zone": "Europe/Berlin",
 "rules": [{"scope": "home", "at": "05:00", "mood": "dawn"},
           {"scope": "home", "at": "07:00", "mood": "morning"},
           {"scope": "home", "at": "10:00", "mood": "daytime"},
           {"scope": "home", "at": "18:00", "mood": "evening"},
           {"scope": "home", "at": "22:00", "mood": "night"}]}
```

`PUT /v1/schedules` takes `{"rules": [...]}`: at most 100 rules, `at` as `HH:MM`, a
palette id as `mood`, no two rules for the same scope and time. The time zone is a
setting (`MOOD_TIME_ZONE`), not part of the request. At the first start the service has
the five rules above.

Every 20 seconds the service looks, per scope, for the latest time a rule was due. A
time it has not acted on sets the mood as a `PUT` would. A change by hand therefore
stays until the next scheduled time, a restart does not undo it, and after a downtime
only the latest missed time per scope is applied. On a day when the clock is put
forward, a time that does not exist that day (02:30 in Berlin) is applied one hour
later by the clock; on a day when it is put back, a time that happens twice is applied
once, at its first occurrence.

## Wallpapers

Per mood a consumer either draws its wallpaper from the colours (`generated`) or shows
the owner's photo for it (`photo`).

```http
GET /v1/wallpapers
```

```json
{"default": "generated", "overrides": {"dawn": "photo", "night": "photo"},
 "licence": {"name": "Unsplash License", "url": "https://unsplash.com/license"},
 "photos": {"dawn": {"installed": true, "photographer": "…",
                     "source": "https://unsplash.com/photos/…"}, …}}
```

`PUT /v1/wallpapers` takes `{"default": "generated" | "photo", "overrides": {mood:
source}}`. `custom` is always generated.

```http
GET /v1/scopes/living-room/wallpaper
```

```json
{"scope": "living-room", "mood": "night", "revision": 18, "source": "photo",
 "url": "/v1/photos/night.jpg", "sha256": "…",
 "credit": {"photographer": "…", "source": "https://unsplash.com/photos/…",
            "licence": "Unsplash License", "licence_url": "https://unsplash.com/license"}}
```

When a photo is chosen but its file is missing or does not have the hash of the
manifest, the answer is `{"source": "generated", "reason": "the photo is not
installed"}`. `GET /v1/photos/{mood}.jpg` serves a photo only in that checked state.
How to install them: [photos.md](photos.md).

## Who may do what

Checked in this order:

1. **A token**: `Authorization: Bearer mood_…`. Its scope is `read` or `write`; write
   includes read. An unknown or revoked token is refused with 401 even from a home
   network.
2. **A person** signed in on the page (cookie `mood_session`). Only people in the
   group of `MOOD_EDITORS_GROUP` are signed in; they may read and write. A change with
   a sign-in must carry an `Origin` header equal to `MOOD_PUBLIC_URL`.
3. **A home network**: an address in `MOOD_READ_NETWORKS` may read without a token. It
   never writes. The address is the one of the connection; forwarded headers are not
   believed.

`GET /v1/me` answers `{"kind": "token" | "person" | "network" | "none", "name",
"read", "write", "sign_in"}`; `sign_in` says whether people can sign in at all.

### Sign-in of people

`/auth/login` starts an OpenID Connect Authorization Code flow with PKCE at the
configured provider; `/auth/callback` checks the answer (state, nonce, the ID token's
signature, issuer, audience, `azp`, expiry), reads the groups from the ID token or from
the userinfo endpoint and signs the person in only if they are in the group. The
session lasts `MOOD_SESSION_HOURS` (8 by default) and is a cookie that is `HttpOnly`,
`Secure` and `SameSite=Lax`; the service keeps only its hash. `POST /auth/logout` ends
it. Without the `MOOD_OIDC_*` settings these pages answer 404 and only tokens and
networks work.
