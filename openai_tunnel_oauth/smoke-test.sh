#!/usr/bin/env bash
set -euo pipefail
: "${IMAGE_TAG:?IMAGE_TAG must reference the built image}"
docker run --rm --add-host homeassistant:127.0.0.1 \
  --entrypoint nginx "$IMAGE_TAG" -t
version="$(docker run --rm --entrypoint /usr/local/bin/tunnel-client \
  "$IMAGE_TAG" --version)"
case "$version" in *0.0.21*) ;; *) echo "Unexpected tunnel-client version: $version" >&2; exit 1 ;; esac
# OAuth experiment must not accidentally inherit the no-auth app's opt-out.
docker run --rm --entrypoint /bin/sh "$IMAGE_TAG" -ec \
  'test "$MCP_OAUTH_DISCOVERY" = auto'
