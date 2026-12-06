#!/usr/bin/env bash
# Disposable *arr integrated-HA-auth proof; does not touch live HAOS.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../smoke-runtime.sh"
image="${IMAGE_TAG:-haos-media-stack:sso-ci}"
root="$(mktemp -d)"
name="sso-media-$$"
mock="sso-ha-$$"
net="sso-bridge-$$"
diagnose_stopped_container() {
  local running exit_code oom_killed
  running="$(docker inspect -f '{{.State.Running}}' "$name" 2>/dev/null || true)"
  [[ "$running" == true ]] && return 0
  exit_code="$(docker inspect -f '{{.State.ExitCode}}' "$name" 2>/dev/null || true)"
  oom_killed="$(docker inspect -f '{{.State.OOMKilled}}' "$name" 2>/dev/null || true)"
  printf 'Container stopped: exit=%s oom=%s; raw error and logs suppressed to prevent credential disclosure\n' \
    "$exit_code" "$oom_killed" >&2
}
cleanup() {
  if docker inspect "$name" >/dev/null 2>&1; then
    diagnose_stopped_container || true
  fi
  docker rm -f "$mock" >/dev/null 2>&1 || true
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  # Protected service state is owned by a non-runner UID in the test image.
  fixture_admin rm -rf -- "$root" 2>/dev/null || true
}
trap cleanup EXIT

mkdir -p "$root/data" "$root/media"
# Always exercise real per-user watch-history isolation, including runners
# without ffmpeg. The generator uses only Python's standard library.
mkdir -p "$root/media/movies"
python3 media_stack/sso/create-fixture.py "$root/media/movies/Profile Isolation.avi"
# The launcher deliberately preserves user-provided folders and refuses
# non-writable media; prepare this test-owned directory with the same
# root:media(2100)/2775 ownership as a fresh bootstrap creates.
fixture_admin chown 0:2100 "$root/media/movies"
fixture_admin chmod 2775 "$root/media/movies"
echo '{"auto_configure": false, "plugins": ["playback-reporting", "jellyfin-enhanced", "open-subtitles"]}' > "$root/data/options.json"
# The new preboot options gate requires root ownership and mode 0600 before
# plugin loading. A runner-owned 0644 fixture would fail before Jellyfin starts.
chmod 0600 "$root/data/options.json"
fixture_admin chown 0:0 "$root/data/options.json"
docker network create --subnet 172.30.32.0/24 "$net" >/dev/null
docker run -d --name "$name" --network "$net" --ip 172.30.32.3 \
  --mount "type=bind,src=$root/data,dst=/data" \
  --mount "type=bind,src=$root/media,dst=/media/media-stack" \
  -p 127.0.0.1:18989:8989 -p 127.0.0.1:17878:7878 \
  -p 127.0.0.1:19696:9696 -p 127.0.0.1:18080:8080 \
  -p 127.0.0.1:15055:5055 -p 127.0.0.1:18099:8099 \
  "$image" >/dev/null

# Plugin archive was bundled at Nix build, pinned to Jellyfin 12.4 and applied
# before runit starts the server. Verify persisted files and exact manifest.
for attempt in $(seq 1 40); do
  if docker exec "$name" /bin/media-stack-plugins verify >/dev/null 2>&1; then break; fi
  sleep 1
done
docker exec "$name" /bin/media-stack-plugins verify
# Must exist before the first request; Jellyfin silently resets malformed
# plugin XML to JS-injecting defaults unless the launcher enforces a seal.
docker exec "$name" /bin/media-stack-je-preboot \
  /data/jellyfin/plugins/configurations --verify --owner-uid 2105 --owner-gid 2100
[[ "$(docker exec "$name" cat /data/jellyfin/plugins/media-stack-playback-reporting/meta.json)" == *'"version": "19.0.0.0"'* ]] || {
  echo 'Pinned plugin metadata missing from persisted volume' >&2; exit 1;
}
echo 'Pinned offline Jellyfin plugin installed and verified before service startup'

