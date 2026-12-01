#!/bin/sh
# Explicit one-time provisioning; never executed by the service supervisor.
set -eu
umask 077
[ "$(id -u)" -ne 0 ] || { echo "Run as devshell, not root" >&2; exit 1; }
uv=$(command -v uv) || { echo "uv is required on PATH" >&2; exit 1; }
runtime="$HOME/.local/share/orch-runtime/cpython-3.12.16-waitress-3.0.2"
mkdir -p "$(dirname "$runtime")"
if [ ! -e "$runtime" ]; then
    "$uv" venv --managed-python --python 3.12.16 "$runtime"
fi
"$uv" pip install --python "$runtime/bin/python" --no-deps 'waitress==3.0.2'
"$runtime/bin/python" -E -B -c 'import sys, importlib.metadata as m; assert sys.version_info[:3] == (3, 12, 16); assert sys.prefix != sys.base_prefix; assert m.version("waitress") == "3.0.2"; print("Orch runtime verified")'
