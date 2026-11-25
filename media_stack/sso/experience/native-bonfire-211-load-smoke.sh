#!/usr/bin/env bash
# TEST ONLY: real Bonfire 2.1.1 DLL loading on Jellyfin 12.4.
# Rootless, cached image, isolated --network none pod; no users or host ports.
# Usage: native-bonfire-211-load-smoke.sh /path/to/official-Jellyfin.Profiles.zip
set -euo pipefail
if [[ $# != 1 || ! -f "$1" ]]; then
  echo "Usage: $0 /path/to/Jellyfin.Profiles.zip" >&2
  exit 2
fi
zip="$(realpath -- "$1")"
jellyfin='docker.io/jellyfin/jellyfin:12.4@sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771'
sha='77c72c047048a404f978127d55f51f69db8aeaa6ec2099ddd8a569f464ead6be'
[[ "$(podman info --format '{{.Host.Security.Rootless}}')" == true ]] || {
  echo 'REFUSED: rootless Podman required' >&2
  exit 1
}
podman image exists "$jellyfin" || {
  echo 'REFUSED: pinned Jellyfin OCI is not prestaged (no pull)' >&2
  exit 1
}
[[ "$(sha256sum "$zip" | cut -d ' ' -f 1)" == "$sha" ]] || {
  echo 'REFUSED: Bonfire ZIP SHA256 does not match published asset' >&2
  exit 1
}
tmp="$(mktemp -d /tmp/media171-bonfire-smoke.XXXXXX)"
pod="media171-bonfire-$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')"
server="$pod-jellyfin"
created=false
cleanup() {
  local rc=$?
  if [[ "$created" == true && "$rc" != 0 ]]; then
    echo 'Disposable Jellyfin startup diagnostics:' >&2
    podman logs "$server" 2>&1 | tail -30 >&2 || :
  fi
  if [[ "$created" == true ]]; then
    # Gracefully stop then remove only the test-owned pod. Retain the
    # pre-existing media-native-test pod and all cached OCI layers.
    podman pod stop --time 2 "$pod" >/dev/null 2>&1 || :
    podman pod rm "$pod" >/dev/null 2>&1 || :
  fi
  rm -rf -- "$tmp"
}
trap cleanup EXIT
python3 - "$zip" "$tmp" <<'PY'
import pathlib, sys, zipfile
source, dest = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
with zipfile.ZipFile(source) as archive:
    assert archive.namelist() == ['Jellyfin.Profiles.dll']
    assert archive.getinfo('Jellyfin.Profiles.dll').file_size == 5297152
    assert archive.testzip() is None
    (dest/'Jellyfin.Profiles.dll').write_bytes(archive.read('Jellyfin.Profiles.dll'))
PY
podman pod create --name "$pod" --network none >/dev/null
created=true
[[ "$(podman pod inspect "$pod" --format '{{json .InfraConfig.Networks}}')" == null ]]
[[ "$(podman pod inspect "$pod" --format '{{json .InfraConfig.PortBindings}}')" == '{}' ]]
podman create --name "$server" --pod "$pod" --pull never \
  --memory 1400m --cpus 1 --security-opt no-new-privileges \
  --cap-drop ALL "$jellyfin" >/dev/null
# A new Jellyfin installation prepares its plugin directory at first boot.
podman start "$server" >/dev/null
podman exec "$server" mkdir -p /config/plugins/Bonfire_2.1.1.0
podman cp "$tmp/Jellyfin.Profiles.dll" \
  "$server:/config/plugins/Bonfire_2.1.1.0/Jellyfin.Profiles.dll"
podman restart "$server" >/dev/null

status() {
  podman exec "$server" curl -sS --max-time 5 -o /dev/null \
    -w '%{http_code}' "http://127.0.0.1:8096$1" 2>/dev/null || :
}
ready=false
for _ in {1..60}; do
  if [[ "$(status /System/Info/Public)" == 200 &&
        "$(status /plugins/profiles/info)" == 200 ]]; then
    ready=true
    break
  fi
  sleep 1
done
[[ "$ready" == true ]] || { echo 'FAIL: plugin HTTP startup' >&2; exit 1; }
podman logs "$server" >"$tmp/jellyfin.log" 2>&1
grep -Fq 'Loaded plugin: Bonfire 2.1.1.0' "$tmp/jellyfin.log"
grep -Fq 'Bonfire 2.1.1 on Jellyfin 12.4.0.0' "$tmp/jellyfin.log"
podman exec "$server" cat /config/plugins/Bonfire_2.1.1.0/meta.json |
  python3 -c 'import json,sys;d=json.load(sys.stdin);assert (d["name"],d["version"],d["targetAbi"],d["status"])==("Bonfire","2.1.1.0","12.4.0.0","Active")'
podman exec "$server" curl -fsS --max-time 5 \
    http://127.0.0.1:8096/plugins/profiles/info |
  python3 -c 'import json,sys;d=json.load(sys.stdin);assert (d["Name"],d["Version"],d["ApiVersion"],d["Disabled"])==("Bonfire","2.1.1",2,True);assert d["Features"]["RequireMainPin"] is True'
expect() {
  local want="$1" path="$2" got
  got="$(status "$path")"
  if [[ "$got" != "$want" ]]; then
    echo "FAIL: $path expected $want got $got" >&2
    exit 1
  fi
  printf 'PASS %s %s\n' "$want" "$path"
}
expect 200 /System/Info/Public
expect 200 /plugins/profiles/info
expect 200 /plugins/profiles/profiles.js
expect 401 /plugins/profiles/startup
expect 401 /plugins/profiles/list
expect 401 /plugins/profiles/accounts/links
expect 401 /plugins/profiles/bonfire/status
echo 'PASS: Bonfire 2.1.1 runtime bootstraps on Jellyfin 12.4 (7 HTTP checks).'
echo 'LIMIT: Bonfire off by default, no real users, links, HLS or authenticated WebSocket tested.'
