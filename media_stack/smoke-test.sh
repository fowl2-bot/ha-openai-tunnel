#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/smoke-runtime.sh"

IMAGE_TAG="${IMAGE_TAG:-haos-media-stack:ci}"
test_dir="$(mktemp -d)"
name="media-stack-smoke-${RANDOM}"
cleanup() {
  docker logs --tail 140 "$name" 2>&1 | sed -E 's/(Password|ApiKey|Token|Secret)[=: ][^[:space:]]+/\1=[redacted]/Ig' || true
  docker rm -f "$name" >/dev/null 2>&1 || true
  fixture_remove "$test_dir" 2>/dev/null || true
}
trap cleanup EXIT

# The image must NOT declare an anonymous /media volume that could shadow
# Supervisor's persistent media bind mount at HAOS runtime.
docker image inspect "$IMAGE_TAG" --format '{{json .Config.Volumes}}' |
  python3 -c 'import json,sys; v=json.load(sys.stdin) or {}; assert not v, f"OCI VOLUME would shadow Supervisor mounts: {v}"; print("No anonymous OCI volumes")'

mkdir -p "$test_dir/data" "$test_dir/media"
# Test both ordinary passwordless HA ingress installations and the optional
# standalone-UI password path. Neither mode needs CI-only startup bypasses.
if [[ "${MEDIA_STACK_TEST_WITH_ADMIN_PASSWORD:-false}" == "true" ]]; then
  cat > "$test_dir/data/options.json" <<'OPTIONS'
{"auto_configure": true, "admin_password": "ci-only-test-admin-password-123"}
OPTIONS
else
  cat > "$test_dir/data/options.json" <<'OPTIONS'
{"auto_configure": true}
OPTIONS
fi
start() {
  docker run -d --name "$name" \
    -e MEDIA_STACK_INGRESS_ALLOWED_NETWORKS=0.0.0.0/0 \
    --mount "type=bind,src=$test_dir/data,dst=/data" \
    --mount "type=bind,src=$test_dir/media,dst=/media/media-stack" \
    -p 127.0.0.1:18099:8099 \
    -p 127.0.0.1:18989:8989 \
    -p 127.0.0.1:17878:7878 \
    -p 127.0.0.1:19696:9696 \
    -p 127.0.0.1:18080:8080 \
    -p 127.0.0.1:18096:8096 \
    -p 127.0.0.1:15055:5055 \
    "$IMAGE_TAG"
}

check() {
  local ready=0
  for ((i = 1; i <= 120; i++)); do
    if curl -fsS --connect-timeout 1 --max-time 3 http://127.0.0.1:18099/healthz > "$test_dir/health.json" 2>/dev/null; then
      echo "All six services reachable after attempt $i"
      ready=1
      break
    fi
    if [[ "$(docker inspect -f '{{.State.Running}}' "$name")" != true ]]; then
      echo "Media stack container died during startup" >&2
      return 1
    fi
    sleep 2
  done
  [[ "$ready" == 1 ]] || { echo "Six services did not start within timeout" >&2; return 1; }
  python3 - "$test_dir/health.json" <<'PY'
import json
import sys
with open(sys.argv[1]) as fh:
    data = json.load(fh)
expected = {"Sonarr", "Radarr", "Prowlarr", "Jellyfin", "Seerr", "qBittorrent"}
assert set(data) == expected, data
assert all(data.values()), data
print("All six TCP services are listening")
PY

  local name_up port api key status bad
  for spec in "sonarr:18989:v3" "radarr:17878:v3" "prowlarr:19696:v1"; do
    IFS=: read -r name_up port api <<< "$spec"
    key="$(docker exec "$name" cat "/data/internal/$name_up.key")"
    [[ "${#key}" == 64 ]] || { echo "Invalid generated key length for $name_up" >&2; return 1; }
    status="$(curl --silent --max-time 6 -o /dev/null -w '%{http_code}' \
      -H "X-Api-Key: $key" "http://127.0.0.1:$port/api/$api/system/status")"
    [[ "$status" == 200 ]] || { echo "$name_up authorized HTTP status: $status" >&2; return 1; }
    bad="$(curl --silent --max-time 6 -o /dev/null -w '%{http_code}' \
      -H 'X-Api-Key: invalid' "http://127.0.0.1:$port/api/$api/system/status")"
    [[ "$bad" == 401 || "$bad" == 403 ]] || { echo "$name_up invalid-key HTTP status: $bad" >&2; return 1; }
    echo "$name_up API key access controlled"
  done
}

