#!/usr/bin/env bash
# Run only on a Docker CI host with ffmpeg/ffprobe. Nothing touches live HAOS.
set -euo pipefail
cd "$(dirname "$0")/../../.."
for cmd in docker python3 sha256sum; do command -v "$cmd" >/dev/null || { echo "Missing $cmd" >&2; exit 2; }; done
root="$(mktemp -d)"
container="books-contract-$$"
tools_container="books-ffmpeg-tools-$$"
cleanup() {
  docker rm -f "$tools_container" >/dev/null 2>&1 || true
  docker rm -f "$container" >/dev/null 2>&1 || true
  rm -rf -- "$root"
}
trap cleanup EXIT
# Use content-addressed static FFmpeg/FFprobe binaries, not apt's mutable mirrors.
# Extract into CI temp storage; no privileged package installs or host mutation.
mkdir -p "$root/bin"
ffmpeg_image='mwader/static-ffmpeg:9.0.2-1@sha256:f5d100184884eb3e82b0eb14bb5ebf98da99826ac824989720297fb9ef21c822'
docker create --name "$tools_container" "$ffmpeg_image" >/dev/null
docker cp "$tools_container:/ffmpeg" "$root/bin/ffmpeg"
docker cp "$tools_container:/ffprobe" "$root/bin/ffprobe"
chmod 755 "$root/bin/ffmpeg" "$root/bin/ffprobe"
export PATH="$root/bin:$PATH"
python3 media_stack/experiments/books/fixture.py "$root/generated"
mkdir -p "$root/jellyfin" "$root/cache"
find "$root/generated/audiobooks" -type f -exec sha256sum '{}' + | sort > "$root/before.sha256"
image='ghcr.io/jellyfin/jellyfin:12.4.20261026-211555@sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771'
# Ensure generated cache/config files remain owned by the CI user for cleanup.
docker run -d --name "$container" --user "$(id -u):$(id -g)" \
  -p 127.0.0.1:18096:8096 \
  --mount "type=bind,src=$root/generated/audiobooks,dst=/media/media-stack/audiobooks,readonly" \
  --mount "type=bind,src=$root/jellyfin,dst=/config" \
  --mount "type=bind,src=$root/cache,dst=/cache" \
  "$image" >/dev/null
BOOKS_DISPOSABLE_CI=true BOOKS_TEST_ROOT="$root" python3 media_stack/experiments/books/integration.py || {
  docker logs --tail 70 "$container" 2>&1 | sed -E 's/([Tt]oken|[Pp]assword|[Ss]ecret)[=: ][^[:space:]]+/\1=[redacted]/g' >&2
  exit 1
}
# Prove playback state resides in the Jellyfin DB, not a transient API session.
docker restart --time 10 "$container" >/dev/null
BOOKS_DISPOSABLE_CI=true BOOKS_TEST_ROOT="$root" python3 media_stack/experiments/books/integration.py --check-restart
find "$root/generated/audiobooks" -type f -exec sha256sum '{}' + | sort > "$root/after.sha256"
diff -u "$root/before.sha256" "$root/after.sha256" || { echo 'Mounted fixture was modified' >&2; exit 1; }
echo 'Disposable Jellyfin BookPlayer contract and media immutability passed'
