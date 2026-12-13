# Mood service: design

Date: 2026-12-13. Status: approved by the owner, with the decisions of 2026-12-13 below.
It replaces the proposal in the workstation repository
(`docs/superpowers/specs/2026-12-13-mood-service-design.md` there); the document format
is unchanged.

## Intent

"A mood service of its own, with an interface in the grethel-labs repositories, to
customise everything in the smart home live and visually." One place says what the
current mood is; every consumer (workstation rice, TV interface, WLED/ambilight, later
picture frames, Home Assistant scenes, OpsTend's web app) follows it, live.

## Decisions of the owner (2026-12-13)

1. The repository is `grethel-labs/mood` (public, Apache-2.0).
2. Changing the mood needs membership in the Directory (FreeIPA, `grethel-labs/directory`):
   a FreeIPA **user group**, by default `mood-editors`, named in one setting. A FreeIPA
   *role* grants rights inside IPA only; an application's right is a group. Devices and
   automations change the mood with **client tokens**, whose clear text is held in
   OpenBao at `opstend/apps/mood/clients/<name>` and resolved only at run time.
3. Scopes (rooms): `home` always exists. Any other scope is a free name
   (`[a-z0-9-]{1,40}`) that appears when a mood editor or a token first sets it, and
   follows `home` until then. There is no fixed list of rooms.
4. Wallpapers: **both** (changed later on 2026-12-13, "Beides behalten"). Consumers keep
   generating wallpapers from the colours, and the owner's 40 mood photos (Unsplash
   licence, 51 MB) become a second source. Which one a mood uses is selectable per mood.

## The mood document (`application/vnd.grethel.mood+json`, version 1)

```json
{
  "version": 1,
  "id": "ocean",
  "labels": {"en": "Ocean", "de": "Ozean"},
  "colors": {"background": "#0C151B", "primary": "#59B4CB", "accent": "#88D1E0",
             "highlight": "#D6F3F7", "foreground": "#EFFBFC"},
  "motion": {"intensity": 40},
  "revision": 17,
  "changed_at": "2026-12-13T10:00:00Z",
  "scope": "home"
}
```

- `id` is a palette id or `custom`; for `custom` the five `colors` are the caller's,
  each `#RRGGBB`, and `motion.intensity` (0..100) is optional (default from the palette).
- `revision` grows with every change that touches the scope; consumers ignore a
  document whose revision is not higher than the last they applied.
- Consumers need only `id`, `colors` and `motion`; the other fields are optional.
- The format is exactly the one the workstation guest validates (`guest/mood.py`); a
  test here checks every document the service makes against the same rules.

### Revisions across scopes

One counter for the whole service. A change takes the next number; every scope whose
effective mood it changes gets that number: `home` and every scope that follows it, or
one room alone. A room that goes back to following `home` gets a new number too, so its
consumers never see a revision go down.

## The palette

`src/mood/data/palette.json` is the owner's palette (40 moods, from
`system_mood_palette`, schema 1), taken over unchanged from the workstation repository:
stable ids, English and German labels, five colours, a motion intensity, and the bounds
of `custom`. Its rule stays: the palette says what a mood *means*; consumers map it
themselves; there are no consumer flags in it.

## Wallpapers

Two sources per mood: `generated` (the consumer draws it from the colours, as the
workstation does today) or `photo` (one of the owner's 40 photos, 3840 × 2160 JPEG,
derived from free Unsplash photos). The service keeps the choice, not the drawing:

- a default source and overrides per mood id (`{"default": "generated", "overrides":
  {"night": "photo"}}`), changed with the write right; `custom` is always generated;
- `GET /v1/scopes/{scope}/wallpaper` says what the scope's current mood uses: the
  source, and for a photo its address and its credit;
- a photo is served only when its file in the data volume has the SHA-256 that the
  manifest in the code names; otherwise the answer is `generated` with the reason.

### Ruling: the photos are not in Git