test_wiring() {
  # A manual dry-run cannot read credentials or mutate services.
  docker exec "$name" /bin/haos-wire --plan
  if docker exec "$name" /bin/haos-wire --apply >/dev/null 2>&1; then
    echo "Wiring unexpectedly ran without opt-in" >&2
    return 1
  fi

  # Wait for the *actual* Jellyfin and Seerr HTTP APIs, not only TCP listens.
  for spec in "18096:/System/Info/Public" "15055:/api/v1/settings/public"; do
    IFS=: read -r port path <<< "$spec"
    ready=0
    for attempt in $(seq 1 90); do
      if curl -fsS --max-time 3 -o /dev/null "http://127.0.0.1:$port$path"; then
        ready=1
        break
      fi
      sleep 2
    done
    [[ "$ready" == 1 ]] || { echo "HTTP $port$path not ready" >&2; return 1; }
  done

  # Real HAOS startup must launch onboarding automatically, without docker exec.
  # Do not invoke --apply directly here: that would mask a broken startup hook.
  local provision_state=""
  for attempt in $(seq 1 150); do
    provision_state="$(docker exec "$name" cat /data/status/provisioning.json 2>/dev/null || true)"
    if [[ "$provision_state" == *'"complete"'* ]]; then
      echo "Automatic first-run provisioning completed"
      break
    fi
    if [[ "$provision_state" == *'"failed"'* ]]; then
      echo "Automatic provisioning reported failure" >&2
      return 1
    fi
    sleep 2
  done
  [[ "$provision_state" == *'"complete"'* ]] || { echo "Automatic provisioning timeout" >&2; return 1; }

  # This is the actual root-only queue collector, not mock data. Only
  # sanitized results are made readable to the non-root ingress dashboard.
  docker exec "$name" /bin/media-stack-overview --once
  docker exec "$name" cat /data/status/overview.json |
    python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["schema"]==1; assert set(d["services"])=={"sonarr","radarr"}; assert all(x["state"]=="ok" for x in d["services"].values()),d; print("Read-only queue snapshot: both arr APIs available")'
  docker exec --user 2107:2107 "$name" sh -ec '
    test -r /data/status/overview.json
    test -r /data/status/provisioning.json
    ! test -r /data/internal/sonarr.key
    ! test -r /data/internal/radarr.key
    ! test -r /data/internal/jellyfin.admin-password
    ! test -r /data/options.json
    # The dashboard shares the media group, but MUST NOT read other app
    # databases, API keys or the stored qBittorrent WebUI password hash.
    ! test -x /data/sonarr
    ! test -r /data/sonarr/config.xml
    ! test -x /data/radarr
    ! test -x /data/seerr
    ! test -r /data/qbittorrent/qBittorrent/config/qBittorrent.conf
    ! test -w /media/media-stack/downloads
    ! test -w /media/media-stack/movies
    ! test -w /media/media-stack/tv
  '
  # Regression: if the parent media-stack directory is created implicitly
  # with root:root + umask 0027, none of these service users can traverse it.
  for uid in 2101 2102 2104 2105; do
    docker exec --user "$uid:2100" "$name" sh -ec '
      test -x /media/media-stack
      test -w /media/media-stack/downloads
      test -w /media/media-stack/movies
      test -w /media/media-stack/tv
      mkdir /media/media-stack/downloads/.media-stack-write-probe-$$
      rmdir /media/media-stack/downloads/.media-stack-write-probe-$$
    '
  done
  echo 'Non-root services can traverse and write the shared media directories'
  docker exec "$name" sh -ec '
    test "$(stat -c %u:%g:%a /media/media-stack)" = "0:2100:2775"
    test "$(cat /media/media-stack/movies/preexisting.txt)" = "existing media is preserved"
  '
  echo 'Legacy root:root parent migrated without modifying pre-existing media'
  docker exec --user 2101:2100 "$name" sh -ec '
    test -r /data/sonarr/config.xml
    ! test -x /data/radarr
    ! test -x /data/jellyfin
  '
  echo "Ingress and service accounts cannot traverse one another's private state"
  curl -fsS --max-time 6 -H 'X-Forwarded-Host: dawnha.local:8123' http://127.0.0.1:18099/ |
    python3 -c 'import sys; h=sys.stdin.read(); assert "Download activity" in h and "Movie downloads" in h and "TV downloads" in h; assert h.count("class=\"launch\"") == 6; assert "http://dawnha.local:5055/" in h; assert "http://dawnha.local:8096/web/" in h; print("HA ingress activity and six LAN/Tailscale launch links rendered")'

  # Verify persisted first-run onboarding and cross-service API configuration.
  curl -fsS --max-time 5 "http://127.0.0.1:15055/api/v1/settings/public" |
    python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["initialized"] is True, d; print("Seerr initialized")'

  # Even though HAOS does not publish the component port by default, a
  # future opt-in must not silently expose qBittorrent without a login.
  local qbit_unauth_status
  qbit_unauth_status="$(curl -sS --max-time 8 -o /dev/null -w '%{http_code}' \
    -H 'Host: 127.0.0.1:8080' \
    -H 'Referer: http://127.0.0.1:8080' \
    http://127.0.0.1:18080/api/v2/app/version)"
  [[ "$qbit_unauth_status" == 401 || "$qbit_unauth_status" == 403 ]] || {
    echo "qBittorrent unauthenticated API unexpectedly returned $qbit_unauth_status" >&2
    return 1
  }

  # A configured download client is not necessarily a working one. Verify
  # the actual qBittorrent WebUI login, including its session cookie and a
  # protected API call; Arrsenal provisioning alone can mask auth regressions.
  local qbit_password qbit_status qbit_cookies
  qbit_password="$(docker exec "$name" cat /data/internal/qbittorrent.password)"
  qbit_cookies="$test_dir/qbit-cookies.txt"
  # The test publishes container :8080 on host :18080. Host and Referer
  # must identify the server's configured port or its CSRF check rejects
  # even correct credentials. v5 succeeds with HTTP 204 (no body); v4
  # succeeds with HTTP 200/Ok. and returns 200/Fails. on invalid login.
  qbit_status="$(curl -sS --max-time 8 -c "$qbit_cookies" \
    -H 'Host: 127.0.0.1:8080' \
    -H 'Referer: http://127.0.0.1:8080' \
    -o "$test_dir/qbit-login.txt" -w '%{http_code}' \
    --data-urlencode 'username=admin' \
    --data-urlencode "password=$qbit_password" \
    http://127.0.0.1:18080/api/v2/auth/login)"
  [[ "$qbit_status" == 200 || "$qbit_status" == 204 ]] &&
    ! grep -q '^Fails' "$test_dir/qbit-login.txt" || {
      echo "qBittorrent login rejected stored credentials (HTTP $qbit_status)" >&2
      return 1
    }
  # qBittorrent 5.3 names the cookie QBT_SID_<port>; older builds use SID.
  grep -Eq $'\t(SID|QBT_SID_[0-9]+)\t' "$qbit_cookies" || {
    echo 'qBittorrent did not issue a recognized session cookie' >&2
    return 1
  }
  curl -fsS --max-time 8 -b "$qbit_cookies" \
    -H 'Host: 127.0.0.1:8080' \
    -H 'Referer: http://127.0.0.1:8080' \
    http://127.0.0.1:18080/api/v2/app/version > /dev/null
  echo 'qBittorrent: stored credentials authenticate and protected API works'

  # Exercise Sonarr/Radarr's own connection tests, not just the presence of
  # download-client records. A successful HTTP result is necessary, although
  # some *arr versions defer individual test outcomes to health/diagnostics.
  for spec in "sonarr:18989" "radarr:17878"; do
    IFS=: read -r service port <<< "$spec"
    local key
    key="$(docker exec "$name" cat "/data/internal/$service.key")"
    curl -fsS --max-time 30 -X POST -H "X-Api-Key: $key" \
      "http://127.0.0.1:$port/api/v3/downloadclient/testall" > /dev/null || {
      echo "$service: download client connection test request failed" >&2
      return 1
    }
    echo "$service: download client connection test requested"
  done

  local prowlarr_key sonarr_key radarr_key
  prowlarr_key="$(docker exec "$name" cat /data/internal/prowlarr.key)"
  sonarr_key="$(docker exec "$name" cat /data/internal/sonarr.key)"
  radarr_key="$(docker exec "$name" cat /data/internal/radarr.key)"

  curl -fsS --max-time 6 -H "X-Api-Key: $prowlarr_key" \
    http://127.0.0.1:19696/api/v1/applications |
    python3 -c 'import json,sys; names={a["name"] for a in json.load(sys.stdin)}; assert {"Sonarr","Radarr"} <= names, names; print("Prowlarr: both arr connections")'

  # Form logins are initialized from the same Supervisor password.
  for spec in "sonarr:18989:v3" "radarr:17878:v3" "prowlarr:19696:v1"; do
    IFS=: read -r service port api <<< "$spec"
    local key
    key="$(docker exec "$name" cat "/data/internal/$service.key")"
    curl -fsS --max-time 8 -H "X-Api-Key: $key" \
      "http://127.0.0.1:$port/api/$api/config/host" |
      python3 -c 'import json,sys; x=json.load(sys.stdin); assert x["username"] == "admin", "Form admin account missing"; print("Forms web login configured")'
  done

  for spec in "sonarr:18989:tv" "radarr:17878:movies"; do
    IFS=: read -r service port category <<< "$spec"
    local key
    if [[ "$service" == sonarr ]]; then key="$sonarr_key"; else key="$radarr_key"; fi
    curl -fsS --max-time 6 -H "X-Api-Key: $key" "http://127.0.0.1:$port/api/v3/downloadclient" |
      python3 -c 'import json,sys; names={a["name"] for a in json.load(sys.stdin)}; assert "qBittorrent" in names, names; print("arr: qBittorrent configured")'
    curl -fsS --max-time 6 -H "X-Api-Key: $key" "http://127.0.0.1:$port/api/v3/rootfolder" |
      python3 -c "import json,sys; p={a['path'] for a in json.load(sys.stdin)}; assert '/media/media-stack/$category' in p,p; print('arr: shared library root configured')"
  done
}

