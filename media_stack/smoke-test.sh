#!/usr/bin/env bash
set -euo pipefail

IMAGE_TAG="${IMAGE_TAG:-haos-media-stack:ci}"
test_dir="$(mktemp -d)"
name="media-stack-smoke-${RANDOM}"
cleanup() {
  docker logs --tail 140 "$name" 2>&1 | sed -E 's/(Password|ApiKey|Token|Secret)[=: ][^[:space:]]+/\1=[redacted]/Ig' || true
  docker rm -f "$name" >/dev/null 2>&1 || true
  rm -rf "$test_dir" 2>/dev/null || true
}
trap cleanup EXIT

mkdir -p "$test_dir/data" "$test_dir/media"
start() {
  docker run -d --name "$name" \
    --mount "type=bind,src=$test_dir/data,dst=/data" \
    --mount "type=bind,src=$test_dir/media,dst=/media/media-stack" \
    -p 127.0.0.1:18099:8099 \
    -p 127.0.0.1:18989:8989 \
    -p 127.0.0.1:17878:7878 \
    -p 127.0.0.1:19696:9696 \
    "$IMAGE_TAG"
}

check() {
  local ready=0
  for ((i = 1; i <= 120; i++)); do
    if curl -fsS --connect-timeout 1 --max-time 3 http://127.0.0.1:18099/healthz > "$test_dir/health.json" 2>/dev/null; then
      echo "All six services reachable after attempt $i"
      ready=1
      break
    fi
    if [[ "$(docker inspect -f '{{.State.Running}}' "$name")" != true ]]; then
      echo "Media stack container died during startup" >&2
      return 1
    fi
    sleep 2
  done
  [[ "$ready" == 1 ]] || { echo "Six services did not start within timeout" >&2; return 1; }
  python3 - "$test_dir/health.json" <<'PY'
import json
import sys
with open(sys.argv[1]) as fh:
    data = json.load(fh)
expected = {"Sonarr", "Radarr", "Prowlarr", "Jellyfin", "Seerr", "qBittorrent"}
assert set(data) == expected, data
assert all(data.values()), data
print("All six TCP services are listening")
PY

  local name_up port api key status bad
  for spec in "sonarr:18989:v3" "radarr:17878:v3" "prowlarr:19696:v1"; do
    IFS=: read -r name_up port api <<< "$spec"
    key="$(docker exec "$name" cat "/data/internal/$name_up.key")"
    [[ "${#key}" == 64 ]] || { echo "Invalid generated key length for $name_up" >&2; return 1; }
    status="$(curl --silent --max-time 6 -o /dev/null -w '%{http_code}' \
      -H "X-Api-Key: $key" "http://127.0.0.1:$port/api/$api/system/status")"
    [[ "$status" == 200 ]] || { echo "$name_up authorized HTTP status: $status" >&2; return 1; }
    bad="$(curl --silent --max-time 6 -o /dev/null -w '%{http_code}' \
      -H 'X-Api-Key: invalid' "http://127.0.0.1:$port/api/$api/system/status")"
    [[ "$bad" == 401 || "$bad" == 403 ]] || { echo "$name_up invalid-key HTTP status: $bad" >&2; return 1; }
    echo "$name_up API key access controlled"
  done
}

start
check
docker exec "$name" sh -ec '
  test -s /data/internal/sonarr.key
  test -s /data/internal/radarr.key
  test -s /data/internal/prowlarr.key
  test -s /data/internal/qbittorrent.password
  test -s /data/qbittorrent/qBittorrent/config/qBittorrent.conf
  test -d /media/media-stack/movies
  test -d /media/media-stack/tv
  test -d /media/media-stack/downloads
'
before="$(docker exec "$name" sha256sum /data/internal/sonarr.key /data/internal/radarr.key /data/internal/prowlarr.key)"
docker stop --time 25 "$name"
docker rm "$name"
start
check
after="$(docker exec "$name" sha256sum /data/internal/sonarr.key /data/internal/radarr.key /data/internal/prowlarr.key)"
[[ "$before" == "$after" ]] || { echo "API keys changed after recreation" >&2; exit 1; }
echo "Persistent identities preserved across full-container recreation"