`src/mood/data/photos.json` holds, per mood, the Unsplash photo id and address, the
photographer and the SHA-256 of the derivative. The 51 MB of JPEGs stay out of the
repository's history and out of the image: they are data with their own life, a
history rewrite to remove them would be needed if a photo ever has to go, and Git LFS
on a public repository spends a small bandwidth quota on every clone that fetches them.
They travel as one archive (`mood-photos-1.tar`, made by `scripts/pack_photos.py`, which
checks every file against the manifest) and are installed into the data volume with
`mood photos install PATH`, which copies only files whose hash is in the manifest. The
manifest in signed code is the trust anchor, so the archive may come from any place: a
release asset of its own (`photos-1`, to be published with the owner's OK), or a copy.

Cost if wrong: until the archive is published, installing the photos is a manual step
per installation; if LFS were preferred later, the manifest and the install command
stay as they are.

Licence: the [Unsplash License](https://unsplash.com/license) allows copying,
modifying and distributing the photos without permission or attribution; it does not
allow compiling them into a service that replicates Unsplash, which forty wallpapers of
a mood service do not. Credits are kept anyway, in the manifest, in `docs/photos.md`
and in every wallpaper answer.

## API

All under HTTPS. JSON in and out; the mood document has the media type above.

| Call | Purpose | Needs |
| --- | --- | --- |
| `GET /healthz` | liveness (`{"status": "ok"}`), no data | nothing |
| `GET /v1/palette` | the catalogue | read |
| `GET /v1/scopes` | every scope that has a mood of its own, and `home` | read |
| `GET /v1/scopes/{scope}/mood` | the effective mood; `ETag` = revision; `If-None-Match` gives 304 | read |
| `GET /v1/scopes/{scope}/mood?wait=30&after=REV` | long poll: answers when the revision is above `REV`, else 304 after at most `wait` (≤ 60) seconds | read |
| `PUT /v1/scopes/{scope}/mood` | `{"id": "…"}` or `{"id": "custom", "colors": {…}, "motion": {…}}`; optional `If-Match`; returns the new document | write |
| `DELETE /v1/scopes/{scope}/mood` | a room follows `home` again (refused for `home`) | write |
| `GET /v1/scopes/{scope}/events` | Server-Sent Events: the current document first, then one `mood` event per change; `id:` is the revision | read |
| `GET /v1/schedules`, `PUT /v1/schedules` | the time-of-day rules and the time zone | read, write |
| `GET /v1/wallpapers`, `PUT /v1/wallpapers` | the source per mood, and which photos are installed, with credits | read, write |
| `GET /v1/scopes/{scope}/wallpaper` | the wallpaper of the scope's current mood | read |
| `GET /v1/photos/{mood}.jpg` | an installed photo | read |
| `GET /v1/me` | who is asking and what they may do | anyone |
| `GET /`, `/auth/*` | the small web page and the sign-in of people | — |

Limits: 200 scopes, 100 schedule rules, 8 KiB request bodies, 200 open event streams.

### Schedules

Rules `{"scope": "home", "at": "07:00", "mood": "morning"}` in the configured time zone
(IANA name, `MOOD_TIME_ZONE`). At the first start the service has the owner's
time-of-day moods for `home`: dawn 05:00, morning 07:00, daytime 10:00, evening 18:00,
night 22:00. Every 20 seconds the scheduler looks for the latest time each rule was due;
a time it has not acted on yet sets the mood (as a `PUT` would). So a manual change
stays until the next scheduled time, a restart does not undo it, and after a
downtime only the latest missed time per scope is applied. Consumers never schedule.

## Who may do what

Three kinds of callers, checked in this order:

1. **Client token** (`Authorization: Bearer mood_…`): devices, automations, OpsTend.
   Scope `read` or `write` (write includes read). The service keeps only a SHA-256 hash
   of each token in its database. `mood token add NAME --scope write` (also the adapter
   actions `client-key-add` and `writer-key-add`) prints the clear text once; OpsTend keeps it in OpenBao at
   `opstend/apps/mood/clients/<name>` (field `token`), and a consumer resolves that
   reference when it starts (the workstation's `openbao:` references, `bin/service`'s
   `token.ref` here). Revoked tokens stop at once; the server reads the hashes from the
   database on every request.
2. **Person** (session cookie after sign-in): may change the mood only when the
   identity provider says the person is in the group named by `MOOD_EDITORS_GROUP`
   (default `mood-editors`). People who are not in it are not signed in at all.
3. **Home network** (`MOOD_READ_NETWORKS`, a list of CIDR ranges; empty by default):
   a request from such an address may read without a token. It never writes.

The service is not exposed to the Internet: the OpsTend adapter publishes its port to
the local network only (`exposure: lan`).

### Ruling: people sign in with OpenID Connect through the identity service

How the service learns that a person is in `mood-editors`, considered:

| Way | For | Against |
| --- | --- | --- |
| **A. OpenID Connect** against `grethel-labs/identity` (authentik), whose people and groups come from the Directory over LDAPS | no password ever reaches the mood service; second factors and single sign-on of authentik; the same way OpsTend signs people in; the identity service already makes confidential clients (`client-key-add mood <redirect URI>`) and its `profile` scope carries `groups` | needs the identity service; a removal from the group takes effect after authentik's next sync from the Directory, and for a signed-in person when the session ends |
| B. LDAP bind and search over LDAPS to FreeIPA with a service account | asks the Directory itself, live | the mood service would take people's passwords in its own form; no second factor; one more bind account with read rights in FreeIPA; an LDAP client library |
| C. Trust a header from a forward-auth proxy | small | the service would have to trust its network path; anyone who reaches the port directly could send the header |

**Chosen: A.** The Directory stays the only place where membership is decided (the
group is a FreeIPA group, declared in the Directory's
`policy.web_application_groups` so the identity service's sync bind sees it, and named
in the identity service's group filter). The mood service is a confidential OpenID
Connect client: Authorization Code flow with PKCE (S256), `state` bound to the browser
by a cookie, `nonce`, the ID token's signature checked against the provider's published
keys (asymmetric algorithms only), and issuer, audience, `azp`, expiry and nonce
checked. Every connection to the provider verifies its certificate, with a given
authority (`MOOD_OIDC_CA_FILE`) or the system's; there is no setting that switches the
check off. The token and userinfo endpoints must be on the issuer's host.

Sessions: a random 256-bit id in a cookie (`HttpOnly`, `Secure`, `SameSite=Lax`), only
its hash in the database, 8 hours by default (`MOOD_SESSION_HOURS`), the group checked
at sign-in. A change made with a session cookie must carry an `Origin` header equal to
the service's public address (`MOOD_PUBLIC_URL`). `mood sessions revoke` ends all
sessions at once.

**Cost if wrong.** Until the identity service runs in the fleet, people cannot change
the mood through the page; tokens still can. If the delay of a removal matters
(authentik's sync interval plus at most one session), way B can be added later as a
second, selectable check at sign-in, without changing the API.

### TLS

The server speaks HTTPS only. Either a certificate and key are given
(`MOOD_TLS_CERT_FILE`, `MOOD_TLS_KEY_FILE`; for example issued by the Directory's
authority), or the service makes an authority of its own and a server certificate for
`MOOD_TLS_NAMES` at the first start (`MOOD_TLS_AUTO=true`, as advisories does);
`mood connection` prints that authority for clients.

## State

One SQLite file in the data directory (`/data/mood.db`): the revision counter, each
scope's own mood and effective revision, the schedule and what it last applied, token
hashes, session hashes, the wallpaper choice. Installed photos are files in
`/data/photos`. OpsTend backs up the volume. Nothing in it is a clear-text
secret.

## The service contract (`bin/service`)

`bin/service OPERATION --config PATH [--format human|json]`, operating a running
service from a configuration file (JSON, `config/schema.json`):

| Operation | What it does |
| --- | --- |
| `validate` | checks the file: address, authority, token reference, schedule rules against the palette; connects nowhere |
| `plan` | reads the service and says whether `apply` would change its schedule or wallpaper sources |
| `apply` | puts the configured schedule and wallpaper sources where they differ |
| `status` | the service's version, time zone, scopes and their moods |
| `health` | `/healthz` over verified TLS, the palette and the mood of `home` answer with the token |

The token is a reference, resolved when the operation runs: `env:NAME`,
`file:/absolute/path` or `openbao:MOUNT/PATH#FIELD` (KV version 2, with the
`openbao` section: address, authority, token or AppRole), so a
client token at `opstend/apps/mood/clients/<name>` is read from OpenBao only then.

## In OpsTend

An application (own container, as the owner decided for services on 2026-12-06):
`integration/opstend/adapter.yaml` with the image by digest per release, port 8446 on
the local network, no way out of its network (`egress: none`, `lan: false`: OpsTend
leaves wider access to the person who installs it, and only the sign-in of people
needs the identity provider), a data volume that is backed up, the secrets `opstend_token` (a
write token for OpsTend itself, made by OpsTend) and `oidc_client_secret`, and the
actions `connection`, `token-list`, `client-key-add` (read), `writer-key-add` (write),
`client-key-revoke`, `sessions-revoke`, `photos-status` and `version`. The key actions
use the names of OpsTend's convention for applications it wires to a service.

## Not in this version

- The workstation guest following the service (`mood.source`).
- OpsTend's "Mood" tile and the MCP tool `set_mood`.
- The WLED adapter for strips without a TV.
- A live check against a real FreeIPA and authentik (the tests use a stand-in provider).
