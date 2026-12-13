# Changelog

Releases are published by `.github/workflows/release.yml` on every merge to `main` that
calls for one; the notes of each [GitHub release](https://github.com/grethel-labs/mood/releases)
are the changelog, written from the Conventional Commit titles of the merged pull
requests ([rules](https://github.com/grethel-labs/.github/blob/main/actions/README.md)).
This file keeps what came before the first release.

Versions follow [Semantic Versioning](https://semver.org/).

## 0.1.0 - not released

The first version.

- The owner's palette of 40 moods and the mood document version 1, as the workstation
  reads it.
- Moods per scope (`home` and rooms that follow it until set), one revision counter,
  long poll and server-sent events.
- Time-of-day schedules in one time zone, with the owner's five moods as the default.
- Wallpaper source per mood: generated from the colours, or the owner's photo, with
  credits; photos installed from a checked archive.
- Client tokens (read or write), the sign-in of people with OpenID Connect and a group,
  reading from home networks.
- HTTPS with a given certificate or an own authority.
- `bin/service` (validate, plan, apply, status, health) with secret references
  resolved at run time, the container image, the OpsTend adapter, CI and the release
  workflow.
