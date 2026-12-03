#!/usr/bin/env bash
# Stage and verify pinned Jellyfin + Apps2Samsung CLI artifacts without contacting any TV.
# Deliberately contains NO discovery, SDB, installation, authentication or Samsung API call.
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || "$1" = -* || ( $# -eq 2 && "$2" != "--offline" ) ]]; then
  echo "Usage: bash $0 /path/to/private/staging-directory [--offline]" >&2
  exit 2
fi
umask 077
OFFLINE=0
if [[ "${2:-}" == "--offline" ]]; then OFFLINE=1; fi
for cmd in python3 sha256sum; do
  command -v "$cmd" >/dev/null || { echo "Missing required tool: $cmd" >&2; exit 2; }
done
DEST=$1
if [[ -L "$DEST" ]]; then
  echo "Refusing symlink destination: $DEST" >&2
  exit 1
fi
mkdir -p -- "$DEST"
DEST=$(cd -- "$DEST" && pwd)

# Immutable GitHub release tags are presumed stable, but hashes below are mandatory.
APP_REPO=Apps2Samsung/Apps2Samsung
APP_TAG=v3.3.1
APP_ARCHIVE=Apps2Samsung.Cli-v3.3.1-linux-x64.tar.gz
APP_SHA256=385cffe090e76ae956160fc20bef339608e7564dd404e793b4f95616ae448375
WGT_REPO=jeppevinkel/jellyfin-tizen-builds
WGT_TAG=2026-11-19-0320
WGT_FILE=Jellyfin-12.z.wgt
WGT_SHA256=9ea4960ca90b525e346c502b8cf4ee434d13cef29188249baefef08a36572386

# Skip re-downloads only if an existing file exactly matches its expected hash.
fetch_verified() {
  local repo=$1 tag=$2 name=$3 digest=$4
  if [[ -L "$DEST/$name" ]]; then
    echo "Refusing symlink artifact: $DEST/$name" >&2
    exit 1
  fi
  if [[ -e "$DEST/$name" ]]; then
    if printf '%s  %s\n' "$digest" "$DEST/$name" | sha256sum --check --status; then
      printf 'Cached and verified: %s\n' "$name"
      return
    fi
    echo "Refusing to replace an existing file with unexpected content: $DEST/$name" >&2
    exit 1
  fi
  if [[ "$OFFLINE" == "1" ]]; then
    echo "Offline mode: required verified artifact not cached: $name" >&2
    exit 1
  fi
  command -v gh >/dev/null || { echo "Missing gh for first download: $name" >&2; exit 2; }
  gh release download "$tag" --repo "$repo" --pattern "$name" --dir "$DEST"
  printf '%s  %s\n' "$digest" "$DEST/$name" | sha256sum --check
}

fetch_verified "$APP_REPO" "$APP_TAG" "$APP_ARCHIVE" "$APP_SHA256"
fetch_verified "$WGT_REPO" "$WGT_TAG" "$WGT_FILE" "$WGT_SHA256"
python3 "$(dirname "$0")/inspect_wgt.py" "$DEST/$WGT_FILE" --target-tizen 6.0
if [[ -n "${UPSTREAM_TIZEN_DIR:-}" ]]; then
  python3 "$(dirname "$0")/audit_wgt.py" "$DEST/$WGT_FILE" --upstream-tizen-dir "$UPSTREAM_TIZEN_DIR"
else
  python3 "$(dirname "$0")/audit_wgt.py" "$DEST/$WGT_FILE"
fi

# Do not extract or execute the installer automatically: code provenance must be reviewed
# and user consent to TV access is required before an install phase.
printf '\nOffline staging complete. NO TV contacted or changed.\n'
printf 'Installer archive: %s/%s\nJellyfin WGT: %s/%s\n' "$DEST" "$APP_ARCHIVE" "$DEST" "$WGT_FILE"
