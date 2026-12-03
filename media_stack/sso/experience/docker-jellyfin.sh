#!/usr/bin/env bash
# Real JE binary load/restart smoke on an immutable Jellyfin 12.4 container.
# CI-only throwaway state; no HAOS port, persistence mount or production access.
set -euo pipefail
# Retired standalone 3.0 CI launcher invokes obsolete zero-rights import,
# Docker pulls and GitHub downloads. Refuse BEFORE mktemp, Docker or curl.
# Only a separately reviewed 3.1 role-176 non-GitHub acceptance runner may
# replace it; never run this historical command on DawnHA/HAOS.
echo 'RETIRED: legacy media 3.0 Docker/Seerr test runner; no GitHub or legacy auto-import' >&2
exit 2
image='jellyfin/jellyfin:12.4@sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771'
asset='Jellyfin.Plugin.JellyfinEnhanced_12.0.0.zip'
sha='2598d53fef00aa5c234c602cf0ee99ad216b83058d0d8e1d6531405479b9db2c'
root="$(mktemp -d)"
name="media-experience-ci-$$"
sidecar="media-experience-seerr-$$"
real_seerr="media-experience-real-seerr-$$"
control="media-experience-injection-control-$$"
seerr_vol="media-experience-config-$$"
cleanup() {
  docker rm -f "$control" >/dev/null 2>&1 || true
  docker rm -f "$real_seerr" >/dev/null 2>&1 || true
  docker rm -f "$sidecar" >/dev/null 2>&1 || true
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$seerr_vol" >/dev/null 2>&1 || true
  sudo rm -rf -- "$root" 2>/dev/null || true
}
trap cleanup EXIT
mkdir -p "$root/config/plugins/JellyfinEnhanced_12.16.0.0" "$root/config/plugins/configurations" "$root/cache" "$root/upstream"
curl --fail --location --silent --show-error --retry 3 \
  "https://github.com/n00bcodr/Jellyfin-Enhanced/releases/download/12.16.0.0/$asset" \
  -o "$root/$asset"
printf '%s  %s\n' "$sha" "$root/$asset" | sha256sum --check
python3 - "$root/$asset" "$root/upstream" <<'PY'
from pathlib import Path
from zipfile import ZipFile
import sys
with ZipFile(sys.argv[1]) as z:
    names = z.namelist()
    assert names == ['Jellyfin.Plugin.JellyfinEnhanced.dll'], names
    out = Path(sys.argv[2]) / names[0]
    out.write_bytes(z.read(names[0]))
PY

# The official binary is unsafe: only a patched server-only assembly may
# serve our real test instance. The official DLL remains a positive control.
[[ -f "${JE_SERVER_ONLY_DLL:-}" && ! -L "${JE_SERVER_ONLY_DLL:-}" ]] || {
  echo 'Refusing to run unpatched Jellyfin Enhanced as server-only' >&2
  exit 1
}
# CI artifacts must carry a matching DLL digest, plus source/patch provenance.
artifact_dir="$(dirname -- "$JE_SERVER_ONLY_DLL")"
[[ -f "$artifact_dir/server-only.sha256" && -f "$artifact_dir/server-only.provenance.json" ]] || {
  echo 'Server-only binary missing reviewable hash/provenance' >&2
  exit 1
}
(cd "$artifact_dir" && sha256sum -c server-only.sha256)
python3 - "$artifact_dir/server-only.provenance.json" "$JE_SERVER_ONLY_DLL" <<'PYPROOF'
import hashlib, json, sys
from pathlib import Path
provenance=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
actual=hashlib.sha256(Path(sys.argv[2]).read_bytes()).hexdigest()
assert provenance.get('variant') == 'media-stack-server-only-ci-not-production'
assert provenance.get('upstream_commit') == '321701aeb2f27eee5d9514a8ec8ce87b90074247'
assert provenance.get('assembly_sha256') == actual
patch=Path('media_stack/sso/experience/patch_je_server_only.py')
assert provenance.get('source_patch_sha256') == hashlib.sha256(patch.read_bytes()).hexdigest()
PYPROOF
# Exercise the *installable ZIP*, not an ad-hoc DLL copy. The offline runtime
# contract separately exercises 2.6's exact installer from a pinned checkout.
python3 - "$artifact_dir/jellyfin-enhanced-server-only-12.16.0.0.zip" \
    "$artifact_dir/server-only-plugin.lock.json" \
    "$root/config/plugins/JellyfinEnhanced_12.16.0.0" \
    "$JE_SERVER_ONLY_DLL" <<'PYPACK'
