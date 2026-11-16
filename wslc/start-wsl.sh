#!/usr/bin/env bash
# Native WSL USB-capable tmux MCP shell. Runs as the distro's default user.
set -euo pipefail
umask 077

: "${CONTROL_PLANE_TUNNEL_ID:?Missing CONTROL_PLANE_TUNNEL_ID from wslc.env}"
: "${CONTROL_PLANE_API_KEY:?Missing CONTROL_PLANE_API_KEY from wslc.env}"
unset DEV_SHELL_WSL_SCRIPT

tmux_mcp_version=v0.6.0
tunnel_version=v0.0.21
state="${HOME}/.local/share/dev-shell-mcp-native"
tunnel="${state}/bin/tunnel-client-runtime"
mkdir -p "${state}/bin"
chmod 700 "${state}" "${state}/bin"
tmux_binary="${state}/bin/tmux-mcp-rs"
socket="${state}/tmux.sock"
config="${state}/tmux-mcp.toml"

if ! command -v tmux >/dev/null 2>&1; then
    echo 'tmux 3.0+ is required. In Ubuntu WSL: sudo apt update && sudo apt install tmux' >&2
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
    echo 'python3 is required to extract the official tunnel runtime.' >&2
    exit 1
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


# Install a pinned official tmux-mcp-rs release with a verified digest.
# This binary controls a real tmux server rather than maintaining private PTYs.
if [[ ! -x "${tmux_binary}" ]]; then
    case "$(uname -m)" in
        x86_64)
            architecture=x86_64
            checksum=6d2042b74bb1f35ef6e274a15d72a99a621fcd178c26367ed076dfd92dba786d
            ;;
        aarch64)
            architecture=aarch64
            checksum=7afd734bbec5dc825031c94181ae944bd5511c574967bae5e8f0a694db0607d9
            ;;
        *)
            echo 'Unsupported Linux architecture for tmux-mcp-rs' >&2
            exit 1
            ;;
    esac
    command -v curl >/dev/null || { echo 'Install curl in WSL first.' >&2; exit 1; }
    archive="tmux-mcp-rs-${tmux_mcp_version}-${architecture}-unknown-linux-musl.tar.gz"
    base="https://github.com/bnomei/tmux-mcp/releases/download/${tmux_mcp_version}"
    tmp="$(mktemp -d)"
    trap 'rm -rf "${tmp}"' EXIT
    echo "Installing pinned tmux-mcp-rs ${tmux_mcp_version}..."
    curl --fail --location --silent --show-error --retry 3 "${base}/${archive}" -o "${tmp}/${archive}"
    printf '%s  %s\n' "${checksum}" "${tmp}/${archive}" | sha256sum --check --status || {
        echo 'tmux-mcp-rs SHA-256 verification failed; refusing to run.' >&2
        exit 1
    }
    tar -xzf "${tmp}/${archive}" -C "${tmp}" tmux-mcp-rs
    install -m 0700 "${tmp}/tmux-mcp-rs" "${tmux_binary}"
    rm -rf "${tmp}"
    trap - EXIT
fi

# This dedicated socket contains only agent-created sessions. Other user tmux
# servers and their sessions remain untouched. Config is generated if missing
# and can be edited by the local operator afterwards.
if [[ ! -e "${config}" ]]; then
    python3 - "${socket}" "${config}" <<'PYCONFIG'
import json
import pathlib
import sys
socket, filename = sys.argv[1:]
config = f"""[shell]
type = "bash"

[security]
enabled = true
allowed_sockets = [{json.dumps(socket)}]
allow_raw_mode = false

[security.tools]
mode = "allow"
items = ["@read", "@execute", "@create", "@split", "@rename", "@move", "@interactive", "@special-keys", "@kill"]

[tracking]
completed_retention_minutes = 240
completed_max_entries = 1000
tracking_deadline_seconds = 600
"""
pathlib.Path(filename).write_text(config)
PYCONFIG
    chmod 0600 "${config}"