test_service_restart() {
  # runit must recover an unexpectedly killed child, not merely a clean
  # container restart. Verify that Sonarr retains access to its API key.
  local old_pid new_pid key status attempt
  old_pid="$(docker exec "$name" sv status /etc/service/sonarr |
    sed -nE 's/.*\(pid ([0-9]+)\).*/\1/p')"
  [[ "$old_pid" =~ ^[0-9]+$ ]] || { echo 'Could not find supervised Sonarr PID' >&2; return 1; }
  docker exec "$name" sv kill /etc/service/sonarr
  key="$(docker exec "$name" cat /data/internal/sonarr.key)"
  for attempt in $(seq 1 40); do
    new_pid="$(docker exec "$name" sv status /etc/service/sonarr |
      sed -nE 's/.*\(pid ([0-9]+)\).*/\1/p')"
    if [[ "$new_pid" =~ ^[0-9]+$ && "$new_pid" != "$old_pid" ]]; then
      status="$(curl -sS --max-time 3 -o /dev/null -w '%{http_code}' \
        -H "X-Api-Key: $key" http://127.0.0.1:18989/api/v3/system/status || true)"
      if [[ "$status" == 200 ]]; then
        echo 'runit restarted a killed Sonarr process with working API authentication'
        return 0
      fi
    fi
    sleep 1
  done
  echo 'Sonarr failed to recover after unexpected child termination' >&2
  return 1
}

