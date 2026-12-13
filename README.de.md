# mood

<p align="center"><a href="README.md">English</a> · <b>Deutsch</b></p>

<p align="center"><b>Eine Stimmung für das ganze Zuhause.</b></p>

mood hält die aktuelle Stimmung eines Zuhauses: eine der 40 Stimmungen des Besitzers
(oder eigene Farben) für das ganze Zuhause und, wenn gewünscht, für einzelne Räume.
Bildschirme, Lichter, die Workstation und OpsTend lesen sie und folgen jeder Änderung
sofort. Zeitpläne führen das Zuhause von der Dämmerung bis in die Nacht; eine Person in
der richtigen Gruppe oder ein Gerät mit Token ändert sie von Hand.

**Stand: 0.1.0, noch nicht veröffentlicht.** Ausprobiert wurde:

- **Unit- und API-Tests** (pytest, ohne Netz): das Stimmungsdokument, Revisionen über
  Räume hinweg, Zeitpläne über Sommer- und Winterzeit, Long Poll und Server-Sent Events,
  Tokens, die Anmeldung von Personen gegen einen nachgebauten OpenID-Connect-Anbieter,
  TLS, die Installation der Fotos und `bin/service` gegen einen laufenden Server und ein
  nachgebautes OpenBao. Jedes Dokument, das der Dienst erzeugt, wird mit einer Kopie des
  Prüfers der Workstation geprüft.
- **Das Image**, mit Podman gebaut und von `scripts/image_smoke.sh` schreibgeschützt
  gestartet: HTTPS mit eigener Zertifizierungsstelle, ein Token im Container erzeugt,
  eine Stimmung gesetzt und gelesen.
- **Die 40 Fotos des Besitzers**, mit `scripts/pack_photos.py` gepackt und mit
  `mood photos install` installiert: alle 40 Prüfsummen stimmten.
- **Nicht ausprobiert:** ein echtes FreeIPA und authentik, eine Installation durch
  OpsTend, die Seite in einem echten Browser, der Release-Workflow, arm64 und ein
  Verbraucher, der dem Dienst folgt (die Workstation tut es noch nicht).

[API](docs/api.md) · [Betrieb](docs/operations.md) · [bin/service](docs/contract.md) · [Fotos](docs/photos.md) · [OpsTend-Adapter](integration/opstend/README.md) · [Entwurf](docs/superpowers/specs/2026-12-13-mood-service-design.md) · [Sicherheit](SECURITY.md) · [Änderungen](CHANGELOG.md)

Die weiteren Dokumente sind auf Englisch.

## Was es ist

- **Die Palette.** 40 Stimmungen mit festen Kennungen, englischen und deutschen Namen,
  fünf Farben und einer Bewegungsstärke (`GET /v1/palette`), oder `custom` mit fünf
  eigenen Farben.
- **Das Stimmungsdokument** (`application/vnd.grethel.mood+json`, Version 1), das Format,
  das die Workstation schon liest: `id`, `colors`, `motion`, `revision`, `changed_at`,
  `scope`.
- **Räume.** `home` gibt es immer. Jeder andere Name (`living-room`, `office`, …) folgt
  `home`, bis jemand ihn setzt, und kann wieder zum Folgen zurückkehren.
- **Sofort.** `GET /v1/scopes/{scope}/events` (Server-Sent Events) oder ein Long Poll mit
  `?wait=30&after=REV`; das `ETag` ist die Revision.
- **Zeitpläne.** Regeln wie `{"scope": "home", "at": "07:00", "mood": "morning"}` in einer
  Zeitzone. Eine Änderung von Hand bleibt bis zur nächsten geplanten Zeit.
- **Hintergrundbilder.** Pro Stimmung zeichnet der Verbraucher sein Hintergrundbild aus
  den Farben (`generated`) oder zeigt das Foto des Besitzers dazu (`photo`, von Unsplash,
  mit Nennung der Fotografen). Die Fotos sind weder im Repository noch im Image
  ([warum](docs/photos.md)).
- **Wer sie ändern darf.** Personen melden sich mit OpenID Connect an (über den
  Identitätsdienst von grethel-labs, dessen Gruppen aus dem Directory kommen) und müssen
  in der Gruppe `mood-editors` sein. Geräte und Automationen nutzen Tokens; der Dienst
  speichert nur deren Hashes. Heimnetze können ohne Token lesen dürfen. Nur HTTPS.

## Starten

Aus einem Checkout, mit Python 3.13 und [uv](https://docs.astral.sh/uv/):

```sh
uv sync
export MOOD_DATA_DIR=./data MOOD_TLS_AUTO=true MOOD_TLS_NAMES=localhost MOOD_TIME_ZONE=Europe/Berlin
TOKEN=$(uv run mood token add --scope write me | head -1)   # nur einmal ausgegeben
uv run mood connection | python3 -c 'import json,sys; print(json.load(sys.stdin)["ca"])' > ca.pem
uv run mood serve &                                         # https://localhost:8446
curl --cacert ca.pem -H "Authorization: Bearer $TOKEN" https://localhost:8446/v1/scopes/home/mood
curl --cacert ca.pem -H "Authorization: Bearer $TOKEN" -X PUT \
     -H 'Content-Type: application/json' -d '{"id": "ocean"}' \
     https://localhost:8446/v1/scopes/living-room/mood
```

Die Einstellungen stehen in [docs/operations.md](docs/operations.md). In OpsTend ist der
Dienst eine Anwendung: [integration/opstend](integration/opstend/README.md).

## Lizenz

Apache-2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)). Die Stimmungsfotos gehören nicht zu
diesem Repository; sie stehen unter der [Unsplash License](https://unsplash.com/license)
und sind in [docs/photos.md](docs/photos.md) genannt.
