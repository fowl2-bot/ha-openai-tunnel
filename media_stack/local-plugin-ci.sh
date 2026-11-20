#!/usr/bin/env bash
# DawnHA only: deterministic host-only regression, no Docker/Nix/HAOS access.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 media_stack/plugins/release_audit.py
python3 -m unittest discover -s media_stack -p 'test_*.py' -q
python3 -m unittest discover -s media_stack/sso/experience -p 'test_*.py' -q
python3 -m unittest discover -s media_stack/experiments/subtitles -p 'test_*.py' -q
bash -n media_stack/sso/smoke-test.sh
bash -n media_stack/experiments/subtitles/docker-smoke.sh
python3 -m compileall -q media_stack/plugins media_stack/experiments/subtitles media_stack/sso/experience
python3 -m json.tool media_stack/plugins/manifest.json >/dev/null
python3 -m json.tool media_stack/experiments/subtitles/catalog.json >/dev/null
git diff --check
printf '%s\n' 'PASS: DawnHA source, provenance, security and local API mocks' \
  'NOT RUN by this script: Nix, native Jellyfin/Seerr Docker, WebKit, live devices'