import hashlib, json, sys
from pathlib import Path
from zipfile import ZipFile
source, lockfile, dest, dll = map(Path, sys.argv[1:])
lock=json.loads(lockfile.read_text())['plugins']
assert len(lock) == 1 and lock[0]['web_injection'] is False
assert lock[0]['sha256'] == hashlib.sha256(source.read_bytes()).hexdigest()
with ZipFile(source) as archive:
    assert archive.namelist() == ['meta.json', dll.name]
    assert archive.read(dll.name) == dll.read_bytes()
    for item in archive.namelist():
        (dest / item).write_bytes(archive.read(item))
meta=json.loads((dest/'meta.json').read_text())
assert meta['guid'] == 'f69e946a-4b3c-4e9a-8f0a-8d7c1b2c4d9b'
assert meta['autoUpdate'] is False
PYPACK

# Seed a fail-closed JE XML configuration BEFORE the very first Jellyfin
# process starts, and assert its presence. A post-start API update leaves an
# unsafe first-request script injection window on HA's shared origin.
MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/preboot.py \
  "$root/config/plugins/configurations" --apply-disposable --verify

docker pull "$image"
docker run --detach --name "$name" \
  -p 127.0.0.1:18096:8096 \
  -p 127.0.0.1:15055:5055 \
  --mount "type=bind,src=$root/config,dst=/config" \
  --mount "type=bind,src=$root/cache,dst=/cache" \
  --security-opt no-new-privileges \
  "$image" >/dev/null

# The first request we send to Jellyfin Web must not contain the JE script.
# Run this BEFORE provisioning any admin token or setting JE via REST.
verify_first_web() {
  local code=''
  for attempt in $(seq 1 75); do
    code="$(curl --noproxy '*' -s -o "$root/initial-web.html" -w '%{http_code}' \
      --max-time 3 http://127.0.0.1:18096/web/index.html || true)"
    if [[ "$code" == 200 ]]; then break; fi
    sleep 2
  done
  [[ "$code" == 200 ]] || { echo "Initial Jellyfin web response HTTP $code" >&2; return 1; }
  if grep -qi '/JellyfinEnhanced/script' "$root/initial-web.html"; then
    echo 'JE injected scripts on first response; preboot seal FAILED' >&2
    return 1
  fi
  # This catches a changed plugin XML path, malformed file fallback, or a
  # future plugin that enables the injection middleware despite configuration.
  MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/preboot.py \
    "$root/config/plugins/configurations" --verify
  echo 'First Jellyfin Web response had NO Jellyfin Enhanced injected script'
}
verify_first_web

verify() {
  local code=''
  for attempt in $(seq 1 75); do
    if ! docker inspect -f '{{.State.Running}}' "$name" | grep -qx true; then
      echo 'Jellyfin exited unexpectedly' >&2
      docker logs "$name" 2>&1 | tail -85
      return 1
    fi
    code="$(curl --noproxy '*' -s -o "$root/public-config.json" \
      -w '%{http_code}' --max-time 3 \
      http://127.0.0.1:18096/JellyfinEnhanced/public-config || true)"
    if [[ "$code" == 200 ]]; then
      python3 - "$root/public-config.json" <<'PY'
import json,sys
with open(sys.argv[1],encoding='utf-8') as f:
  data=json.load(f)
assert isinstance(data,dict), 'Plugin public-config was not JSON'
# Do not print any supplied config (includes URLs; private keys must never be present).
PY
      return 0
    fi
    sleep 2
  done
  echo "JE 12 did not expose public-config on Jellyfin 12.4 (HTTP $code)" >&2
  docker logs "$name" 2>&1 | tail -90
  return 1
}
verify
echo 'JE 12.16 actual binary loaded into official Jellyfin 12.4; endpoint returned JSON'
# Native Jellyfin still loads after a clean restart. Keep the directory intact.
docker restart "$name" >/dev/null
verify
echo 'JE actual binary survived Jellyfin restart in throwaway persistent config'
# Host is CI-only; report resource point-in-time, not a claimed production benchmark.
docker stats --no-stream --format 'CPU={{.CPUPerc}} MEM={{.MemUsage}}' "$name"