# Deliberately omit the bind mount: startup must fail before media directories
# or download data can be created inside the disposable container overlay.
if docker run --rm --mount "type=bind,src=$test_dir/data,dst=/data" "$IMAGE_TAG" \
    > "$test_dir/unmounted.log" 2>&1; then
  echo "Image started without a persistent media mount" >&2
  exit 1
fi
grep -q 'Persistent media volume must be mounted' "$test_dir/unmounted.log" || {
  echo "Missing media mount did not produce the expected diagnostic" >&2
  exit 1
}
echo "Missing /media mount fails closed"

# Simulate existing shared storage that is mounted but inaccessible to the
# non-root service accounts. The app must diagnose it before launching.
chmod 700 "$test_dir/media"
if docker run --rm \
    --mount "type=bind,src=$test_dir/data,dst=/data" \
    --mount "type=bind,src=$test_dir/media,dst=/media/media-stack" \
    "$IMAGE_TAG" > "$test_dir/inaccessible.log" 2>&1; then
  echo "Image started with inaccessible media directories" >&2
  exit 1
fi
grep -q 'is not writable by' "$test_dir/inaccessible.log" || {
  echo "Inaccessible media mount did not produce the expected diagnostic" >&2
  exit 1
}
chmod 755 "$test_dir/media"
echo "Inaccessible /media folders fail closed"