specs=('sonarr:18989:8990:v3' 'radarr:17878:7879:v3' 'prowlarr:19696:9697:v1')
for spec in "${specs[@]}"; do
  IFS=: read -r svc external internal api <<< "$spec"
  code=''
  for attempt in $(seq 1 90); do
    if ! docker inspect -f '{{.State.Running}}' "$name" | grep -qx true; then
      diagnose_stopped_container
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
  docker run --rm --network "$net" --ip 172.30.32.2 docker.io/curlimages/curl:8.16.0 \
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

  code="$(docker run --rm --network "$net" --ip 172.30.32.4 docker.io/curlimages/curl:8.16.0 \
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
code="$(docker run --rm --network "$net" --ip 172.30.32.4 docker.io/curlimages/curl:8.16.0 \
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
code="$(docker run --rm --network "$net" --ip 172.30.32.4 docker.io/curlimages/curl:8.16.0 \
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
code="$(client -o /dev/null -w '%{http_code}' -X POST -H 'Origin: https://dawnha.local:8123' \
    -H 'Content-Type: application/json' -d '{"deviceId":"ha-ci-test-device-123"}' \
    "http://$name:8099/jellyfin/sso-token")"
[[ "$code" == 503 ]] || { echo "Unprovisioned Jellyfin must not issue token: $code" >&2; exit 1; }
# An unprovisioned user must not bypass the HA Web identity broker.
# Jellyfin plugin assembly initialization can briefly return 502; require
# native Jellyfin startup before accepting the broker's 401.
code=''
for attempt in $(seq 1 75); do
  code="$(client -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/web/index.html" || true)"
  [[ "$code" == 401 ]] && break
  if [[ "$(docker inspect -f '{{.State.Running}}' "$name")" != true ]]; then
    echo 'Jellyfin stack exited before Web became ready' >&2
    diagnose_stopped_container
    exit 1
  fi
  sleep 2
done
[[ "$code" == 401 ]] || {
  echo "Unprovisioned Web UI must reject broker-less access: HTTP $code" >&2
  exit 1
}
# The server-only JE DLL must never inject JS into the HA-shared origin,
# regardless of plugin XML flags. Check before enabling any web identity.
docker exec "$name" python3 - <<'PYJEWEB'
import urllib.request
with urllib.request.urlopen('http://127.0.0.1:8096/web/index.html', timeout=8) as response:
    index = response.read(2 * 1024 * 1024).decode('utf-8')
assert '/JellyfinEnhanced/script' not in index
assert '/JellyfinEnhanced/bundle.js' not in index
PYJEWEB
echo 'Jellyfin web bootstrap guarded by HA admin; no token before initialization'

# The ordinary app's first-run automation must work in the SSO build, too.
# This tests the entire media stack, not just mocked HA proxy headers.
docker exec -i "$name" python3 - <<'PYOPTIONS'
import json
from pathlib import Path
options = {"auto_configure": True, "audiobooks": True,
           "plugins": ["playback-reporting", "jellyfin-enhanced",
                       "open-subtitles"]}
Path("/data/options.json").write_text(json.dumps(options) + "\n")
PYOPTIONS
if ! docker exec "$name" /bin/media-stack-configure; then
  echo 'Full automatic provisioning failed under SSO prototype' >&2
  echo 'Container logs suppressed to prevent credential disclosure' >&2
  exit 1
fi
state="$(docker exec "$name" cat /data/status/provisioning.json)"
[[ "$state" == *'"complete"'* ]] || { echo "Unexpected provisioning state: $state" >&2; exit 1; }
echo 'Full six-app first-run provisioning succeeded under HA SSO image'
# The opt-in Books library is packaged into the actual preview image, not
# merely tested as a host-side standalone script. Repeat to assert idempotence.
docker exec "$name" test -d /media/media-stack/audiobooks
docker exec "$name" /bin/media-stack-jellyfin-books | grep -q 'existing Books library preserved'
echo 'SSO image Books library created, correctly packaged and idempotent'

# Key sourced from Seerr's authenticated /settings/main API, not its private
# settings store. Only root in the container may read the result.
docker exec -i "$name" python3 - <<'PYSEERR'
from pathlib import Path
import stat, urllib.request
p = Path('/data/internal/seerr.key')
assert p.is_file() and not p.is_symlink()
assert stat.S_IMODE(p.stat().st_mode) == 0o600
key = p.read_text().strip()
req = urllib.request.Request('http://127.0.0.1:5056/api/v1/settings/main',
                             headers={'X-Api-Key': key})