# Full contract across actual JE .NET plugin, Jellyfin 12.4 authentication
# and a strict synthetic Seerr API. No real media/Seerr credentials used.
MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/ci_real_api.py "$root"
docker pull python:3.12-alpine
# Simulate the Nix services exactly: Jellyfin UID 2105 can read the sealed
# XML, while another media-group service UID 2106 cannot. This is critical:
# the XML eventually stores a SECOND copy of Seerr's admin API key.
uid_dir="$root/uid-seal"
mkdir -p "$uid_dir"
sudo env MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/preboot.py \
  "$uid_dir" --apply-disposable --verify --owner-uid 2105 --owner-gid 2100
if ! docker run --rm --user 2105:2100 \
    --security-opt no-new-privileges \
    --mount "type=bind,src=$uid_dir,dst=/seal,readonly" \
    python:3.12-alpine python3 -c \
    'open("/seal/Jellyfin.Plugin.JellyfinEnhanced.xml", "rb").read()' >/dev/null; then
  echo 'Sealed config unreadable to Jellyfin UID 2105' >&2
  exit 1
fi
if docker run --rm --user 2106:2100 \
    --security-opt no-new-privileges \
    --mount "type=bind,src=$uid_dir,dst=/seal,readonly" \
    python:3.12-alpine python3 -c \
    'open("/seal/Jellyfin.Plugin.JellyfinEnhanced.xml", "rb").read()' >/dev/null 2>&1; then
  echo 'Sealed config unexpectedly readable by Seerr UID 2106/media group' >&2
  exit 1
fi
echo 'Jellyfin dedicated UID can read JE XML; other media service UIDs cannot'
docker run -d --name "$sidecar" --network "container:$name" \
  --security-opt no-new-privileges \
  --mount "type=bind,src=$root/fixture.json,dst=/tmp/media-experience-ci/fixture.json,readonly" \
  --mount "type=bind,src=$PWD/media_stack/sso/experience/mock_seerr.py,dst=/tmp/mock_seerr.py,readonly" \
  python:3.12-alpine python3 -u /tmp/mock_seerr.py >/dev/null
# Sidecar gets the existing media container's network namespace, so the
# Jellyfin plugin sees Seerr at loopback:5056 without any extra open ports.
for i in $(seq 1 30); do
  [[ "$(docker inspect -f '{{.State.Running}}' "$sidecar")" == true ]] || {
    docker logs "$sidecar" | tail -40; exit 1;
  }
  if docker exec "$sidecar" python3 -c \
    'import socket; s=socket.create_connection(("127.0.0.1",5056),2); s.close()' 2>/dev/null; then
    break
  fi
  sleep 1
done
MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/probe.py \
  --jellyfin-url http://127.0.0.1:18096 \
  --allowed-token-file "$root/ci-allowed-token" \
  --denied-token-file "$root/ci-denied-token"
echo 'JE 12 + native Jellyfin 12.4 authentication + Seerr synthetic permissions/request/state: passed'

# Avoid JE's 10-minute positive-response cache. The probe uses a unique
# search and verifies a 5xx while unrelated native library reads still work.
docker rm -f "$sidecar" >/dev/null
MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/probe.py \
  --mode outage --jellyfin-url http://127.0.0.1:18096 \
  --allowed-token-file "$root/ci-allowed-token" \
  --denied-token-file "$root/ci-denied-token"
echo 'JE Seerr outage: structured failure and continued native Jellyfin library access passed'

# Real Seerr 3.5.2 (2026-11-12 security release), not a mock. A dedicated
# Docker volume and Jellyfin network namespace permit only private loopback
# communication. No HAOS or production ports, credentials or directories.
seerr_image='seerr/seerr:v3.5.2@sha256:aadee014b40e28cf9aa4928bc9d1183a6eb08f8c44d543cddc9efdcb16549be2'
docker pull "$seerr_image"
docker volume create "$seerr_vol" >/dev/null
docker run -d --name "$real_seerr" --network "container:$name" \
  --security-opt no-new-privileges \
  --mount "type=volume,src=$seerr_vol,dst=/app/config" \
  -e CONFIG_DIRECTORY=/app/config \
  "$seerr_image" >/dev/null
