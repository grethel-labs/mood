# Contributing

## Set-up

Python 3.13 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

CI runs exactly these, checks `examples/mood.json` with `bin/service validate`, builds
the image on amd64 and starts it read-only (`scripts/image_smoke.sh`). CodeQL
(`security-extended`) looks at the Python code, the page's JavaScript and the
workflows. All of it has to pass, and code scanning has to show no open alert; an
alert is fixed in the code, not dismissed.

`tests/test_tls.py` and the image test make certificates with the `openssl` command,
which has to be installed.

## Rules

- **Tests need no network.** The OpenID Connect provider and OpenBao are stand-ins in
  `tests/`.
- **The mood document stays version 1.** Every document the service makes is checked
  with the workstation's validator (`tests/workstation_mood.py`, a verbatim copy).
- **Few dependencies.** A new runtime dependency needs a reason in the pull request.
  `uv.lock` is committed. `[tool.uv] exclude-newer` in `pyproject.toml` keeps releases
  younger than two weeks out; move the date forward on purpose when updating.
- **No shell commands from the service**, no writes outside the data directory.
- **Pin what CI uses.** Actions by commit with the release in a comment, base images by
  digest.
- **No binaries in Git.** The photos travel as an archive ([docs/photos.md](docs/photos.md)).
- **Text.** English, with `README.de.md` kept in step with `README.md`. Documentation
  states what is built and tested, and says plainly what was not tried.
- **Commits** follow [Conventional Commits](https://www.conventionalcommits.org/).

## Releases

Versions follow [Semantic Versioning](https://semver.org/) and come from the commits:
every merge to `main` runs `.github/workflows/release.yml` with the shared
[grethel-labs release actions](https://github.com/grethel-labs/.github/blob/main/actions/README.md).
A `feat:` title releases a new minor version, `fix:`, `perf:`, `security:` and
`refactor:` a patch version, a breaking change (`feat!:` or a `BREAKING CHANGE:` footer)
a new major version; other titles release nothing. The label `release:none` holds a
merge back. A `Release-As: X.Y.Z` footer names the version.

The workflow runs the checks, writes the version into `src/mood/__init__.py` of the
build, runs the image test, pushes `ghcr.io/grethel-labs/mood:X.Y.Z` for linux/amd64,
signs it with cosign (keyless), attaches a CycloneDX SBOM and a provenance attestation,
and creates the GitHub release with notes from the commits, the SBOM and
`opstend-adapter.yaml` with the image pinned by digest. There is no `latest` tag. A
manual run is a dry run: it runs the checks, builds the Python package and publishes
nothing; the image is tested in every pull request by CI.

The photo archive is not part of a release of the code; see
[docs/photos.md](docs/photos.md).
