#!/bin/sh
set -eu
export ORCH_ROOT=/data/workspace/meta-orchestrator
export ORCH_STATE_DIR=/data/workspace/meta-orchestrator-state
export ORCH_DB_PATH=/data/workspace/meta-orchestrator-state/control-plane.sqlite
export ORCH_WORKSPACE_ROOT=/data/workspace
export ORCH_GIT_REMOTES=/data/workspace/git-remotes
export ORCH_RELEASE_CACHE=/data/home/.cache/orch/releases
exec /data/home/.local/share/orch-runtime/cpython-3.12.16-waitress-3.0.2/bin/python -E -B /data/home/.local/share/orch-releases/current "$@"