with urllib.request.urlopen(req, timeout=8) as result:
    assert result.status == 200
PYSEERR
echo 'Seerr global API key retrieved using authenticated administrator API and stored privately'
# JE's global Seerr key is a second privileged copy, kept in Jellyfin-only
# XML mode 0600. The first response and REST config are script-free.
docker exec "$name" /bin/media-stack-je-preboot \
  /data/jellyfin/plugins/configurations --verify --owner-uid 2105 --owner-gid 2100
docker exec "$name" python3 - <<'PYJECONFIG'
import json, urllib.request
from pathlib import Path
from xml.etree import ElementTree as ET
root = ET.parse('/data/jellyfin/plugins/configurations/Jellyfin.Plugin.JellyfinEnhanced.xml').getroot()
assert root.findtext('JellyseerrEnabled') == 'true'
assert root.findtext('JellyseerrApiKey') == Path('/data/internal/seerr.key').read_text().strip()
for flag in ('DisableScriptInjectionMiddleware', 'DisableBrandingMiddleware'):
    assert root.findtext(flag) == 'true'
assert root.findtext('JellyseerrAutoImportUsers') == 'false'
req=urllib.request.Request('http://127.0.0.1:8096/JellyfinEnhanced/public-config')
with urllib.request.urlopen(req, timeout=8) as response:
    assert response.status == 200
    assert Path('/data/internal/seerr.key').read_text().strip().encode() not in response.read(1024*1024)
for path in ('/JellyfinEnhanced/script', '/JellyfinEnhanced/bundle.js',
             '/JellyfinEnhanced/js/plugin.js', '/JellyfinEnhanced/Configuration/jeAdmin.js'):
    try:
        urllib.request.urlopen('http://127.0.0.1:8096' + path, timeout=5)
    except urllib.error.HTTPError as exc:
        assert exc.code == 404, (path, exc.code)
    else:
        raise AssertionError('Server-only JE unexpectedly serves browser JS: '+path)
PYJECONFIG
echo 'Pinned server-only Jellyfin Enhanced active with sealed, private Seerr configuration'


# The HA Web SSO broker must return only an opaque, non-secret marker. It must
# NOT issue a usable native administrator token into the shared HA origin.
auth="$(client -X POST -H 'Origin: https://dawnha.local:8123'   -H 'Content-Type: application/json' -d '{"deviceId":"ha-ci-test-device-123"}'   "http://$name:8099/jellyfin/sso-token")"
printf '%s' "$auth" | python3 -c '
import json,sys
j=json.load(sys.stdin)
assert j["AccessToken"]=="ha-managed-jellyfin-session-v1", "native bearer exposed to HA"
assert all(j.get(k) for k in ("ServerId", "UserId"))
'
echo 'HA Web bootstrap returned only a non-secret ingress marker; never a Jellyfin token'

# Jellyfin must report a loaded (not just unpacked) plugin over its native
# administrator API. Neither the plugin nor its auth material is served in HA.
# Native plugin administration is exercised INSIDE the disposable container.
# Never obtain its token via HA ingress or print it outside the container.
docker exec -i "$name" python3 - <<'PYPLUGIN'
import http.client, json
from pathlib import Path
password = Path('/data/internal/jellyfin.admin-password').read_text().strip()
base = ('MediaBrowser Client="Media Stack CI", Device="Plugin check", '
        'DeviceId="ci-plugin-check", Version="1.0"')
conn = http.client.HTTPConnection('127.0.0.1', 8096, timeout=10)
payload = json.dumps({'Username':'admin','Pw':password}).encode()
conn.request('POST','/Users/AuthenticateByName',payload,
             {'Authorization':base, 'Content-Type':'application/json'})