# Reproduce the *real* upgrade path from 0.1.1: the three leaf directories
# were root:media/2775 but their parent was implicitly root:root/0750.
# An uninstall removes /data but leaves the media share untouched. This
# layout must be migrated before the service-UID write-access checks.
docker run --rm --entrypoint /bin/sh \
    --mount "type=bind,src=$test_dir/media,dst=/media/media-stack" \
    "$IMAGE_TAG" -ec '
  mkdir -p /media/media-stack/downloads /media/media-stack/movies /media/media-stack/tv
  printf "existing media is preserved" > /media/media-stack/movies/preexisting.txt
  for folder in downloads movies tv; do
    chown 0:2100 "/media/media-stack/$folder"
    chmod 2775 "/media/media-stack/$folder"
  done
  chown 0:0 /media/media-stack
  chmod 0750 /media/media-stack
'
echo "Seeded legacy root:root/0750 parent with root:media/2775 children"

start
check
# Assert the HA-first case works without any user-entered password.
if [[ "${MEDIA_STACK_TEST_WITH_ADMIN_PASSWORD:-false}" != "true" ]]; then
  ! grep -q 'admin_password' "$test_dir/data/options.json"
  echo "HA ingress first install: no administrator password required"
fi
test_wiring
test_service_restart
docker exec "$name" sh -ec '
  test -s /usr/share/licenses/media-stack/Arrsenal-MIT.txt
  test -s /data/internal/sonarr.key
  test -s /data/internal/radarr.key
  test -s /data/internal/prowlarr.key
  test -s /data/internal/qbittorrent.password
  test -s /data/qbittorrent/qBittorrent/config/qBittorrent.conf
  test -d /media/media-stack/movies
  test -d /media/media-stack/tv
  test -d /media/media-stack/downloads
'
before="$(docker exec "$name" sha256sum /data/internal/sonarr.key /data/internal/radarr.key /data/internal/prowlarr.key)"
docker stop --time 25 "$name"
docker rm "$name"
start
check
test_wiring
after="$(docker exec "$name" sha256sum /data/internal/sonarr.key /data/internal/radarr.key /data/internal/prowlarr.key)"
[[ "$before" == "$after" ]] || { echo "API keys changed after recreation" >&2; exit 1; }
echo "Persistent identities preserved across full-container recreation"