for i in $(seq 1 120); do
  if ! docker inspect -f '{{.State.Running}}' "$real_seerr" | grep -qx true; then
    echo 'Real Seerr 3.5.2 stopped unexpectedly' >&2
    docker logs --tail 50 "$real_seerr" 2>&1 | sed -E 's/(apiKey|password|Token)[":= ]+[^, }]+/\1=[redacted]/Ig'
    exit 1
  fi
  code="$(curl --noproxy '*' -sS -o /dev/null -w '%{http_code}' --max-time 2 \
    'http://127.0.0.1:15055/api/v1/settings/public' || true)"
  [[ "$code" == 200 ]] && break
  sleep 1
done
[[ "$code" == 200 ]] || { echo "Real Seerr never became ready: HTTP $code" >&2; exit 1; }
# Diagnose namespace reachability before attributing a 404/502 to Jellyfin API
# compatibility. Does not make authenticated requests or log credentials.
docker exec "$real_seerr" node -e '
const url="http://127.0.0.1:8096/System/Info/Public";
fetch(url).then(r=>{console.log("Real Seerr container -> Jellyfin public API: HTTP",r.status);if(r.status!==200)process.exitCode=1})
.catch(()=>{console.error("Seerr cannot contact Jellyfin public endpoint");process.exitCode=1});'
# Household native security acceptance remains intentionally blocked until
# two trusted independently logged-in users each have Seerr connect.sid
# cookies in sealed disposable 0600 files. Never substitute a global admin
# key and X-Api-User for actual user sessions or import arbitrary accounts.
if ! MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/real_seerr.py "$root"; then
  echo 'Seerr NOT ACCEPTED: verified household rights AND two independently provisioned private user connect.sid cookies required' >&2
  echo 'Real Seerr first-run diagnostics (redacted; no auth cookies in request log)' >&2
  docker logs --tail 90 "$real_seerr" 2>&1 \
    | sed -E 's/(password|apiKey|Token)[":= ]+[^, }]+/\1=[redacted]/Ig' \
    | grep -Ei 'auth|error|jellyfin|status|invalid|failed|not found' | tail -40 || true
  exit 1
fi
echo 'Official Seerr 3.5.2 E2E contract passed'

# Real Seerr outage must be isolated from Jellyfin browsing; the probe makes
# an uncached unique search and refuses to treat stale cached success as proof.
docker rm -f "$real_seerr" >/dev/null
MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/probe.py \
  --mode outage --jellyfin-url http://127.0.0.1:18096 \
  --allowed-token-file "$root/ci-allowed-token" \
  --denied-token-file "$root/ci-denied-token"
echo 'Real Seerr outage left Jellyfin library reachable and returned unavailable'

# Positive control: the OFFICIAL upstream binary, even WITH identical sealed
# preboot XML, invokes its legacy on-disk fallback from the scheduled startup
# task when DisableScriptInjectionMiddleware=true. This is the unsafe behavior
# a source-patched server-only artifact MUST eliminate. No credentials/origin.
mkdir -p "$root/unsealed/plugins/JellyfinEnhanced_12.16.0.0" "$root/unsealed/plugins/configurations" "$root/unsealed-cache"
MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/preboot.py \
  "$root/unsealed/plugins/configurations" --apply-disposable --verify
cp "$root/upstream/Jellyfin.Plugin.JellyfinEnhanced.dll" \
   "$root/unsealed/plugins/JellyfinEnhanced_12.16.0.0/"
docker run -d --name "$control" \
  -p 127.0.0.1:18097:8096 \
  --mount "type=bind,src=$root/unsealed,dst=/config" \
  --mount "type=bind,src=$root/unsealed-cache,dst=/cache" \
  --security-opt no-new-privileges "$image" >/dev/null
code=''
found=''
for attempt in $(seq 1 90); do
  code="$(curl --noproxy '*' -s -o "$root/unsealed-web.html" -w '%{http_code}' \
    --max-time 2 http://127.0.0.1:18097/web/index.html || true)"
  if [[ "$code" == 200 ]] && grep -qi '/JellyfinEnhanced/script' "$root/unsealed-web.html"; then
    found=1
    break
  fi
  sleep 2
done
if [[ "$found" != 1 ]]; then
  echo "Unpatched JE control did not inject even after startup task: HTTP $code" >&2
  exit 1
fi
echo 'Positive control proved OFFICIAL JE injects after startup despite sealed config'
