#!/usr/bin/env bash
set -euo pipefail
: "${IMAGE_TAG:?IMAGE_TAG must name the image built by CI}"

docker run --rm --entrypoint /bin/bash "$IMAGE_TAG" -euc '
  set -euo pipefail
  command -v git
  command -v gh
  command -v relay-shell
  command -v ha-lock
  command -v tmux
  command -v tunnel-client
  command -v uv
  command -v uvx
  command -v cc
  command -v c++
  command -v ld
  command -v make
  command -v patch
  command -v pkg-config
  command -v rg
  command -v fdfind
  command -v sqlite3
  printf "int main(void) { return 0; }\n" | cc -x c - -o /tmp/devshell-native-smoke
  /tmp/devshell-native-smoke

  # Native OpenSSL build dependencies: pkg-config discovery plus a
  # compile-and-link of a trivial program against OpenSSL headers and libs.
  pkg-config --exists openssl
  pkg-config --modversion openssl
  printf "#include <openssl/ssl.h>\nint main(void) { return (int) (OpenSSL_version_num() == 0); }\n" \
    | cc -x c - $(pkg-config --cflags --libs openssl) -o /tmp/devshell-openssl-smoke
  /tmp/devshell-openssl-smoke
  rm -f /tmp/devshell-openssl-smoke

  # No system/global Python or pip on ordinary PATH.
  for cmd in python python3 pip pip3; do
    if command -v "$cmd" >/dev/null 2>&1; then
      echo "unexpected system command present: $cmd" >&2
      exit 1
    fi
  done

  /opt/devshell/venv/bin/python --version
  /opt/devshell/venv/bin/python --version | grep -F "Python 3.14.10"
  /opt/devshell/venv/bin/python -c "import ssl; print(ssl.OPENSSL_VERSION); assert ssl.OPENSSL_VERSION.startswith(\"OpenSSL 3.5.10 \")"
  uv --version | grep -F "uv 0.13.13"
  uvx --version | grep -F "uvx 0.13.13"
  gh --version | grep -F "gh version 2.106.0"
  relay-shell --help >/dev/null
  /opt/devshell/venv/bin/python -c "import importlib.metadata as m; assert m.version(\"waitress\") == \"3.0.2\""
  /opt/devshell/venv/bin/python -c "import importlib.metadata as m; print(\"relay-shell\", m.version(\"relay-shell\"))"
  /opt/devshell/venv/bin/python -m py_compile /usr/local/bin/dev-shell-start.py /usr/local/bin/ha-lock /usr/local/bin/orch_web_runtime.py

  # Audit blocker: no global UV install/cache overrides leaked to shells.
  env | grep -E "^UV_PYTHON_INSTALL_DIR=|^UV_NO_CACHE=" && exit 1 || true
  bash -lc "env | grep -E \"^UV_PYTHON_INSTALL_DIR=|^UV_NO_CACHE=\" && exit 1 || true"
'

docker run --rm --entrypoint /bin/bash "$IMAGE_TAG" -euc '
  mkdir -p /tmp/relay-audit
  RELAY_SHELL_AUDIT_PATH=/tmp/relay-audit/audit.jsonl \
  RELAY_SHELL_TRANSPORT=http \
  RELAY_SHELL_HTTP_HOST=127.0.0.1 \
  RELAY_SHELL_HTTP_PORT=8098 \
  relay-shell --check-config
'

# Audit blocker: uid 10001 fresh HOME gets baked managed python discovery,
# no global UV env leak, and uv install does not target immutable image dir.
docker run --rm --network none --tmpfs /data:rw,exec,mode=755 --entrypoint /bin/bash "$IMAGE_TAG" -euc '
  set -euo pipefail
  cat > /tmp/setup.py <<PY
from pathlib import Path
import runpy
ns = runpy.run_path("/usr/local/bin/dev-shell-start.py")
ns["setup_folders"]()
pythons = list(Path("/data/home/.local/share/uv/python").glob("cpython-3.14.10-*"))
assert pythons, "baked managed python not seeded"
PY
  /opt/devshell/venv/bin/python /tmp/setup.py
  su -s /bin/bash devshell -c "set -eu; export HOME=/data/home; cd /data/home; uv python find 3.14.10 >/dev/null; echo FIND_OK"
  su -s /bin/bash devshell -c "set -eu; export HOME=/data/home; bash -lc \"uv python find 3.14.10 >/dev/null\"; echo LOGIN_FIND_OK"
  su -s /bin/bash devshell -c "set -eu; export HOME=/data/home; env | grep -E \"^UV_PYTHON_INSTALL_DIR=|^UV_NO_CACHE=\" && exit 1 || echo NO_LEAK"
  set +e
  out=$(su -s /bin/bash devshell -c "set -eu; export HOME=/data/home; cd /data/home; uv python install 3.13.11" 2>&1)
  rc=$?
  set -e
  echo "$out" | tail -20
  echo "EXIT:$rc"
  [ "$rc" -ne 0 ] || { echo "expected uv python install to fail offline" >&2; exit 1; }
  echo "$out" | grep -q "/opt/devshell/python" && exit 1 || true
  echo "$out" | grep -qi "permission denied.*\.temp\|failed to create .temp" && exit 1 || true
'

# Portable (non-HAOS) startup path reads --env-file variables when options.json is absent.
docker run --rm --entrypoint /bin/bash \
    -e CONTROL_PLANE_TUNNEL_ID=test-id \
    -e CONTROL_PLANE_API_KEY=test-key \
    "$IMAGE_TAG" -euc '
  /opt/devshell/venv/bin/python - <<PY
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
# Tunnel should not inherit image venv/devshell PATH injection unexpectedly;
# it keeps base PATH without user-local prepend logic from shell.
assert local_bin not in tunnel["PATH"].split(":")
print("Portable configuration, shell PATH, and secret isolation OK")
PY
'
