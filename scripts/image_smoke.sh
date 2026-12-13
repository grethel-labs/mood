#!/bin/sh
# Start the image as OpsTend does (read-only, own user, a data volume, its own
# authority), then: health over verified TLS, a token from the command line, a change
# and a read with it, and a refusal without it.
#   scripts/image_smoke.sh IMAGE
set -eu
image=$1
engine=${CONTAINER_ENGINE:-docker}
name=mood-smoke-$$
port=${SMOKE_PORT:-18446}
work=$(mktemp -d)
cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then "$engine" logs "$name" 2>&1 | tail -n 40 || true; fi
    "$engine" rm -f "$name" >/dev/null 2>&1 || true
    "$engine" volume rm -f "$name" >/dev/null 2>&1 || true
    rm -rf "$work"
    exit "$status"
}
trap cleanup EXIT

"$engine" volume create "$name" >/dev/null
"$engine" run -d --name "$name" --read-only -v "$name:/data" -p "127.0.0.1:$port:8446" \
    -e MOOD_TLS_AUTO=true -e MOOD_TLS_NAMES=localhost -e MOOD_TIME_ZONE=Europe/Berlin \
    "$image" >/dev/null

ca() {
    python3 -c 'import json, sys; open(sys.argv[2], "w").write(json.load(open(sys.argv[1]))["ca"])' "$@"
}
tries=0
until "$engine" exec "$name" mood connection >"$work/connection.json" 2>/dev/null \
    && ca "$work/connection.json" "$work/ca.pem" \
    && curl -fsS --cacert "$work/ca.pem" --max-time 2 -o /dev/null "https://localhost:$port/healthz"; do
    tries=$((tries + 1))
    [ "$tries" -lt 60 ] || { echo "the service did not start" >&2; exit 1; }
    sleep 1
done
echo "health over verified TLS: ok"

if curl -fsS -o /dev/null "https://localhost:$port/healthz" 2>/dev/null; then
    echo "a client without the authority was served" >&2; exit 1
fi
code=$(curl -sS --cacert "$work/ca.pem" -o /dev/null -w '%{http_code}' "https://localhost:$port/v1/scopes/home/mood")
[ "$code" = 401 ] || { echo "reading without a token gave $code" >&2; exit 1; }

token=$("$engine" exec "$name" mood token add --scope write -- smoke | head -n 1)
auth="authorization: Bearer $token"
curl -fsS --cacert "$work/ca.pem" -H "$auth" -H 'content-type: application/json' \
    -X PUT -d '{"id": "ocean"}' "https://localhost:$port/v1/scopes/living-room/mood" >/dev/null
got=$(curl -fsS --cacert "$work/ca.pem" -H "$auth" "https://localhost:$port/v1/scopes/living-room/mood")
echo "$got" | grep -q '"id": "ocean"' || { echo "unexpected mood: $got" >&2; exit 1; }
echo "token, change and read: ok"

# The schedule set the time-of-day mood of home at the first start.
home=$(curl -fsS --cacert "$work/ca.pem" -H "$auth" "https://localhost:$port/v1/scopes/home/mood")
echo "$home" | grep -Eq '"id": "(dawn|morning|daytime|evening|night)"' \
    || { echo "home has no time-of-day mood: $home" >&2; exit 1; }
echo "schedule at the first start: ok"

said=$("$engine" run --rm --network=none "$image" --version)
echo "version: $said"
