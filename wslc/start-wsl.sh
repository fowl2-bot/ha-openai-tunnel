#!/usr/bin/env bash
# Native WSL USB-capable MCP shell. Runs as the distro's default user, not root.
set -euo pipefail
umask 077

: "${CONTROL_PLANE_TUNNEL_ID:?Missing CONTROL_PLANE_TUNNEL_ID from wslc.env}"
: "${CONTROL_PLANE_API_KEY:?Missing CONTROL_PLANE_API_KEY from wslc.env}"
unset DEV_SHELL_WSL_SCRIPT

version=0.5.3
tunnel_version=v0.0.21
port=8098
state="${HOME}/.local/share/dev-shell-mcp-native"
venv="${state}/venv"
tunnel="${state}/bin/tunnel-client-runtime"
audit="${state}/audit/relay-shell.jsonl"
mkdir -p "${state}/bin" "${state}/audit"

if ! python3 -c 'import sys; assert sys.version_info >= (3, 12)' 2>/dev/null; then
    echo 'Python 3.12+ is required in native WSL (e.g. Ubuntu 24.04).' >&2
    exit 1
fi
if [[ ! -x "${venv}/bin/relay-shell" ]]; then
    echo 'Installing relay-shell in a private WSL virtual environment...'
    python3 -m venv "${venv}" || {
        echo 'Python venv is missing; install the python3-venv package in WSL.' >&2
        exit 1
    }
    "${venv}/bin/python" -m pip install --disable-pip-version-check --no-input "relay-shell==${version}"
fi

# Download only the small official runtime, pinned and verified against its
# release SHA256SUMS.txt. No git/gh/Docker tools are required in native WSL.
if [[ ! -x "${tunnel}" ]]; then
    command -v curl >/dev/null || { echo 'Install curl in WSL first.' >&2; exit 1; }
    command -v sha256sum >/dev/null || { echo 'Install coreutils in WSL first.' >&2; exit 1; }
    case "$(uname -m)" in
        x86_64) architecture=amd64 ;;
        aarch64) architecture=arm64 ;;
        *) echo 'Unsupported WSL architecture' >&2; exit 1 ;;
    esac
    archive="tunnel-client-runtime-${tunnel_version}-linux-${architecture}.zip"
    base="https://github.com/openai/tunnel-client/releases/download/${tunnel_version}"
    tmp="$(mktemp -d)"
    trap 'rm -rf "${tmp}"' EXIT
    echo 'Installing verified OpenAI tunnel-client runtime in native WSL...'
    curl --fail --location --silent --show-error --retry 3 "${base}/${archive}" -o "${tmp}/${archive}"
    curl --fail --location --silent --show-error --retry 3 "${base}/SHA256SUMS.txt" -o "${tmp}/SHA256SUMS.txt"
    grep -F "${archive}" "${tmp}/SHA256SUMS.txt" > "${tmp}/expected-sum"
    (cd "${tmp}" && sha256sum --check --status expected-sum) || {
        echo 'OpenAI tunnel-client checksum mismatch; refusing to run.' >&2
        exit 1
    }
    python3 - "${tmp}/${archive}" "${state}/bin" <<'PY'
import os
import pathlib
import sys
import zipfile
archive = pathlib.Path(sys.argv[1])
dest = pathlib.Path(sys.argv[2]) / "tunnel-client-runtime"
with zipfile.ZipFile(archive) as z:
    data = z.read("tunnel-client-runtime")
tmp = dest.with_suffix(".tmp")
tmp.write_bytes(data)
tmp.chmod(0o700)
os.replace(tmp, dest)
PY
    rm -rf "${tmp}"
    trap - EXIT
fi

relay="${venv}/bin/relay-shell"
relay_pid=
tunnel_pid=
cleanup() {
    trap - EXIT INT TERM
    [[ -z "${tunnel_pid}" ]] || kill "${tunnel_pid}" 2>/dev/null || true
    [[ -z "${relay_pid}" ]] || kill "${relay_pid}" 2>/dev/null || true
    [[ -z "${tunnel_pid}" ]] || wait "${tunnel_pid}" 2>/dev/null || true
    [[ -z "${relay_pid}" ]] || wait "${relay_pid}" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# MCP shell has no tunnel token in its own environment, but as both processes
# run under the same Linux UID, native WSL is NOT an isolation/security boundary.
export RELAY_SHELL_TRANSPORT=http
export RELAY_SHELL_HTTP_HOST=127.0.0.1
export RELAY_SHELL_HTTP_PORT="${port}"
export RELAY_SHELL_AUTH_ENABLED=false
export RELAY_SHELL_POLICY_MODE=open
export RELAY_SHELL_AUDIT_PATH="${audit}"
export RELAY_SHELL_AUDIT_INTENT=true
export RELAY_SHELL_SSH_KNOWN_HOSTS=strict
export RELAY_SHELL_SSH_ALLOW_WEAKER_KNOWN_HOSTS=false

env -u CONTROL_PLANE_API_KEY -u CONTROL_PLANE_TUNNEL_ID "${relay}" --check-config
echo "Starting USB-capable relay-shell in native WSL (user: $(id -un))"
env -u CONTROL_PLANE_API_KEY -u CONTROL_PLANE_TUNNEL_ID "${relay}" &
relay_pid=$!
for attempt in {1..100}; do
    if ! kill -0 "${relay_pid}" 2>/dev/null; then
        echo 'relay-shell exited unexpectedly' >&2
        exit 1
    fi
    if (echo >/dev/tcp/127.0.0.1/"${port}") 2>/dev/null; then break; fi
    if [[ "${attempt}" == 100 ]]; then echo 'relay-shell did not open its port' >&2; exit 1; fi
    sleep 0.1
done

export MCP_SERVER_URL="http://127.0.0.1:${port}/mcp"
export MCP_OAUTH_DISCOVERY=disabled
export HEALTH_LISTEN_ADDR=127.0.0.1:8081
export ALLOW_REMOTE_UI=false
export LOG_LEVEL="${LOG_LEVEL:-info}"
export LOG_FORMAT="${LOG_FORMAT:-struct-text}"
echo 'Starting outbound MCP tunnel. Press Ctrl+C to stop both processes.'
"${tunnel}" run &
tunnel_pid=$!
wait -n "${relay_pid}" "${tunnel_pid}"
