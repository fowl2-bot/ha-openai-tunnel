#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
for script in wslc/start-wsl.sh wslc/watch-wsl.sh; do
  bash -n "$script"
  git check-attr eol -- "$script" | grep -F 'eol: lf'
  # CRLF would break a direct 'bash script.sh' invocation inside WSL.
  if LC_ALL=C grep -q "$(printf '\r')" "$script"; then
    echo "$script contains carriage returns" >&2
    exit 1
  fi
done
echo 'Native WSL launcher shell syntax and LF line endings OK'