response = conn.getresponse()
assert response.status == 200, 'Jellyfin local plugin-admin login failed'
token = json.load(response)['AccessToken']
conn.close()
conn = http.client.HTTPConnection('127.0.0.1', 8096, timeout=10)
conn.request('GET','/Plugins',headers={'Authorization':base+', Token="'+token+'"'})
response = conn.getresponse()
assert response.status == 200, 'Jellyfin plugin API did not accept local admin'
plugins = json.load(response)
expected = {'Playback Reporting': '19.0.0.0', 'Jellyfin Enhanced': '12.16.0.0',
            'Open Subtitles': '25.0.0.0'}
actual = {p['Name']: p for p in plugins}
for name, version in expected.items():
    assert name in actual and actual[name].get('Status') == 'Active', name + ' not Active'
    assert actual[name].get('Version') == version, name + ' version mismatch'
conn.close()
PYPLUGIN
echo 'Jellyfin 12 native API confirms all four pinned plugin binaries loaded and active'

# The server generates icon scratch files inside its plugin folder; root-owned
# DLLs must remain protected even though Jellyfin may create temporary PNGs.
docker exec -i --user 2105:2100 "$name" python3 - <<'PYICON'
from pathlib import Path
import os, stat, tempfile
folder = Path('/data/jellyfin/plugins/media-stack-playback-reporting')
info = folder.stat()
assert info.st_uid == 0 and info.st_gid == 2100
assert stat.S_IMODE(info.st_mode) == 0o1770
with tempfile.NamedTemporaryFile(prefix='jellyfin-icon-check.', suffix='.png',
                                 dir=folder, delete=True) as temp:
    temp.write(b'disposable check')
dlls = list(folder.glob('*.dll'))
assert dlls, 'No pinned plugin assembly'
assert all(dll.stat().st_uid == 0 for dll in dlls)
try:
    dlls[0].unlink()
except PermissionError:
    pass
else:
    raise AssertionError('Jellyfin could replace pinned plugin DLL')
PYICON
echo 'Jellyfin may create runtime icon scratch but cannot replace root-owned plugin DLLs'

# The old preview wrongly mapped every HA user to the same Seerr admin.
# Even after account provisioning, deny Seerr SSO and old browser cookies
# until native per-user sessions are independently accepted.
for path in /seerr/sso /seerr/ /seerr/api/v1/auth/me; do
  headers="$(client -D - -o /dev/null -H 'Cookie: connect.sid=stale-admin-cookie' "http://$name:8099$path")"
  [[ "$headers" == *' 503 '* && "$headers" != *'Set-Cookie:'* ]] || {
    echo "Unsafe Seerr browser access/cookie at $path" >&2; exit 1;
  }
done
echo 'Seerr browser SSO and stale admin cookies fail closed for all HA users'

# The installed preview sets up a dedicated non-admin Jellyfin account. The
# native TV/mobile client itself creates the code; an HA administrator enters
# that code through the trusted ingress broker, which authorizes only the
# managed playback identity (never the Jellyfin administrator).
viewer="$(docker exec "$name" cat /data/internal/jellyfin.viewer-id)"
[[ "$viewer" =~ ^[0-9a-fA-F-]{32,36}$ ]] || { echo 'Missing viewer identity'; exit 1; }
form="$(client "http://$name:8099/jellyfin/pair")"
csrf="$(printf '%s' "$form" | python3 -c 'import re,sys; text=sys.stdin.read(); m=re.search(r"name=\"csrf\" value=\"([a-zA-Z0-9_-]+)\"",text); assert m; print(m.group(1))')"
[[ -n "$csrf" && "$form" == *'Media Stack Viewer'* ]] || {
  echo 'Pairing form must show the non-admin account'; exit 1;
}
code="$(HA_TEST_GROUPS=system-users client -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/pair")"
[[ "$code" == 403 ]] || { echo 'Non-admin HA user could open device pairing'; exit 1; }
code="$(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 3 \
  http://127.0.0.1:18099/jellyfin/pair)"
[[ "$code" == 403 ]] || { echo 'Non-Supervisor peer could reach pairing'; exit 1; }

# Simulate the native Jellyfin client. Its own backend-issued secret remains
# inside this test and is never shown by the HA browser pairing page.
quick="$(docker run --rm --network "$net" --ip 172.30.32.4 docker.io/curlimages/curl:8.16.0 \
  --noproxy '*' -fsS --max-time 5 -X POST \
  -H 'Authorization: MediaBrowser Client="Jellyfin TV", Device="Demo TV", DeviceId="ci-tv-12345", Version="1.0"' \
  "http://$name:8096/QuickConnect/Initiate")"
