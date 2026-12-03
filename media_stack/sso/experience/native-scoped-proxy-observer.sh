#!/usr/bin/env bash
# Actual nginx transport against synthetic OBSERVING upstream, NOT real SSO.
# Never install, enable or copy this fixture into HAOS.
set -euo pipefail
here="$(cd -- "$(dirname -- "$0")" && pwd)"
nginx="docker.io/library/nginx@sha256:0dcc88822d45581e65ae329f8be769762bf628d3b2bb7d2a077d4aa5c98b30e3"
node="docker.io/seerr/seerr:v3.5.2@sha256:aadee014b40e28cf9aa4928bc9d1183a6eb08f8c44d543cddc9efdcb16549be2"
if [[ "$(podman info --format '{{.Host.Security.Rootless}}')" != true ]]; then
  echo "REFUSED: rootless Podman required" >&2
  exit 1
fi
for image in "$nginx" "$node"; do
  if ! podman image exists "$image"; then
    echo "REFUSED: pinned local OCI image not already present: $image" >&2
    exit 1
  fi
done
pod="media171-observer-$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')"
backend="$pod-backend"
proxy="$pod-proxy"
cleanup() {
  local rc=$?
  if ((rc != 0)); then
    echo "Diagnostic: isolated observing-backend and nginx logs" >&2
    podman logs "$backend" 2>&1 | tail -14 >&2 || :
    podman logs "$proxy" 2>&1 | tail -14 >&2 || :
  fi
  podman pod rm -f "$pod" >/dev/null 2>&1 || :
}
trap cleanup EXIT
podman pod create --name "$pod" --network none >/dev/null
networks="$(podman pod inspect "$pod" --format '{{json .InfraConfig.Networks}}')"
ports="$(podman pod inspect "$pod" --format '{{json .InfraConfig.PortBindings}}')"
[[ "$networks" == null && "$ports" == '{}' ]] || {
  echo "REFUSED: pod has networks or published ports" >&2
  exit 1
}
podman create --name "$backend" --pod "$pod" --pull never \
  --memory 128m --cpus 0.5 --read-only --security-opt no-new-privileges \
  --cap-drop ALL --entrypoint /usr/local/bin/node "$node" \
  /tmp/observer.js serve >/dev/null
podman cp "$here/native-scoped-proxy-observer.js" "$backend:/tmp/observer.js"
podman start "$backend" >/dev/null
podman create --name "$proxy" --pod "$pod" --pull never --user 101:101 \
  --memory 96m --cpus 0.5 --security-opt no-new-privileges \
  --cap-drop ALL --entrypoint /usr/sbin/nginx "$nginx" \
  -c /tmp/media171-nginx.conf -g 'daemon off;' >/dev/null
podman cp "$here/native-scoped-proxy.nginx.conf" "$proxy:/tmp/media171-nginx.conf"
podman start "$proxy" >/dev/null
podman exec "$proxy" nginx -t -c /tmp/media171-nginx.conf >/dev/null
podman exec "$backend" /usr/local/bin/node /tmp/observer.js probe
