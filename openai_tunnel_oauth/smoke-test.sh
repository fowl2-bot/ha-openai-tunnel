#!/usr/bin/env bash
set -euo pipefail
: "${IMAGE_TAG:?IMAGE_TAG must reference the built image}"
docker run --rm --add-host homeassistant:127.0.0.1 \
  --entrypoint nginx "$IMAGE_TAG" -t
version="$(docker run --rm --entrypoint /usr/local/bin/tunnel-client \
  "$IMAGE_TAG" --version)"
case "$version" in *0.0.21*) ;; *) echo "Unexpected tunnel-client version: $version" >&2; exit 1 ;; esac
# OAuth experiment must not accidentally inherit the no-auth app's opt-out.
docker run --rm --entrypoint /bin/sh "$IMAGE_TAG" -ec \
  'test "$MCP_OAUTH_DISCOVERY" = auto'

# Guard against corrupting the v0.0.21 UI's JS route strings. A previous
# Nginx sub_filter changed "/api/status" into "api/status" and broke adminURL().
docker run --rm --entrypoint /bin/sh "$IMAGE_TAG" -ec \
  'test "$(grep -c "sub_filter" /etc/nginx/http.d/default.conf.template || true)" = 0; \
   grep -q "access_log /dev/stdout tunnel_ingress_safe" /etc/nginx/http.d/default.conf.template'

# Supervisor builds ingress_url as "/api/hassio_ingress/TOKEN/" + ingress_entry.
# A leading slash produces //ui/ and breaks browser URL routing.
grep -Eq '^ingress_entry: ui/ "openai_tunnel_oauth/config.yaml"
docker run --rm --entrypoint /bin/sh "$IMAGE_TAG" -ec \
  'grep -q "ingress_route" /etc/nginx/http.d/default.conf.template; \
   grep -q "ingress_redirect" /etc/nginx/http.d/default.conf.template' 
 "openai_tunnel_oauth/config.yaml"
docker run --rm --entrypoint /bin/sh "$IMAGE_TAG" -ec \
  'grep -q "ingress_route" /etc/nginx/http.d/default.conf.template; \
   grep -q "ingress_redirect" /etc/nginx/http.d/default.conf.template' 
