#!/usr/bin/env bash
# Disposable Sonarr-only integrated-HA-auth proof; never touches live HAOS.
set -euo pipefail
image="${IMAGE_TAG:-haos-media-stack:sso-ci}"
root="$(mktemp -d)"
name="sso-media-$$"
net="sso-bridge-$$"
cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  rm -rf "$root"
}
trap cleanup EXIT

mkdir -p "$root/data" "$root/media"
echo '{"auto_configure": false}' > "$root/data/options.json"
docker network create --subnet 172.30.32.0/24 "$net" >/dev/null
docker run -d --name "$name" --network "$net" --ip 172.30.32.3 \
  --mount "type=bind,src=$root/data,dst=/data" \
  --mount "type=bind,src=$root/media,dst=/media/media-stack" \
  -p 127.0.0.1:18989:8989 -p 127.0.0.1:18099:8099 \
  "$image" >/dev/null

key=""
for attempt in $(seq 1 90); do
  if ! docker inspect -f '{{.State.Running}}' "$name" | grep -qx true; then
    docker logs "$name" 2>&1 | tail -80
    echo 'Prototype exited during startup' >&2
    exit 1
  fi
  key="$(docker exec "$name" cat /data/internal/sonarr.key 2>/dev/null || true)"
  if [[ -n "$key" ]]; then
    status="$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' \
      --max-time 2 -H "X-Api-Key: $key" \
      http://127.0.0.1:18989/api/v3/system/status || true)"
    if [[ "$status" == 200 ]]; then break; fi
  fi
  sleep 2
done
[[ "${status:-}" == 200 ]] || { echo 'Sonarr API not ready' >&2; exit 1; }
echo 'Authenticated native Sonarr API works behind front proxy'

# In the real app the only accepted peer for :8099 is Supervisor at 172.30.32.2.
# A temporary *client* container uses precisely that address; raw host access
# and a separate sibling-container address remain untrusted.
client() {
  docker run --rm --network "$net" --ip 172.30.32.2 curlimages/curl:8.16.0 \
    --noproxy '*' -sS --max-time 12 \
    -H 'X-Ingress-Path: /api/hassio_ingress/mocktoken' \
    -H 'X-Remote-User-Id: admin-test-user' \
    -H 'X-Remote-User-Groups: system-admin' \
    -H 'X-Forwarded-Host: dawnha.local:8123' \
    -H 'X-Forwarded-Proto: https' "$@"
}

body="$(client "http://$name:8099/sonarr/")"
[[ "$body" == *'Sonarr'* ]] || { echo "Unexpected Sonarr page: ${body:0:300}" >&2; exit 1; }
[[ "$body" != *'action="/login"'* ]] || { echo 'Sonarr login still required' >&2; exit 1; }
echo 'HA administrator receives native Sonarr UI without local login'

json="$(client "http://$name:8099/sonarr/initialize.json")"
[[ "$json" == *'/api/hassio_ingress/mocktoken/sonarr'* ]] || {
    echo "Invalid ingress asset URL base: ${json:0:300}" >&2; exit 1;
}
echo 'Sonarr client-side asset URLs have dynamic HA ingress prefix'

for probe in \
  'http://127.0.0.1:18989/' \
  'http://127.0.0.1:18989/api/v3/system/status'; do
  code="$(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 3 "$probe")"
  [[ "$code" == 403 || "$code" == 401 ]] || { echo "Raw UI/API bypass: $probe -> $code" >&2; exit 1; }
done
code="$(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' \
  -H 'X-Remote-User-Id: forged' -H 'X-Remote-User-Groups: system-admin' \
  -H 'X-Ingress-Path: /api/hassio_ingress/mocktoken' \
  --max-time 3 http://127.0.0.1:18099/sonarr/)"
[[ "$code" == 403 ]] || { echo "Ingress IP bypass: $code" >&2; exit 1; }
echo 'Direct public UI, missing API credentials, forged HA headers all rejected'

# The privileged, verified HA peer must also prove admin membership and user ID.
for header in 'X-Remote-User-Groups: system-users' 'X-Remote-User-Id:'; do
  code="$(client -H "$header" -o /dev/null -w '%{http_code}' \
    "http://$name:8099/sonarr/")"
  [[ "$code" == 403 ]] || { echo "Missing HA administrator check: $code" >&2; exit 1; }
done
echo 'Non-admin and anonymous HA sessions rejected'

# No process on another Docker network can connect to upstream :8990.
code="$(docker run --rm --network "$net" --ip 172.30.32.4 curlimages/curl:8.16.0 \
  --noproxy '*' -s -o /dev/null -w '%{http_code}' --max-time 3 \
  "http://$name:8990/" || true)"
[[ "$code" == 000 ]] || { echo "Loopback-only Sonarr backend leaked: HTTP $code" >&2; exit 1; }
echo 'Backend bound to loopback, not sibling-container network'