quick_code="$(printf '%s' "$quick" | python3 -c 'import json,sys; print(json.load(sys.stdin)["Code"])')"
quick_secret="$(printf '%s' "$quick" | python3 -c 'import json,sys; print(json.load(sys.stdin)["Secret"])')"
[[ "$quick_code" =~ ^[1-9][0-9]{5}$ ]] || { echo 'Native client did not receive six-digit Quick Connect code'; exit 1; }

wrong_origin="$(client -X POST -H 'Origin: https://attacker.example' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "csrf=$csrf" --data-urlencode "action=pair" \
  --data-urlencode "profile=shared" --data-urlencode "code=$quick_code" \
  -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/pair")"
[[ "$wrong_origin" == 403 ]] || { echo 'Cross-origin pairing attempt accepted'; exit 1; }
unauthorized="$(client -X POST -H 'Origin: https://dawnha.local:8123' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "csrf=invalid-csrf-token" --data-urlencode "action=pair" \
  --data-urlencode "profile=shared" --data-urlencode "code=$quick_code" \
  -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/pair")"
[[ "$unauthorized" == 403 ]] || { echo "Invalid pairing CSRF accepted: $unauthorized"; exit 1; }
paired="$(client -X POST -H 'Origin: https://dawnha.local:8123' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "csrf=$csrf" --data-urlencode "action=pair" \
  --data-urlencode "profile=shared" --data-urlencode "code=$quick_code" \
  "http://$name:8099/jellyfin/pair")"
[[ "$paired" == *'Device authorized'* ]] || { echo 'Jellyfin pairing failed'; exit 1; }
replayed="$(client -X POST -H 'Origin: https://dawnha.local:8123' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "csrf=$csrf" --data-urlencode "action=pair" \
  --data-urlencode "profile=shared" --data-urlencode "code=$quick_code" \
  -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/pair")"
[[ "$replayed" == 403 ]] || { echo 'Pairing token replay accepted'; exit 1; }
state="$(docker run --rm --network "$net" --ip 172.30.32.4 docker.io/curlimages/curl:8.16.0 \
  --noproxy '*' -fsS --max-time 6 \
  "http://$name:8096/QuickConnect/Connect?secret=$quick_secret")"
printf '%s' "$state" | python3 -c 'import json,sys; s=json.load(sys.stdin); assert s["Authenticated"] is True'
# Actually redeem the code as the *native* phone/TV client and confirm the
# account ID is the limited Viewer, never the HA/Jellyfin administrator.
authed="$(docker run --rm --network "$net" --ip 172.30.32.4 docker.io/curlimages/curl:8.16.0 \
  --noproxy '*' -fsS --max-time 6 -X POST \
  -H 'Content-Type: application/json' \
  --data-binary "{\"Secret\":\"$quick_secret\"}" \
  "http://$name:8096/Users/AuthenticateWithQuickConnect")"
printf '%s' "$authed" | python3 -c 'import json,sys; d=json.load(sys.stdin); viewer=sys.argv[1].replace("-", "").lower(); assert d.get("AccessToken"); u=d["User"]; assert u["Id"].replace("-", "").lower()==viewer; assert u["Policy"]["IsAdministrator"] is False' "$viewer"
echo 'Native Jellyfin client redeemed Quick Connect as non-admin Viewer; origin/CSRF/replay checks passed'

# Two separately provisioned non-admin profiles, both paired natively and
# checked for independent account ID and per-user played status.
source media_stack/sso/profiles-docker-smoke.sh
source media_stack/sso/web-sso-docker-smoke.sh

# qBittorrent writes its own preferences on graceful shutdown. The SSO
# rebind policy must accept the *actual* persisted format without trusting
# unknown addresses/ports or relaxing authentication checks. Only output
# these allowlisted non-secret settings to diagnose a reboot regression.
docker exec -i "$name" python3 - <<'PYQBIT'
from pathlib import Path
p=Path('/data/qbittorrent/qBittorrent/config/qBittorrent.conf')
rows={}
for line in p.read_text(encoding='utf-8').splitlines():
    if '=' in line:
        key, value=line.split('=',1)
        if key in ('WebUI\\Address','WebUI\\Port','WebUI\\CSRFProtection',
                   'WebUI\\HostHeaderValidation','WebUI\\LocalHostAuth'):
            rows[key]=value