fi

# tmux daemon survives MCP or tunnel restarts; no shared terminal pane is
# reused between separate agent tasks unless the agent explicitly chooses it.
# Never let a long-lived tmux daemon/session inherit OpenAI tunnel keys.
# A previous release accidentally did so; remove them from the tmux environment
# when reusing an existing server (already-running shells keep their own env).
tmux_agent() {
    env -u CONTROL_PLANE_API_KEY -u CONTROL_PLANE_TUNNEL_ID tmux -S "${socket}" "$@"
}
if ! tmux_agent has-session -t =workspace 2>/dev/null; then
    tmux_agent -f /dev/null new-session -d -s workspace -c "${HOME}"
fi
for variable in CONTROL_PLANE_API_KEY CONTROL_PLANE_TUNNEL_ID; do
    tmux_agent set-environment -gu "${variable}"
done
while IFS= read -r session_id; do
    for variable in CONTROL_PLANE_API_KEY CONTROL_PLANE_TUNNEL_ID; do
        tmux_agent set-environment -u -t "${session_id}" "${variable}"
    done
done < <(tmux_agent list-sessions -F '#{session_id}')

# The single-instance lock is acquired *after* tmux is started. tmux servers
# daemonize and inherit open file descriptors; locking earlier permanently
# leaves a lock held after the tunnel exits. Use a new lock path to recover
# from any orphaned v1 lock without killing the existing tmux sessions.
command -v flock >/dev/null || { echo 'flock (util-linux) is required in WSL.' >&2; exit 1; }
exec 9>"${state}/tunnel-v2.lock"
if ! flock -n 9; then
    echo 'A native WSL MCP tunnel is already running. Close it before starting another.' >&2
    exit 1
fi

# The shipped stdio wrapper returns method-not-found for modern discovery
# before rmcp 2.x sees it, allowing standard legacy initialize fallback.
# Read it from the repository through WSLENV and install into the local state.
: "${DEV_SHELL_WSL_COMPAT_SCRIPT:?Missing stdio compatibility script from Windows launcher}"
install -m 0700 "${DEV_SHELL_WSL_COMPAT_SCRIPT}" "${state}/bin/mcp-legacy-stdio.py"
unset DEV_SHELL_WSL_COMPAT_SCRIPT

# A no-arguments entrypoint avoids quoting paths in MCP_COMMAND. The wrapper
# removes tunnel credentials before starting the model-facing stdio process.
cat > "${state}/bin/tmux-mcp-launch" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
unset CONTROL_PLANE_API_KEY CONTROL_PLANE_TUNNEL_ID
state="${HOME}/.local/share/dev-shell-mcp-native"
exec python3 "${state}/bin/mcp-legacy-stdio.py" "${state}/bin/tmux-mcp-rs" --socket "${state}/tmux.sock" --config "${state}/tmux-mcp.toml"
SH
chmod 0700 "${state}/bin/tmux-mcp-launch"
export PATH="${state}/bin:${PATH}"

unset MCP_SERVER_URL
export MCP_COMMAND=tmux-mcp-launch
export MCP_OAUTH_DISCOVERY=disabled
export MCP_STDIO_FAILURE_POLICY=restart
export HEALTH_LISTEN_ADDR=127.0.0.1:8081
export ALLOW_REMOTE_UI=false
export LOG_LEVEL="${LOG_LEVEL:-info}"
export LOG_FORMAT="${LOG_FORMAT:-struct-text}"
echo 'Ready: tmux MCP will run over tunnel stdio.'
echo 'You can watch the workspace session using wslc/watch-wsl.cmd.'
echo 'For parallel work, create a separate tmux session or pane for each task.'
echo 'Starting outbound tunnel. Press Ctrl+C to stop the tunnel (tmux sessions persist).'
exec "${tunnel}" run
