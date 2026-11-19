#!/usr/bin/env bash
# PINNED official Jellyfin 12.4 + source-patched Reco+ native smoke.
# All resources/ports are a disposable GitHub Actions fixture; not HAOS.
set -euo pipefail
image='jellyfin/jellyfin:12.4@sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771'
root="$(mktemp -d)"
name="media-experience-reco-$$"
cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  sudo rm -rf -- "$root" 2>/dev/null || true
}
trap cleanup EXIT
[[ "${RECO_PLUGIN_DLL:-}" == /* && -f "$RECO_PLUGIN_DLL" && ! -L "$RECO_PLUGIN_DLL" ]] || {
  echo 'Missing source-patched Reco+ plugin DLL' >&2; exit 1;
}
[[ "${RECO_ENGINE_DLL:-}" == /* && -f "$RECO_ENGINE_DLL" && ! -L "$RECO_ENGINE_DLL" ]] || {
  echo 'Missing exact Reco+ engine DLL' >&2; exit 1;
}
mkdir -p "$root/config/plugins/RecoPlus_1.0.42.0" "$root/cache" "$root/library"
# Only the separate history job needs actual movies. Reuse the tested tiny
# AVI fixture generator owned by profiles stream 2.2 from its pinned checkout.
if [[ "${RECO_HISTORY_TEST:-0}" == 1 ]]; then
  creator="${RECO_AVI_CREATOR:-}"
  [[ "$creator" == /* && -f "$creator" && ! -L "$creator" ]] || {
    echo 'Reco+ history CI requires the pinned 2.2 AVI generator' >&2; exit 1;
  }
  for i in 1 2 3 4 5 6 7 8; do
    python3 "$creator" "$root/library/Reco Fixture $i.avi"
  done
fi
# Install the exact deterministic ZIP exercised by the offline 2.6 runtime
# contract, not ad-hoc DLL copies mixed with a different upstream manifest.
artifact_dir="$(dirname -- "$RECO_PLUGIN_DLL")"
python3 - "$artifact_dir" "$root/config/plugins/RecoPlus_1.0.42.0" \
     "$RECO_PLUGIN_DLL" "$RECO_ENGINE_DLL" <<'PYARCHIVE'
import hashlib, json, sys
from pathlib import Path
from zipfile import ZipFile
sys.path.insert(0, 'media_stack/sso/experience')
from package_recoplus_server_only import (ARCHIVE, PLUGIN, ENGINE, GUID,
                                            VERSION, ABI, reviewed_assemblies)
artifact, destination, plugin, engine = map(Path,sys.argv[1:])
provenance = artifact / 'recoplus-server-only.provenance.json'
patch = Path('media_stack/sso/experience/patch_recoplus_server_only.py')
reviewed_plugin, reviewed_engine = reviewed_assemblies(plugin, engine, provenance, patch)
lock = json.loads((artifact / 'recoplus-server-only-plugin.lock.json').read_text())
assert len(lock['plugins']) == 1 and lock['server_abi'] == ABI
catalog = lock['plugins'][0]
assert (catalog['web_injection'] is False and catalog['guid'] == GUID and
        catalog['version'] == VERSION and catalog['slug'] == 'recoplus-server-only')
archive = artifact / ARCHIVE
assert archive.is_file() and not archive.is_symlink()
assert hashlib.sha256(archive.read_bytes()).hexdigest() == catalog['sha256']
with ZipFile(archive) as zipped:
    assert zipped.namelist() == ['meta.json', PLUGIN, ENGINE]
    assert zipped.read(PLUGIN) == reviewed_plugin
    assert zipped.read(ENGINE) == reviewed_engine
    meta = json.loads(zipped.read('meta.json'))
    assert (meta['guid'] == GUID and meta['version'] == VERSION and
            meta['targetAbi'] == ABI and meta['autoUpdate'] is False and
            meta['assemblies'] == [PLUGIN, ENGINE])
    for name in zipped.namelist():
        (destination / name).write_bytes(zipped.read(name))
print('Loaded exact pinned and SHA-verified Reco+ server-only review ZIP')
PYARCHIVE
docker pull "$image"
docker run -d --name "$name" --security-opt no-new-privileges \
  -p 127.0.0.1:18098:8096 \
  --mount "type=bind,src=$root/config,dst=/config" \
  --mount "type=bind,src=$root/cache,dst=/cache" \
  --mount "type=bind,src=$root/library,dst=/media-ci,readonly" "$image" >/dev/null
code=''
for i in $(seq 1 85); do
  if [[ "$(docker inspect -f '{{.State.Running}}' "$name")" != true ]]; then
    echo 'Reco+ synthetic Jellyfin container exited' >&2; docker logs --tail 55 "$name"; exit 1
  fi
  code="$(curl -s --noproxy '*' -o "$root/index.html" -w '%{http_code}' \
    --max-time 2 'http://127.0.0.1:18098/web/index.html' || true)"
  [[ "$code" == 200 ]] && break
  sleep 2
done
[[ "$code" == 200 ]] || { echo "Reco+ first Web request returned HTTP $code" >&2; exit 1; }
if grep -qi 'RecoPlus/client.js' "$root/index.html"; then
  echo 'Source-patched Reco+ injected browser JavaScript into initial Web response' >&2; exit 1
fi
if ! MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/ci_reco_native.py; then
  echo 'Pinned Reco+ plugin startup diagnostics:' >&2
  docker logs --tail 90 "$name" 2>&1 \
    | sed -E 's/(password|apiKey|Token)[":= ]+[^, }]+/\1=[redacted]/Ig' \
    | grep -Ei 'plugin|recoplus|reco\+|exception|error|compatib|assembly|startup' \
    | tail -40 >&2 || true
  exit 1
fi
# Startup compatibility checks may run after the first HTTP request. Assert
# the plugin never begins injecting client.js after startup, either.
curl -fsS --noproxy '*' --max-time 5 'http://127.0.0.1:18098/web/index.html' \
  -o "$root/after.html"
if grep -qi 'RecoPlus/client.js' "$root/after.html"; then
  echo 'Source-patched Reco+ began browser injection after native API startup' >&2; exit 1
fi
status="$(curl -sS --noproxy '*' --max-time 5 \
  -o /dev/null -w '%{http_code}' 'http://127.0.0.1:18098/RecoPlus/client.js')"
[[ "$status" == 404 ]] || { echo "Reco+ exposed anonymous client.js (HTTP $status)" >&2; exit 1; }
docker restart "$name" >/dev/null
for i in $(seq 1 60); do
  code="$(curl -s --noproxy '*' -o "$root/restart.html" -w '%{http_code}' \
    --max-time 2 'http://127.0.0.1:18098/web/index.html' || true)"
  [[ "$code" == 200 ]] && break
  sleep 2
done
[[ "$code" == 200 ]] || { echo 'Reco+ Jellyfin restart unavailable' >&2; exit 1; }
if grep -qi 'RecoPlus/client.js' "$root/restart.html"; then
  echo 'Reco+ re-enabled client injection on restart' >&2; exit 1
fi
echo 'Reco+ compiled server-only: native API, no JS at first boot, post-start and restart verified'