print('qBittorrent pre-restart safe WebUI options: '+repr(rows))
PYQBIT

# Check integrity after the real Jellyfin process has activated the plugin,
# not just initial archive unpacking; preserve the plugin-runtime gate.
if ! docker exec "$name" /bin/media-stack-plugins verify; then
  echo 'Plugin integrity failed while Jellyfin was running' >&2
  exit 1
fi

# Stage an additional explicitly scoped plugin only for the restart leg.
# It must not boot if enabled without a library allowlist. On the next boot,
# the installer installs TheIntroDB before Jellyfin starts and the onboarding
# helper binds only the named TV Shows library by its actual Jellyfin ID.
docker exec "$name" python3 - <<'PYOPT'
import json
from pathlib import Path
p=Path('/data/options.json')
opts=json.loads(p.read_text())
assert opts.get('auto_configure') is True
opts['plugins'].append('theintrodb')
opts['intro_libraries']=['TV Shows']
p.write_text(json.dumps(opts))
p.chmod(0o600)
PYOPT
# A container restart must re-run provisioning; stale 'complete' is not enough.
before_status_mtime="$(docker exec "$name" python3 -c 'from pathlib import Path; print(Path("/data/status/provisioning.json").stat().st_mtime_ns)')"
before_seerr_digest="$(docker exec "$name" python3 -c 'import hashlib; from pathlib import Path; print(hashlib.sha256(Path("/data/internal/seerr.key").read_bytes()).hexdigest())')"
# Retain selected plugins and household profiles on the bind-mounted volume.
restart_used_path="restart"
restart_out=""
if ! restart_out=$(docker restart "$name" 2>&1); then
  if printf '%s\n' "$restart_out" | grep -q "rootless netns: kill network process: permission denied"; then
    echo "WARN: docker/podman restart failed with netns permission denied; using restart-equivalent (stop+rm+run) for host rootless limitation" >&2
    restart_used_path="stop_rm_run"
    docker stop "$name" >/dev/null 2>&1 || true
    docker rm -f "$name" >/dev/null 2>&1 || true
    docker run -d --name "$name" --network "$net" --ip 172.30.32.3 \
      --mount "type=bind,src=$root/data,dst=/data" \
      --mount "type=bind,src=$root/media,dst=/media/media-stack" \
      -p 127.0.0.1:18989:8989 -p 127.0.0.1:17878:7878 \
      -p 127.0.0.1:19696:9696 -p 127.0.0.1:18080:8080 \
      -p 127.0.0.1:15055:5055 -p 127.0.0.1:18099:8099 \
      "$image" >/dev/null
  else
    printf '%s\n' "$restart_out" >&2
    echo 'Container restart failed for a non-netns-permission reason' >&2
    exit 1
  fi
fi
echo "Restart path used: ${restart_used_path}" >&2
restart_ready=false
for attempt in $(seq 1 60); do
  if [[ "$(docker inspect -f '{{.State.Running}}' "$name")" != true ]]; then
    echo 'Media stack exited during plugin/profile restart validation' >&2
    diagnose_stopped_container
    exit 1
  fi
  if docker exec "$name" /bin/media-stack-plugins verify >/dev/null 2>&1 && \
    docker exec "$name" python3 -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8096/System/Info/Public", timeout=2)' >/dev/null 2>&1 && \
    docker exec "$name" python3 -c 'import json,sys; from pathlib import Path; p=Path("/data/status/provisioning.json"); assert p.stat().st_mtime_ns > int(sys.argv[1]) and json.loads(p.read_text())["status"] == "complete"' "$before_status_mtime" >/dev/null 2>&1; then
    restart_ready=true
    break
  fi
  sleep 2
done
if [[ "$restart_ready" != true ]]; then
  echo 'Media stack restart did not become ready within 120s' >&2
  diagnose_stopped_container
  exit 1
