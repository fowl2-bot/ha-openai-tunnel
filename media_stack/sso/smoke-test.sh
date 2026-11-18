#!/usr/bin/env bash
# Disposable *arr integrated-HA-auth proof; does not touch live HAOS.
set -euo pipefail
image="${IMAGE_TAG:-haos-media-stack:sso-ci}"
root="$(mktemp -d)"
name="sso-media-$$"
mock="sso-ha-$$"
net="sso-bridge-$$"
cleanup() {
  docker rm -f "$mock" >/dev/null 2>&1 || true
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  # Protected service state is owned by a non-runner UID in the test image.
  sudo rm -rf "$root" 2>/dev/null || true
}
trap cleanup EXIT

mkdir -p "$root/data" "$root/media"
echo '{"auto_configure": false}' > "$root/data/options.json"
docker network create --subnet 172.30.32.0/24 "$net" >/dev/null
docker run -d --name "$name" --network "$net" --ip 172.30.32.3 \
  --mount "type=bind,src=$root/data,dst=/data" \
  --mount "type=bind,src=$root/media,dst=/media/media-stack" \
  -p 127.0.0.1:18989:8989 -p 127.0.0.1:17878:7878 \
  -p 127.0.0.1:19696:9696 -p 127.0.0.1:18080:8080 \
  -p 127.0.0.1:15055:5055 -p 127.0.0.1:18099:8099 \
  "$image" >/dev/null

specs=('sonarr:18989:8990:v3' 'radarr:17878:7879:v3' 'prowlarr:19696:9697:v1')
for spec in "${specs[@]}"; do
  IFS=: read -r svc external internal api <<< "$spec"
  code=''
  for attempt in $(seq 1 90); do
    if ! docker inspect -f '{{.State.Running}}' "$name" | grep -qx true; then
      docker logs "$name" 2>&1 | tail -80
      echo 'Prototype exited during startup' >&2
      exit 1
    fi
    key="$(docker exec "$name" cat "/data/internal/$svc.key" 2>/dev/null || true)"
    if [[ -n "$key" ]]; then
      code="$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' \
        --max-time 2 -H "X-Api-Key: $key" \
        "http://127.0.0.1:$external/api/$api/system/status" || true)"
      if [[ "$code" == 200 ]]; then break; fi
    fi
    sleep 2
  done
  [[ "$code" == 200 ]] || { echo "$svc API not ready ($code)" >&2; exit 1; }
  # External UI mode must never disable the independent API-key check.
  bad="$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' \
    --max-time 3 -H 'X-Api-Key: invalid-key-for-bypass-check' \
    "http://127.0.0.1:$external/api/$api/system/status" || true)"
  [[ "$bad" == 401 || "$bad" == 403 ]] || {
    echo "$svc invalid API credential bypassed native API: HTTP $bad" >&2
    exit 1
  }
  echo "$svc authenticated native API works behind proxy; invalid key rejected"
done

# In real HAOS, only Supervisor at 172.30.32.2 can reach ingress.
# The temporary peer container simulates that exact trusted network identity.
# Request identity comes from the caller's HA session *only* in production;
# CI mimics Supervisor's verified headers to exercise proxy controls.
client() {
  docker run --rm --network "$net" --ip 172.30.32.2 curlimages/curl:8.16.0 \
    --noproxy '*' -sS --max-time 12 \
    -H 'X-Ingress-Path: /api/hassio_ingress/mocktoken' \
    -H "X-Remote-User-Id: ${HA_TEST_USER-admin-test-user}" \
    -H "X-Remote-User-Groups: ${HA_TEST_GROUPS-system-admin}" \
    -H 'X-Forwarded-Host: dawnha.local:8123' \
    -H 'X-Forwarded-Proto: https' "$@"
}

