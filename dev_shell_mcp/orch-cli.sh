#!/bin/sh
set -eu
export ORCH_ROOT=/data/workspace/meta-orchestrator
export ORCH_STATE_DIR=/data/workspace/meta-orchestrator-state
export ORCH_DB_PATH=/data/workspace/meta-orchestrator-state/control-plane.sqlite
export ORCH_WORKSPACE_ROOT=/data/workspace
export ORCH_GIT_REMOTES=/data/workspace/git-remotes
export ORCH_RELEASE_CACHE=/data/home/.cache/orch/releases
prefix=/data/home/.local/share/orch-releases
target=$(readlink "$prefix/current")
printf '%s\n' "$target" | grep -Eq '^releases/[0-9a-f]{64}/orch$' || {
    echo "Invalid Orch release link" >&2; exit 1;
}
digest=${target#releases/}
digest=${digest%/orch}
artifact="$prefix/$target"
[ -f "$artifact" ] && [ ! -L "$artifact" ] || {
    echo "Invalid Orch release artifact" >&2; exit 1;
}
# Bind execution to the selected release, not the mutable current symlink.
directory=${artifact%/orch}
if [ -e "$directory/wheel-ready.json" ] || [ -L "$directory/wheel-ready.json" ]; then
    [ ! -L "$directory" ] && [ ! -L "$directory/venv" ] && [ -x "$directory/venv/bin/python" ] || {
        echo "Invalid Orch wheel environment" >&2; exit 1;
    }
    # This host-owned helper ships with Dev Shell, not the selected artifact.
    exec "$directory/venv/bin/python" -I -B -c 'import runpy,sys; m=runpy.run_path("/usr/local/bin/orch_web_runtime.py"); raise SystemExit(m["run_wheel_cli"](sys.argv[1],sys.argv[2],sys.argv[3:]))' "$artifact" "$digest" "$@"
fi
actual=$(sha256sum "$artifact")
[ "${actual%% *}" = "$digest" ] || {
    echo "Orch release digest mismatch" >&2; exit 1;
}
exec /data/home/.local/share/orch-runtime/cpython-3.12.16-waitress-3.0.2/bin/python -E -B "$artifact" "$@"
