# bin/service

The service contract of the grethel-labs repositories: operate a running mood service
from a configuration file.

```sh
bin/service OPERATION --config PATH [--format human|json]
```

It needs Python 3.13 and nothing else: it uses only the standard library and the
checks of `src/mood/`, so it runs from a checkout without `uv sync`.

| Operation | What it does | Exit code |
| --- | --- | --- |
| `validate` | checks the file against [config/schema.json](../config/schema.json) and the schedule rules and wallpaper sources against the palette; connects nowhere | 0 valid, 2 invalid |
| `plan` | reads the service and lists what `apply` would change (`schedules`, `wallpapers`) | 0, 1 when the service cannot be read |
| `apply` | puts the configured schedule and wallpaper sources where they differ | 0, 1 |
| `status` | the time zone, every scope, whether it follows `home`, its revision and its mood | 0, 1 |
| `health` | `/healthz`, the palette and the mood of `home`, with the token | 0 healthy, 1 unhealthy |
| `backup`, `restore`, `upgrade`, `destroy` | not implemented: OpsTend backs up the data volume and replaces the image | 3 |

`plan` and `apply` need a token with the right to write; the others read.

## The file

```json
{
  "version": 1,
  "service": {"url": "https://mood.example.test:8446", "ca_file": "/etc/mood/ca.pem"},
  "token": {"ref": "openbao:opstend/apps/mood/clients/contract#token"},
  "openbao": {
    "url": "https://openbao.example.test:8200",
    "tls_ca": "/etc/openbao/ca.pem",
    "approle": {
      "role_id": {"ref": "env:OPENBAO_ROLE_ID"},
      "secret_id": {"ref": "file:/run/credentials/mood/openbao-secret-id"}
    }
  },
  "schedules": [{"scope": "home", "at": "07:00", "mood": "morning"}],
  "wallpapers": {"default": "generated", "overrides": {"night": "photo"}}
}
```

`schedules` and `wallpapers` are optional; without them `plan` and `apply` leave that
part alone. The full example is [examples/mood.json](../examples/mood.json).

## Secret references

The token and the OpenBao credentials are never in the file, only references, resolved
when an operation runs and kept in memory only:

| Reference | Read from |
| --- | --- |
| `env:NAME` | the environment variable `NAME` |
| `file:/absolute/path` | a file, without surrounding white space |
| `openbao:MOUNT/PATH#FIELD` | field `FIELD` of the KV version 2 secret `PATH` in mount `MOUNT` of the `openbao` section, which signs in with a token (itself a reference) or with AppRole |

OpsTend keeps a client's token at `opstend/apps/mood/clients/<name>`, field `token`.
Every connection checks the certificate: to the service against `ca_file`, or the
system's authorities without it; to OpenBao against `tls_ca`, which is required. No output and no
error message contains a resolved value.
