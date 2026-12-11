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
  command -v cron
  command -v flock
  command -v awk
  test -x /usr/sbin/cron
  test -x /usr/local/bin/cron-job-run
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
  uv --version | grep -F "uv 0.13.14"
  uvx --version | grep -F "uvx 0.13.14"
  gh --version | grep -F "gh version 2.107.0"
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

# Scheduled jobs (native cron, 0.1.14): scheduled execution, sanitized job
# environment, permissions, failure isolation, restart survival, and clean
# shutdown — all against the real launcher inside the built image.
cron_data=$(mktemp -d)
cron_cid=$(docker run -d --entrypoint /opt/devshell/venv/bin/python \
    -e CONTROL_PLANE_TUNNEL_ID=test-id \
    -e CONTROL_PLANE_API_KEY=SECRET-API-MARKER-649 \
    -e SUPERVISOR_TOKEN=SECRET-SUPERVISOR-MARKER-649 \
    -e GH_TOKEN=SECRET-GH-MARKER-649 \
    -e CRON_AUTOSTART=true \
    -v "$cron_data":/data \
    "$IMAGE_TAG" /usr/local/bin/dev-shell-start.py)
cron_cleanup() {
  docker rm -f "$cron_cid" >/dev/null 2>&1 || true
  # Rootless podman maps container-root files to subuids; best effort only.
  rm -rf "$cron_data" 2>/dev/null || true
}
trap cron_cleanup EXIT

for _ in $(seq 1 60); do
  if docker exec "$cron_cid" pgrep -x cron >/dev/null 2>&1; then break; fi
  sleep 1
done
docker exec "$cron_cid" pgrep -x cron

# An explicitly configured persistent job executes as devshell with a
# sanitized environment: no Supervisor token, no tunnel or gh credentials.
# A minute-granularity job proves real scheduling (Debian cron runs @reboot
# only on the first cron start after a system boot, so it is not used here).
docker exec "$cron_cid" /usr/sbin/gosu devshell sh -c \
  'printf "%s\n" "# cron-name: env-probe" "* * * * * env" >> /data/cron/jobs.crontab'
for _ in $(seq 1 75); do
  if docker exec "$cron_cid" grep -q "exit 0" /data/cron/log/env-probe.log 2>/dev/null; then break; fi
  sleep 1
done
docker exec "$cron_cid" cat /data/cron/log/env-probe.log
docker exec "$cron_cid" grep -q "exit 0" /data/cron/log/env-probe.log
for marker in SECRET-API-MARKER-649 SECRET-SUPERVISOR-MARKER-649 SECRET-GH-MARKER-649; do
  if docker exec "$cron_cid" grep -q "$marker" /data/cron/log/env-probe.log; then
    echo "secret marker leaked into cron job environment: $marker" >&2
    exit 1
  fi
done
docker exec "$cron_cid" grep -q "LOGNAME=devshell" /data/cron/log/env-probe.log
docker exec "$cron_cid" grep -q "PATH=/opt/devshell/bin:" /data/cron/log/env-probe.log

# % in a command is escaped in the installed spool crontab (cron(5) treats
# an unescaped % as a newline/stdin separator).
docker exec "$cron_cid" /usr/sbin/gosu devshell sh -c \
  'printf "%s\n" "# cron-name: pct-probe" "* * * * * date +%s" >> /data/cron/jobs.crontab'
for _ in $(seq 1 10); do
  if docker exec "$cron_cid" sh -c 'crontab -u devshell -l | grep -q "cron-job-run .pct-probe."' 2>/dev/null; then break; fi
  sleep 1
done
docker exec "$cron_cid" crontab -u devshell -l | grep "cron-job-run 'pct-probe'" | grep -q "date +%\\\\s"

# The per-run log bound is effective inside the image: a 1 MiB chatty run
# against the default 256 KiB cap stays within it, is announced, and still
# records the exit status.
docker exec "$cron_cid" /usr/sbin/gosu devshell /usr/local/bin/cron-job-run \
  bound-probe /bin/sh -c 'dd if=/dev/zero bs=1024 count=1024 2>/dev/null'
docker exec "$cron_cid" sh -c '[ "$(wc -c < /data/cron/log/bound-probe.log)" -le 262144 ]'
docker exec "$cron_cid" grep -q "output truncated" /data/cron/log/bound-probe.log
docker exec "$cron_cid" grep -q "] exit 0" /data/cron/log/bound-probe.log

# Permissions: root-owned managed tree, devshell-writable jobs file, and a
# mode 600 crontab group crontab in the spool.
docker exec "$cron_cid" stat -c "%a %U %G" /data/cron | grep -q "^755 root root"
docker exec "$cron_cid" stat -c "%a %U %G" /data/cron/jobs.crontab | grep -q "^644 devshell devshell"
docker exec "$cron_cid" stat -c "%a %U %G" /data/cron/locks | grep -q "^755 devshell devshell"
docker exec "$cron_cid" stat -c "%a %U %G" /var/spool/cron/crontabs/devshell | grep -qE "^600 devshell crontab"
docker exec "$cron_cid" crontab -u devshell -l | grep -q "cron-job-run 'env-probe'"
if docker exec "$cron_cid" crontab -u devshell -l | grep -q "SECRET"; then
  echo "secret marker leaked into installed crontab" >&2
  exit 1
fi

# Isolated cron failure must not take down the relay; supervisor restarts cron.
docker exec "$cron_cid" pkill -x cron
docker exec "$cron_cid" bash -c 'exec 3<>/dev/tcp/127.0.0.1/8098'
for _ in $(seq 1 30); do
  if docker exec "$cron_cid" pgrep -x cron >/dev/null 2>&1; then break; fi
  sleep 1
done
docker exec "$cron_cid" pgrep -x cron

# Clean shutdown on app stop, and jobs survive an app restart: the minute
# job must run again (count grows past the pre-stop baseline).
runs_before=$(docker exec "$cron_cid" grep -c "start" /data/cron/log/env-probe.log || true)
docker stop -t 20 "$cron_cid" >/dev/null
if [ "$(docker inspect -f '{{.State.ExitCode}}' "$cron_cid")" != "0" ]; then
  echo "launcher did not exit cleanly on SIGTERM" >&2
  exit 1
fi
docker start "$cron_cid" >/dev/null
for _ in $(seq 1 60); do
  if docker exec "$cron_cid" pgrep -x cron >/dev/null 2>&1; then break; fi
  sleep 1
done
docker exec "$cron_cid" pgrep -x cron
for _ in $(seq 1 75); do
  count=$(docker exec "$cron_cid" grep -c "start" /data/cron/log/env-probe.log || true)
  if [ "${count:-0}" -gt "${runs_before:-0}" ]; then break; fi
  sleep 1
done
count=$(docker exec "$cron_cid" grep -c "start" /data/cron/log/env-probe.log || true)
if [ "${count:-0}" -le "${runs_before:-0}" ]; then
  echo "cron job did not re-run after app restart" >&2
  exit 1
fi

trap - EXIT
cron_cleanup
echo "cron smoke OK"