for spec in "${specs[@]}"; do
  IFS=: read -r svc external internal api <<< "$spec"
  body="$(client "http://$name:8099/$svc/")"
  [[ "${body,,}" == *"$svc"* ]] || { echo "Unexpected $svc HTML: ${body:0:280}" >&2; exit 1; }
  [[ "$body" != *'action="/login"'* ]] || { echo "$svc login still required" >&2; exit 1; }
  echo "HA admin receives $svc UI without app login"

  json="$(client "http://$name:8099/$svc/initialize.json")"
  [[ "$json" == *"/api/hassio_ingress/mocktoken/$svc"* ]] || {
    echo "Invalid $svc HA ingress bootstrap paths: ${json:0:250}" >&2; exit 1;
  }
  # The *browser* makes authenticated API calls without embedding a native
  # API secret in JavaScript; its API should be authorized by HA ingress.
  web_key="$(docker exec "$name" cat "/data/internal/$svc.key")"
  web_api_status="$(client -H "X-Api-Key: $web_key" -o /dev/null -w '%{http_code}' \
    "http://$name:8099/$svc/api/$api/system/status")"
  [[ "$web_api_status" == 200 ]] || {
    echo "$svc HA browser API failed: HTTP $web_api_status" >&2
    exit 1
  }
  # Even from HA ingress, an invalid native key must not bypass backend API.
  invalid_web_api="$(client -H 'X-Api-Key: invalid-test-key' -o /dev/null -w '%{http_code}' \
    "http://$name:8099/$svc/api/$api/system/status")"
  [[ "$invalid_web_api" == 401 || "$invalid_web_api" == 403 ]] || {
    echo "$svc accepted invalid browser API key: HTTP $invalid_web_api" >&2
    exit 1
  }

  for path in '/' "/api/$api/system/status"; do
    code="$(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' \
      --max-time 3 "http://127.0.0.1:$external$path")"
    [[ "$code" == 403 || "$code" == 401 ]] || {
      echo "Raw $svc UI/API bypass: $path -> $code" >&2; exit 1;
    }
  done
  code="$(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' \
    -H 'X-Remote-User-Id: forged' -H 'X-Remote-User-Groups: system-admin' \
    -H 'X-Ingress-Path: /api/hassio_ingress/mocktoken' \
    --max-time 3 "http://127.0.0.1:18099/$svc/")"
  [[ "$code" == 403 ]] || { echo "$svc ingress peer spoof: $code" >&2; exit 1; }

  for check in nonadmin anonymous; do
    if [[ "$check" == nonadmin ]]; then
      code="$(HA_TEST_GROUPS=system-users client -o /dev/null -w '%{http_code}' \
        "http://$name:8099/$svc/")"
    else
      code="$(HA_TEST_USER='' client -o /dev/null -w '%{http_code}' \
        "http://$name:8099/$svc/")"
    fi
    [[ "$code" == 403 ]] || { echo "$svc $check HA identity bypass: $code" >&2; exit 1; }
  done

  code="$(docker run --rm --network "$net" --ip 172.30.32.4 curlimages/curl:8.16.0 \
    --noproxy '*' -s -o /dev/null -w '%{http_code}' --max-time 3 \
    "http://$name:$internal/" || true)"
  [[ "$code" == 000 ]] || { echo "$svc raw backend leaked: HTTP $code" >&2; exit 1; }
  echo "$svc API key, HA admin permission, peer IP, backend loopback protections passed"
done

# qBittorrent's own WebUI uses localhost-only authentication bypass: it is
# unreachable by other containers/host ports, but HA ingress can proxy it.
qbit_html="$(client "http://$name:8099/qbittorrent/")"
[[ "${qbit_html,,}" == *qbittorrent* ]] || { echo "qBittorrent UI unavailable: ${qbit_html:0:280}" >&2; exit 1; }
code="$(client -o /dev/null -w '%{http_code}' "http://$name:8099/qbittorrent/api/v2/app/version")"
[[ "$code" == 200 ]] || { echo "qBittorrent HA SSO API access returned $code" >&2; exit 1; }
code="$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:18080/)"
[[ "$code" == 403 ]] || { echo "qBittorrent raw port bypass: $code" >&2; exit 1; }
code="$(HA_TEST_GROUPS=system-users client -o /dev/null -w '%{http_code}' "http://$name:8099/qbittorrent/")"
[[ "$code" == 403 ]] || { echo "qBittorrent non-admin bypass: $code" >&2; exit 1; }
code="$(docker run --rm --network "$net" --ip 172.30.32.4 curlimages/curl:8.16.0 \
  --noproxy '*' -s -o /dev/null -w '%{http_code}' --max-time 3 \
  "http://$name:8081/" || true)"
[[ "$code" == 000 ]] || { echo "qBittorrent raw bypass-enabled backend leaked: HTTP $code" >&2; exit 1; }
echo 'qBittorrent HA SSO, native-port isolation and admin checks passed'

# Seerr uses an HA-guarded Unix-socket sign-in broker. Before provisioning,
# login must fail closed rather than attempting to pass a Seerr auth page.
code="$(client -o /dev/null -w '%{http_code}' "http://$name:8099/seerr/sso")"
[[ "$code" == 503 ]] || { echo "Unprovisioned Seerr should refuse sign-in: $code" >&2; exit 1; }
code="$(HA_TEST_GROUPS=system-users client -o /dev/null -w '%{http_code}' "http://$name:8099/seerr/sso")"
[[ "$code" == 403 ]] || { echo "Seerr non-admin SSO bypass: $code" >&2; exit 1; }
code="$(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:15055/)"
[[ "$code" == 403 ]] || { echo "Seerr direct port bypass: $code" >&2; exit 1; }
code="$(docker run --rm --network "$net" --ip 172.30.32.4 curlimages/curl:8.16.0 \
  --noproxy '*' -s -o /dev/null -w '%{http_code}' --max-time 3 \
  "http://$name:5056/" || true)"
