#!/usr/bin/env bash
# Host-only Media Stack regression checks; not a Nix/Docker/WebKit run.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m unittest discover -s media_stack -p 'test_*.py' -q
python3 -m unittest discover -s media_stack/sso/experience -p 'test_*.py' -q
python3 -m unittest discover -s media_stack/experiments/books -p 'test_*.py' -q
python3 -m unittest discover -s media_stack/experiments/subtitles -p 'test_*.py' -q
python3 -m unittest discover -s media_stack/experiments/tizen -p 'test_*.py' -q
python3 -m unittest discover -s scripts -p 'test_*.py' -q
bash -n media_stack/smoke-runtime.sh
bash -n media_stack/smoke-test.sh
bash -n media_stack/sso/smoke-test.sh
bash -n media_stack/sso/experience/native-scoped-proxy-smoke.sh
bash -n media_stack/sso/experience/native-scoped-proxy-observer.sh
bash -n media_stack/sso/experience/native-bonfire-211-load-smoke.sh
bash -n media_stack/sso/experience/native-web-menu-nginx-observer.sh
bash -n media_stack/experiments/subtitles/docker-smoke.sh
bash -n media_stack/experiments/books/run-disposable.sh
bash -n media_stack/experiments/tizen/prepare-offline.sh
git diff --check
echo "Media Stack host-only regression/syntax: PASS"
echo "Full Nix/Docker/WebKit/device acceptance: NOT RUN by this script"