fi
docker exec "$name" /bin/media-stack-plugins verify >/dev/null
[[ "$(docker exec "$name" python3 -c 'import hashlib; from pathlib import Path; print(hashlib.sha256(Path("/data/internal/seerr.key").read_bytes()).hexdigest())')" == "$before_seerr_digest" ]] || {
  echo 'Seerr global key changed across restart' >&2; exit 1;
}
# A clean restart must preserve the *actual* HA-proxied qBittorrent WebUI
# without exposing its native backend or accepting a non-admin HA peer.
qbit_status="$(client -o /dev/null -w '%{http_code}'   "http://$name:8099/qbittorrent/api/v2/app/version")"
[[ "$qbit_status" == 200 ]] || {
  echo "qBittorrent ingress did not recover after restart: $qbit_status" >&2; exit 1;
}
qbit_nonadmin="$(HA_TEST_GROUPS=system-users client -o /dev/null -w '%{http_code}'   "http://$name:8099/qbittorrent/api/v2/app/version")"
[[ "$qbit_nonadmin" == 403 ]] || {
  echo "qBittorrent non-admin ingress bypass after restart: $qbit_nonadmin" >&2; exit 1;
}
qbit_direct="$(docker run --rm --network "$net" --ip 172.30.32.4 docker.io/curlimages/curl:8.16.0   --noproxy '*' -s -o /dev/null -w '%{http_code}' --max-time 3   "http://$name:8081/" || true)"
[[ "$qbit_direct" == 000 ]] || {
  echo "qBittorrent internal port exposed after restart: $qbit_direct" >&2; exit 1;
}
docker exec -i "$name" python3 - <<'PYRESTART'
from pathlib import Path
import stat
p=Path('/data/internal/seerr.key')
assert p.is_file() and not p.is_symlink()
assert stat.S_IMODE(p.stat().st_mode)==0o600
PYRESTART
# Confirm Jellyfin Enhanced remains unable to inject JavaScript after reboot.
docker exec "$name" /bin/media-stack-je-preboot   /data/jellyfin/plugins/configurations --verify --owner-uid 2105 --owner-gid 2100
echo 'Pinned plugins, profiles, sealed JE, secure qBittorrent ingress and private keys survive full restart'

# The newly selected intro segment provider must be loaded AND scoped.
docker exec "$name" python3 - <<'PYINTRO'
import json,urllib.request
from pathlib import Path
key = Path('/data/internal/jellyfin.admin-password').read_text().strip()
req=urllib.request.Request('http://127.0.0.1:8096/Users/AuthenticateByName',
    data=json.dumps({'Username':'admin','Pw':key}).encode(),
    headers={'Content-Type':'application/json'},method='POST')
with urllib.request.urlopen(req,timeout=8) as r:
    token=json.load(r)['AccessToken']
headers={'Authorization':'MediaBrowser Client="Media Stack CI", Device="Intro Check", DeviceId="intro-check", Version="1.0", Token="'+token+'"'}
req=urllib.request.Request('http://127.0.0.1:8096/Plugins',headers=headers)
with urllib.request.urlopen(req,timeout=8) as r:
    found=[p for p in json.load(r) if p.get('Name')=='TheIntroDB']
assert len(found)==1 and found[0].get('Status')=='Active'
req=urllib.request.Request('http://127.0.0.1:8096/Plugins/c9e41b95-63e4-45e2-9db6-b83df21ae5e7/Configuration',headers=headers)
with urllib.request.urlopen(req,timeout=8) as r:
    data=json.load(r)
assert data.get('EnableOnDemandFetch') is False
assert data.get('EnableAnonymousUsageReporting') is False
assert len(data.get('SelectedLibraryIds',''))>20
PYINTRO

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
  # The official pinned Playwright image supplies WebKit and its system libraries.
  # Reuse it instead of installing host apt dependencies on every CI run.
  # Host networking reaches only the local disposable HA mock on 127.0.0.1.
  docker run --rm --network host \
    --mount "type=bind,src=$PWD,dst=/workspace" --workdir /workspace \
    mcr.microsoft.com/playwright:v1.56.1-noble \
    node media_stack/sso/browser-smoke.mjs
fi
