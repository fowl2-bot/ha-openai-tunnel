#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
bash -n wslc/start-wsl.sh
bash -n wslc/watch-wsl.sh
sed 's/$/\r/' wslc/start-wsl.sh | sed 's/\r$//' | bash -n
git check-attr eol -- wslc/start-wsl.sh | grep -F 'eol: lf'
echo 'Native WSL launcher shell syntax and CRLF normalization OK'
