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
bash -n media_stack/sso/web-sso-docker-smoke.sh
bash -n media_stack/sso/experience/native-scoped-proxy-smoke.sh
bash -n media_stack/sso/experience/native-scoped-proxy-observer.sh
bash -n media_stack/sso/experience/native-bonfire-211-load-smoke.sh
bash -n media_stack/sso/experience/native-web-menu-nginx-observer.sh
bash -n media_stack/experiments/subtitles/docker-smoke.sh
bash -n media_stack/experiments/books/run-disposable.sh
bash -n media_stack/experiments/tizen/prepare-offline.sh
# web-sso-docker-smoke.sh bounds captured refusal bodies with parameter
# expansion rather than `printf | head`, which under set -euo pipefail makes
# printf die of SIGPIPE (exit 141) once a body exceeds the 64KB pipe buffer.
# Prove on the host that the idiom truncates a >64KB refusal body to a
# 2048-byte scan window and exits 0.
(
  set -euo pipefail
  response="$(printf 'leak-refusal-pad-%s\n' $(seq 1 8000); printf 401)"
  body="${response%$'\n'*}"
  body="${body:0:2048}"
  [[ ${#body} -eq 2048 ]]
) || { echo 'Refusal-body bounded capture idiom failed'; exit 1; }
git diff --check
echo "Media Stack host-only regression/syntax: PASS"
echo "Full Nix/Docker/WebKit/device acceptance: NOT RUN by this script"
