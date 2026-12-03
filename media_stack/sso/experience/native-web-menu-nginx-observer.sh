#!/usr/bin/env bash
# Actual source-extracted nginx ingress menu location + disposable UNIX broker.
# Uses rootless Podman, cached pinned nginx/Node images, --network none,
# no host ports or host mounts, no production HAOS/Jellyfin accounts.
set -euo pipefail
here="$(cd -- "$(dirname -- "$0")" && pwd)"
src="$here/../jellyfin-ingress.conf"
nginx='docker.io/library/nginx@sha256:0dcc88822d45581e65ae329f8be769762bf628d3b2bb7d2a077d4aa5c98b30e3'
node='docker.io/seerr/seerr:v3.5.2@sha256:aadee014b40e28cf9aa4928bc9d1183a6eb08f8c44d543cddc9efdcb16549be2'
[[ "$(podman info --format '{{.Host.Security.Rootless}}')" == true ]] || {
  echo 'REFUSED: rootless Podman is required' >&2; exit 1;
}
for image in "$nginx" "$node"; do
  podman image exists "$image" || {
    echo "REFUSED: missing cached OCI $image (no pulls)" >&2; exit 1;
  }
done
temp="$(mktemp -d /tmp/media171-menu-nginx.XXXXXX)"
pod="media171-menu-$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')"
vol="$pod-sock"
volume_created=false
pod_created=false
cleanup() {
  local rc=$?
  if [[ "$pod_created" == true ]]; then
    if ((rc != 0)); then
      echo 'Isolated nginx/observer diagnostic logs:' >&2
      podman logs "$pod-nginx" 2>&1 | tail -28 >&2 || :
      podman logs "$pod-node" 2>&1 | tail -25 >&2 || :
    fi
    podman pod stop --time 2 "$pod" >/dev/null 2>&1 || :
    podman pod rm "$pod" >/dev/null 2>&1 || :
  fi
  if [[ "$volume_created" == true ]]; then
    podman volume rm "$vol" >/dev/null 2>&1 || :
  fi
  rm -rf -- "$temp"
}
trap cleanup EXIT

python3 - "$src" "$temp/nginx.conf" <<'PY'
import pathlib, sys
source=pathlib.Path(sys.argv[1]).read_text()
needle='location = /jellyfin/web/config.json {'
assert source.count(needle)==1
start=source.index(needle)
# Extract the original unmodified location, not a test transcription.
depth=0
end=None
for i in range(source.index('{',start),len(source)):
    if source[i]=='{': depth+=1
    elif source[i]=='}':
        depth-=1
        if depth==0:
            end=i+1
            break
assert end is not None
location=source[start:end]
test_config="""worker_processes 1;
pid /tmp/media171-menu-nginx.pid;
events { worker_connections 256; }
http {
  # Official nginx runs uid101 with no write access to /var/cache/nginx.
  # Keep all temp paths inside the disposable container /tmp.
  client_body_temp_path /tmp/media171_client_temp;
  proxy_temp_path /tmp/media171_proxy_temp;
  fastcgi_temp_path /tmp/media171_fastcgi_temp;
  uwsgi_temp_path /tmp/media171_uwsgi_temp;
  scgi_temp_path /tmp/media171_scgi_temp;
  access_log off;
  error_log /dev/stderr warn;
  map $http_x_remote_user_groups $is_ha_admin {
    default 0;
    ~(^|,)system-admin(,|$) 1;
  }
  map $http_x_ingress_path $valid_ingress_path {
    default 0;
    ~^/api/hassio_ingress/[A-Za-z0-9_-]+/?$ 1;
  }
  server {
    listen 18089;
    absolute_redirect off;
"""
test_config += location+"\n    location / { return 404; }\n  }\n}\n"
pathlib.Path(sys.argv[2]).write_text(test_config)
print('Source-extracted exact Jellyfin Web menu nginx location ('+str(len(location))+' bytes)')
PY
podman volume create "$vol" >/dev/null
volume_created=true
podman pod create --name "$pod" --network none >/dev/null
pod_created=true
[[ "$(podman pod inspect "$pod" --format '{{json .InfraConfig.Networks}}')" == null ]]
[[ "$(podman pod inspect "$pod" --format '{{json .InfraConfig.PortBindings}}')" == '{}' ]]
podman create --name "$pod-node" --pod "$pod" --pull never \
  --user 0 --read-only --memory 128m --cpus 0.5 \
  --cap-drop ALL --security-opt no-new-privileges \
  --volume "$vol:/run:rw" --entrypoint /usr/local/bin/node "$node" \
  /tmp/menu-observer.js serve >/dev/null
podman cp "$here/native-web-menu-nginx-observer.js" "$pod-node:/tmp/menu-observer.js"
podman start "$pod-node" >/dev/null
podman create --name "$pod-nginx" --pod "$pod" --pull never --user 101:101 \
  --memory 96m --cpus 0.5 --cap-drop ALL --security-opt no-new-privileges \
  --volume "$vol:/run:rw" --entrypoint /usr/sbin/nginx "$nginx" \
  -c /tmp/menu-nginx.conf -g 'daemon off;' >/dev/null
podman cp "$temp/nginx.conf" "$pod-nginx:/tmp/menu-nginx.conf"
podman start "$pod-nginx" >/dev/null
podman exec "$pod-nginx" nginx -t -c /tmp/menu-nginx.conf >/dev/null
podman exec "$pod-node" /usr/local/bin/node /tmp/menu-observer.js probe
