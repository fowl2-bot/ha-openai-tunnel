#!/usr/bin/env bash
set -euo pipefail
: "${IMAGE_TAG:?IMAGE_TAG must name the image built by CI}"

docker run --rm --entrypoint /bin/bash "$IMAGE_TAG" -euc '
  command -v git
  command -v gh
  command -v relay-shell
  command -v tunnel-client
  git --version
  gh --version
  relay-shell --help >/dev/null
  python -m py_compile /usr/local/bin/dev-shell-start.py
'

docker run --rm --entrypoint /bin/bash "$IMAGE_TAG" -euc '
  mkdir -p /tmp/relay-audit
  RELAY_SHELL_AUDIT_PATH=/tmp/relay-audit/audit.jsonl \
  RELAY_SHELL_TRANSPORT=http \
  RELAY_SHELL_HTTP_HOST=127.0.0.1 \
  RELAY_SHELL_HTTP_PORT=8098 \
  relay-shell --check-config
'
