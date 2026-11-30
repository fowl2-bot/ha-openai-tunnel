#!/usr/bin/env bash
set -euo pipefail
: "${IMAGE_TAG:?IMAGE_TAG must name the image built by CI}"

docker run --rm --entrypoint /bin/bash "$IMAGE_TAG" -euc '
  command -v git
  command -v gh
  command -v relay-shell
  command -v ha-lock
  command -v tmux
  command -v tunnel-client
  command -v cc
  command -v c++
  command -v ld
  command -v make
  command -v patch
  command -v pkg-config
  printf "int main(void) { return 0; }\n" | cc -x c - -o /tmp/devshell-native-smoke
  /tmp/devshell-native-smoke
  git --version
  gh --version
  gh --version | grep -F "gh version 2.104.0"
  relay-shell --help >/dev/null
  python -m py_compile /usr/local/bin/dev-shell-start.py /usr/local/bin/ha-lock /usr/local/bin/backup_hook.py
'

docker run --rm --entrypoint /bin/bash "$IMAGE_TAG" -euc '
  mkdir -p /tmp/relay-audit
  RELAY_SHELL_AUDIT_PATH=/tmp/relay-audit/audit.jsonl \
  RELAY_SHELL_TRANSPORT=http \
  RELAY_SHELL_HTTP_HOST=127.0.0.1 \
  RELAY_SHELL_HTTP_PORT=8098 \
  relay-shell --check-config
'

# Portable (non-HAOS) startup path reads --env-file variables when options.json is absent.
docker run --rm --entrypoint /bin/bash \
    -e CONTROL_PLANE_TUNNEL_ID=test-id \
    -e CONTROL_PLANE_API_KEY=test-key \
    "$IMAGE_TAG" -euc '
  python - <<PY
import os, runpy
ns = runpy.run_path("/usr/local/bin/dev-shell-start.py")
options = ns["read_options"]()
assert options["CONTROL_PLANE_TUNNEL_ID"] == "test-id"
assert options["CONTROL_PLANE_API_KEY"] == "test-key"
shell, tunnel = ns["environments"](options)
assert "CONTROL_PLANE_API_KEY" not in shell
assert tunnel["CONTROL_PLANE_API_KEY"] == "test-key"
assert tunnel["HOME"] == "/data/tunnel-home"
assert "CONTROL_PLANE_TUNNEL_ID" not in shell
local_bin = "/data/home/.local/bin"
assert shell["PATH"].split(":")[0] == local_bin
assert shell["PATH"].split(":").count(local_bin) == 1
assert tunnel["PATH"] == os.environ.get("PATH", "")
print("Portable configuration, shell PATH, and secret isolation OK")
PY
'
