# Security

## Reporting a vulnerability

Please report privately: on the repository page, open **Security** and choose
**Report a vulnerability**. If that button is missing, open an issue that says only
that you have a security report, without details, and a maintainer arranges a private
channel.

Say which version or image digest you used, what you did and what happened. A request
that shows the problem helps most.

Supported is the newest release. Fixes are released as a new release; older releases
are not patched.

## What to expect from the service

- **HTTPS only**, TLS 1.2 or newer, with a given certificate or an authority the
  service makes itself. There is no plain HTTP and no setting that switches
  certificate checks off, also not for the connections to the sign-in provider.
- **Reading** needs a token, a signed-in person, or an address in
  `MOOD_READ_NETWORKS` (empty by default). **Changing** needs a write token or a
  signed-in person in the group `MOOD_EDITORS_GROUP`. `/healthz` and `/v1/me` answer
  without either and give away no mood.
- **Tokens and sessions** are stored as SHA-256 hashes; a token is shown once, when it
  is made. A revoked token stops at once.
- **The sign-in of people** is OpenID Connect, Authorization Code with PKCE (S256), with
  state bound to the browser, a nonce, the ID token's signature checked against the
  provider's published keys (asymmetric algorithms only) and issuer, audience, `azp`
  and expiry checked; the token and userinfo endpoints must be on the issuer's host.
  Session cookies are `HttpOnly`, `Secure` and `SameSite=Lax`; a change made with a
  session must carry the service's own `Origin`.
- **Requests** are limited to 8 KiB bodies, 200 scopes, 100 schedule rules and 200
  open event streams. Responses carry `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and a Content Security
  Policy; the page sets text only, never HTML.
- **Photos** are served only when their SHA-256 matches the manifest in the code;
  `mood photos install` reads only regular files named in the manifest from an archive
  and checks each hash before it keeps the file.
- **The container** runs as user 10001 with a read-only root file system; it writes
  only to its data volume. In OpsTend it has no way out of its network and is
  published to the local network only.
- **Logs** name who changed what (the kind and name of a token or person), never a
  token, a cookie or a request body.

## Checking a release

Images are signed in the release workflow with cosign and the identity of that
workflow:

```sh
cosign verify ghcr.io/grethel-labs/mood:<version>@<digest> \
  --certificate-identity https://github.com/grethel-labs/mood/.github/workflows/release.yml@refs/heads/main \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

Each release has a CycloneDX SBOM of the image attached. The SBOM
(`cosign verify-attestation --type cyclonedx`) and the build provenance
(`gh attestation verify oci://ghcr.io/grethel-labs/mood@<digest> --repo grethel-labs/mood`)
are also attached to the image. No release has been made yet.
