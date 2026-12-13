# Operations

## Settings

All settings are environment variables. The service refuses to start with a setting it
cannot use and says which one.

| Variable | Default | Meaning |
| --- | --- | --- |
| `MOOD_DATA_DIR` | `/data` | The data directory: `mood.db`, `tls/`, `photos/` |
| `MOOD_HOST` | `127.0.0.1` (`0.0.0.0` in the image) | Address to listen on |
| `MOOD_PORT` | `8446` | HTTPS port |
| `MOOD_TLS_CERT_FILE`, `MOOD_TLS_KEY_FILE` | — | A certificate and key to serve, for example from the Directory's authority |
| `MOOD_TLS_AUTO` | `false` | `true`: make an authority and a server certificate in `tls/` at the first start and keep them |
| `MOOD_TLS_NAMES` | — | Names and addresses for that certificate, separated by commas; the first is the address `mood connection` prints |
| `MOOD_PUBLIC_URL` | — | `https://…` address people open; needed for sign-in and checked as `Origin` of changes made by people |
| `MOOD_TIME_ZONE` | `UTC` | IANA name; the schedule follows this clock |
| `MOOD_READ_NETWORKS` | empty | CIDR ranges, separated by commas, that may read without a token |
| `MOOD_EDITORS_GROUP` | `mood-editors` | The group a person must be in to sign in |
| `MOOD_SESSION_HOURS` | `8` | Length of a person's session, 0.25 to 168 |
| `MOOD_OPSTEND_TOKEN` | — | A write token kept under the client name `opstend` at every start (at least 24 characters); for OpsTend |
| `MOOD_OIDC_ISSUER` | — | Issuer of the OpenID Connect provider; empty switches the sign-in of people off |
| `MOOD_OIDC_CLIENT_ID`, `MOOD_OIDC_CLIENT_SECRET` | — | The confidential client at the provider |
| `MOOD_OIDC_CA_FILE` or `MOOD_OIDC_CA_PEM` | system authorities | The authority of the provider's certificate, as a file or as PEM text |
| `MOOD_OIDC_GROUPS_CLAIM` | `groups` | The claim that lists a person's groups |
| `MOOD_OIDC_SCOPES` | `openid profile email` | Scopes asked for; must include `openid` |

There is no setting for plain HTTP and none that switches certificate checks off. The
server takes TLS 1.2 or newer, sends no `Server` header and does not believe
`X-Forwarded-For`: the address of the connection decides about `MOOD_READ_NETWORKS`.
If the service sees every client from one address (some container networks translate
addresses), leave `MOOD_READ_NETWORKS` empty.

## TLS

With `MOOD_TLS_AUTO=true` the service makes, at the first start, an authority
(`tls/ca.crt`, key `tls/ca.key`) and a server certificate for `MOOD_TLS_NAMES`. When the
names change, or the certificate is due, it makes a new server certificate with the same
authority at the next start. Clients trust
the authority, which `mood connection` prints as JSON (`url`, `ca`). The key files are
readable only by the service's user.

## Sign-in of people

The service is a confidential OpenID Connect client of the identity service
(`grethel-labs/identity`, authentik), whose people and groups come from the Directory
(FreeIPA):

1. In the Directory, make the group (`mood-editors`) and add it to
   `policy.web_application_groups`, so the identity service's sync reads it.
2. In the identity service, let its group filter include the group, and make the client
   with its action `client-key-add mood <MOOD_PUBLIC_URL>/auth/callback`. It prints the
   issuer, the client id and the client secret.
3. Set `MOOD_PUBLIC_URL`, `MOOD_OIDC_ISSUER`, `MOOD_OIDC_CLIENT_ID`,
   `MOOD_OIDC_CLIENT_SECRET` and, for a private authority, `MOOD_OIDC_CA_PEM`.

A person who is taken out of the group can no longer sign in after the identity
service's next sync; a session that is already open lasts until it ends.
`mood sessions revoke` ends every session at once.

These steps were tried only against a stand-in provider in the tests, not against a
real authentik and FreeIPA.

## Tokens

```sh
mood token add NAME                   # read token, printed once on the first line
mood token add --scope write NAME     # write token
mood token list                       # names, scopes, dates; never the tokens
mood token revoke NAME                # off at once
mood token revoke --if-exists NAME    # no token is not an error
```

A name is 1 to 63 of `a-z`, `0-9` and `-`, starting with a letter or a digit. A name
that has a token already is refused; revoke it first. The database keeps only SHA-256 hashes. Keep the printed token in a
secret store; OpsTend keeps it in OpenBao at `opstend/apps/mood/clients/<name>`.

## Photos

The 40 photos are installed into `photos/` of the data directory from their archive or
a folder ([photos.md](photos.md)):

```sh
mood photos install /data/mood-photos-1.tar
mood photos status
```

Only files whose SHA-256 is in the manifest are copied; anything else in the archive is
not read. The archive can be deleted afterwards.

## Logs

Standard error, one line per event: each change with who made it (kind and name of the
token or person, never a token), the schedule's changes, sign-ins and refused sign-ins,
and uvicorn's request lines (method, path, status). Request bodies are not logged.

## Backup

Back up the data directory. `mood.db` holds the moods, the schedule, the wallpaper
choice and hashes of tokens and sessions; `tls/` holds the authority's key, so treat a
backup as secret. Without `tls/` a restored service makes a new authority, and every
client needs it again. The photos can be installed again from their archive.

## Resources

One process. Memory and CPU were not measured; the OpsTend adapter gives it 0.5 CPU
and 256 MB. Limits: 200 scopes, 100 schedule rules, 8 KiB request bodies, 200
open event streams.
