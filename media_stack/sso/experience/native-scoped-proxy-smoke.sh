#!/usr/bin/env bash
# Disposable actual nginx + pinned Jellyfin HTTP, never an HAOS ingress.
# Rootless Podman, prestaged OCI images, NO host ports/network/mounts/accounts.
set -euo pipefail
here="$(cd -- "$(dirname -- "$0")" && pwd)"
jellyfin="docker.io/jellyfin/jellyfin:12.4@sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771"
nginx="docker.io/library/nginx@sha256:0dcc88822d45581e65ae329f8be769762bf628d3b2bb7d2a077d4aa5c98b30e3"
if [[ "$(podman info --format '{{.Host.Security.Rootless}}')" != true ]]; then
  echo "REFUSED: rootless Podman required" >&2
  exit 1
fi
for image in "$jellyfin" "$nginx"; do
  if ! podman image exists "$image"; then
    echo "Missing prestaged OCI image: $image" >&2
    exit 1
  fi
done
pod="media171-scoped-$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')"
proxy="$pod-nginx"
cleanup() {
  local rc=$?
  if ((rc != 0)); then
    echo "Diagnostic: last nginx/Jellyfin startup logs (synthetic only)" >&2
    podman logs "$proxy" 2>&1 | tail -20 >&2 || :
    podman logs "$pod-jellyfin" 2>&1 | tail -25 >&2 || :
  fi
  podman pod rm -f "$pod" >/dev/null 2>&1 || :
}
trap cleanup EXIT
podman pod create --name "$pod" --network none >/dev/null
podman run -d --name "$pod-jellyfin" --pod "$pod" --pull never \
  --memory 1300m --cpus 1 --security-opt no-new-privileges --cap-drop ALL \
  "$jellyfin" >/dev/null
podman create --name "$proxy" --pod "$pod" --pull never --user 101:101 \
  --memory 96m --cpus 0.5 --security-opt no-new-privileges --cap-drop ALL \
  --entrypoint /usr/sbin/nginx "$nginx" \
  -c /tmp/media171-nginx.conf -g 'daemon off;' >/dev/null
podman cp "$here/native-scoped-proxy.nginx.conf" "$proxy:/tmp/media171-nginx.conf"
podman start "$proxy" >/dev/null
podman exec "$proxy" nginx -t -c /tmp/media171-nginx.conf >/dev/null
networks="$(podman pod inspect "$pod" --format '{{json .InfraConfig.Networks}}')"
ports="$(podman pod inspect "$pod" --format '{{json .InfraConfig.PortBindings}}')"
[[ "$networks" == null && "$ports" == '{}' ]] || {
  echo "REFUSED: pod unexpectedly has external networking or ports" >&2
  exit 1
}
get_status() {
  local cookie="$1" route="$2" reply
  reply="$(podman exec "$proxy" wget \
    --header "Cookie: media171=$cookie" -q -S -O /dev/null -T 5 \
    "http://127.0.0.1:18085$route" 2>&1 || :)"
  printf '%s\n' "$reply" |
    sed -n 's/.*HTTP\/1\.[01] \([0-9][0-9][0-9]\).*/\1/p' | tail -1
}
# The public-info endpoint may briefly answer while the initial Jellyfin
# DB/startup wizard is still warming up. Require three consecutive polls
# for BOTH generation paths before executing assertions.
nonce_a=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
nonce_b=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
g1="/jellyfin/_profile_route/$nonce_a/1"
g2="/jellyfin/_profile_route/$nonce_a/2"
reopened="/jellyfin/_profile_route/$nonce_b/1"
stable=0
for _ in {1..45}; do
  a="$(get_status fixture-a1 "$g1/System/Info/Public")"
  b="$(get_status fixture-a2 "$g2/System/Info/Public")"
  if [[ "$a" == 200 && "$b" == 200 ]]; then
    stable=$((stable+1))
    if ((stable >= 3)); then
      break
    fi
  else
    stable=0
  fi
  sleep 1
done
((stable >= 3)) || { echo "FAIL: pinned Jellyfin not stably ready" >&2; exit 1; }
tests=0
expect() {
  local want="$1" cookie="$2" route="$3" actual
  actual="$(get_status "$cookie" "$route")"
  if [[ "$actual" != "$want" ]]; then
    echo "FAIL: Cookie=$cookie $route expected=$want actual=$actual" >&2
    exit 1
  fi
  tests=$((tests+1))
  printf 'PASS %3s cookie=%s %s\n' "$want" "$cookie" "$route"
}
expect 200 fixture-a1 "$g1/System/Info/Public"
expect 200 fixture-a2 "$g2/System/Info/Public"
expect 403 fixture-a2 "$g1/System/Info/Public"
expect 403 fixture-a1 "$g2/System/Info/Public"
expect 403 "" "$g1/System/Info/Public"
expect 404 fixture-a1 /jellyfin/System/Info/Public
expect 200 fixture-a1 "$g1/web/"
expect 200 fixture-a1 "$g1/web/index.html"
expect 200 fixture-a1 "$g1/web/main.jellyfin.bundle.js"
expect 200 fixture-a1 "$g1/web/node_modules.jellyfin-apiclient.bundle.js"
# Genuine Jellyfin HLS endpoint rejects absent authentication (401).
expect 401 fixture-a1 "$g1/Videos/nonexistent/master.m3u8"
expect 200 fixture-b1 "$reopened/System/Info/Public"
expect 403 fixture-b1 "$g1/System/Info/Public"
expect 403 fixture-a1 "$reopened/System/Info/Public"
expect 400 fixture-a1 "/jellyfin/_profile_route/$nonce_a/%31/System/Info/Public"
expect 400 fixture-a1 "/jellyfin/_profile_route/%61${nonce_a:1}/1/System/Info/Public"
expect 400 fixture-a1 "$g1/..%2F2/System/Info/Public"
expect 400 fixture-a1 "$g1/../2/System/Info/Public"
printf 'PASS: %s actual nginx + Jellyfin HTTP assertions; zero egress/host ports.\n' "$tests"
echo 'LIMIT: Authenticated playback, HLS segments, WebSockets and in-flight stream revocation NOT tested.'