[[ "$code" == 000 ]] || { echo "Seerr internal backend leaked: HTTP $code" >&2; exit 1; }
echo 'Seerr restricted pre-configuration SSO and raw-port isolation passed'

# Jellyfin keeps its normal native authentication for TV/mobile clients. Its
# web SSO bootstrap is only reachable through a verified HA ingress session.
html="$(client "http://$name:8099/jellyfin/sso")"
[[ "$html" == *"jellyfin_credentials"* ]] || { echo 'Missing HA Jellyfin web bootstrap' >&2; exit 1; }
[[ "$html" != *'admin-password'* ]] || { echo 'Jellyfin password leaked in HTML' >&2; exit 1; }
code="$(HA_TEST_GROUPS=system-users client -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/sso")"
[[ "$code" == 403 ]] || { echo "Jellyfin non-admin SSO bypass: $code" >&2; exit 1; }
code="$(client -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
    -d '{"deviceId":"ha-ci-test-device-123"}' "http://$name:8099/jellyfin/sso-token")"
[[ "$code" == 503 ]] || { echo "Unprovisioned Jellyfin must not issue token: $code" >&2; exit 1; }
code="$(client -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/web/index.html")"
[[ "$code" == 200 ]] || { echo "Jellyfin web path routing failure: $code" >&2; exit 1; }
echo 'Jellyfin web bootstrap guarded by HA admin; no token before initialization'

# The ordinary app's first-run automation must work in the SSO build, too.
# This tests the entire media stack, not just mocked HA proxy headers.
docker exec "$name" sh -ec 'printf "{\"auto_configure\": true}\n" >/data/options.json'
if ! docker exec "$name" /bin/media-stack-configure; then
  echo 'Full automatic provisioning failed under SSO prototype' >&2
  docker logs --tail 90 "$name" 2>&1 | sed -E 's/(Password|ApiKey|Token)[=: ][^[:space:]]+/\1=[redacted]/Ig'
  exit 1
fi
state="$(docker exec "$name" cat /data/status/provisioning.json)"
[[ "$state" == *'"complete"'* ]] || { echo "Unexpected provisioning state: $state" >&2; exit 1; }
echo 'Full six-app first-run provisioning succeeded under HA SSO image'

auth="$(client -X POST -H 'Content-Type: application/json' \
  -d '{"deviceId":"ha-ci-test-device-123"}' "http://$name:8099/jellyfin/sso-token")"
if ! printf '%s' "$auth" | python3 -c 'import json,sys; j=json.load(sys.stdin); assert all(j.get(k) for k in ("AccessToken", "ServerId", "UserId"))'; then
  echo 'Jellyfin HA SSO native-token exchange failed' >&2
  exit 1
fi
echo 'HA admin can obtain normal Jellyfin client session without password exposure'

headers="$(client -D - -o /dev/null "http://$name:8099/seerr/sso")"
[[ "$headers" == *' 302 '* && "$headers" == *'connect.sid='* ]] || {
  echo 'Seerr SSO did not provide a native session cookie after provisioning' >&2
  echo "$headers" | sed -E 's/(connect\.sid=)[^; ]+/\1[redacted]/g' | head -12
  exit 1
}
[[ "$headers" == *'/api/hassio_ingress/mocktoken/seerr/'* ]] || {
  echo 'Seerr SSO cookie/redirect not scoped to HA ingress'; exit 1;
}
echo 'Seerr admin session issued from HA identity without password in browser'

if [[ "${RUN_BROWSER_SSO:-false}" == true ]]; then
  mock_conf="$root/mock-ha.conf"
  sed "s/@MEDIA_CONTAINER@/$name/g" media_stack/sso/mock-ha-ingress.conf > "$mock_conf"
  chmod 644 "$mock_conf"
  docker run -d --name "$mock" --network "$net" --ip 172.30.32.2 \
    --mount "type=bind,src=$mock_conf,dst=/etc/nginx/nginx.conf,readonly" \
    --mount "type=bind,src=$PWD/media_stack/sso/mock-ha-shell.html,dst=/etc/nginx/mock-ha-shell.html,readonly" \
    -p 127.0.0.1:18123:8123 nginx:1.27-alpine >/dev/null
  for _ in $(seq 1 30); do
    if curl --noproxy '*' -sf --max-time 2 \
      http://127.0.0.1:18123/api/hassio_ingress/mocktoken/ >/dev/null; then
      break
    fi
    sleep 1
  done
  echo 'Testing full iOS Safari/WebKit native UIs and sidebar reselect through simulated HA Core ingress'
  node media_stack/sso/browser-smoke.mjs
fi
