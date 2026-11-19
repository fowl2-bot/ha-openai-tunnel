#!/usr/bin/env bash
# Sourced by the full disposable media/sso smoke after native pairing checks.
# No actual HAOS, credentials, or media library is touched.
set -euo pipefail

web_sign_in() {
  local user="$1"
  HA_TEST_USER="$user" client -X POST -H 'Origin: https://dawnha.local:8123' \
    -H 'Content-Type: application/json' \
    --data-binary '{"deviceId":"ha-ci-web-device-123"}' \
    "http://$name:8099/jellyfin/sso-token"
}

web_alice="$(web_sign_in 'ha-web-alice')"
web_bob="$(web_sign_in 'ha-web-bob')"
web_alice_id="$(printf '%s' "$web_alice" | python3 -c 'import json,sys; j=json.load(sys.stdin); assert j["AccessToken"]=="ha-managed-jellyfin-session-v1"; print(j["UserId"])')"
web_bob_id="$(printf '%s' "$web_bob" | python3 -c 'import json,sys; j=json.load(sys.stdin); assert j["AccessToken"]=="ha-managed-jellyfin-session-v1"; print(j["UserId"])')"
[[ "$web_alice_id" != "$web_bob_id" && "$web_alice_id" != "$viewer" && "$web_bob_id" != "$viewer" ]] || {
  echo 'HA Web identities shared or unexpectedly reused native viewer identity'; exit 1;
}
# Persisted records cannot contain a native token or password, and cannot
# change when an existing HA identity returns.
web_state="$(docker exec "$name" cat /data/internal/jellyfin.web-users.json)"
printf '%s' "$web_state" | python3 -c 'import json,sys; j=json.load(sys.stdin); assert j["version"]==1; assert len(j["users"])==3; assert all(set(u)=={"ha_id","id","name"} for u in j["users"])'
[[ "$web_state" != *'AccessToken'* && "$web_state" != *'Password'* ]] || {
  echo 'Web account credentials leaked to persistent state'; exit 1;
}
web_alice_return="$(web_sign_in 'ha-web-alice')"
printf '%s' "$web_alice_return" | python3 -c 'import json,sys; assert json.load(sys.stdin)["UserId"]==sys.argv[1]' "$web_alice_id"

web_get() {
  local user="$1" path="$2"
  HA_TEST_USER="$user" client "http://$name:8099/jellyfin/$path"
}
for spec in "ha-web-alice:$web_alice_id" "ha-web-bob:$web_bob_id"; do
  IFS=: read -r ha_id jellyfin_uid <<< "$spec"
  identity="$(web_get "$ha_id" 'Users/Me')"
  printf '%s' "$identity" | python3 -c '
import json,sys
u=json.load(sys.stdin)
assert u["Id"].replace("-", "").lower()==sys.argv[1].replace("-", "").lower()
assert u["Policy"]["IsAdministrator"] is False and u["Policy"]["IsDisabled"] is False
' "$jellyfin_uid"
done

# Reusing Alice's browser placeholder after switching HA identity must NOT
# give Alice's Jellyfin session. The server only trusts Supervisor's ID.
wrong_user="$(HA_TEST_USER=ha-not-signed-in client \
  -H 'Authorization: MediaBrowser Client="Jellyfin Web", Device="Spoof", DeviceId="ha-ci-device", Version="12", Token="ha-managed-jellyfin-session-v1"' \
  -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/Users/Me")"
[[ "$wrong_user" == 401 ]] || { echo "Unknown HA user could use stale Web session: HTTP $wrong_user"; exit 1; }

# An administrator bearer submitted by malicious HTML must never be forwarded
# to Jellyfin: every proxied identity remains the authenticated HA playback user.
spoofed="$(HA_TEST_USER=ha-web-alice client \
  -H "Authorization: MediaBrowser Client=\"Admin\", Device=\"Attempt\", DeviceId=\"spoof\", Version=\"1\", Token=\"$admin_access\"" \
  -H "X-Emby-Token: $admin_access" -H "X-Api-Key: $admin_access" \
  "http://$name:8099/jellyfin/Users/Me?api_key=$admin_access")"
printf '%s' "$spoofed" | python3 -c '
import json,sys
u=json.load(sys.stdin)
assert u["Id"].replace("-", "").lower()==sys.argv[1].replace("-", "").lower()
assert u["Policy"]["IsAdministrator"] is False
' "$web_alice_id"
for path in '__media_stack_jellyfin_auth' 'jellyfin/Users/AuthenticateByName'; do
  code="$(HA_TEST_USER=ha-web-alice client -o /dev/null -w '%{http_code}' "http://$name:8099/$path")"
  [[ "$code" == 403 || "$code" == 404 ]] || { echo "Internal/native login endpoint visible: HTTP $code"; exit 1; }
done
for path in 'Users/Me?api_key=a&api_key=b' 'users/authenticatebyname'; do
  code="$(HA_TEST_USER=ha-web-alice client -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/$path")"
  [[ "$code" == 403 ]] || { echo "Auth bypass accepted via $path: HTTP $code"; exit 1; }
done
bad_origin="$(HA_TEST_USER=ha-web-alice client -X POST -H 'Origin: https://attacker.invalid' \
  -H 'Content-Type: application/json' --data-binary '{"deviceId":"ha-ci-web-device-123"}' \
  -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/sso-token")"
[[ "$bad_origin" == 403 ]] || { echo "Cross-origin Jellyfin Web bootstrap allowed: $bad_origin"; exit 1; }

# Query-string keys are stripped before arriving at Jellyfin; Web clients may
# include a non-secret marker in media URL query strings without bypassing HA.
if [[ -n "$media_id" ]]; then
  for origin in 'https://attacker.invalid' ''; do
    headers=()
    [[ -z "$origin" ]] || headers=(-H "Origin: $origin")
    status="$(HA_TEST_USER=ha-web-alice client -X POST "${headers[@]}" -o /dev/null \
      -w '%{http_code}' "http://$name:8099/jellyfin/UserPlayedItems/$media_id")"
    [[ "$status" == 403 ]] || { echo "Cross-origin Web API mutation accepted: $status"; exit 1; }
  done
  alice_data="$(web_get 'ha-web-alice' "UserItems/$media_id/UserData")"
  bob_data="$(web_get 'ha-web-bob' "UserItems/$media_id/UserData")"
  printf '%s' "$alice_data" | python3 -c 'import json,sys; assert json.load(sys.stdin).get("Played") is False'
  printf '%s' "$bob_data" | python3 -c 'import json,sys; assert json.load(sys.stdin).get("Played") is False'
  HA_TEST_USER=ha-web-alice client -X POST -H 'Origin: https://dawnha.local:8123' -o /dev/null \
    "http://$name:8099/jellyfin/UserPlayedItems/$media_id"
  alice_data="$(web_get 'ha-web-alice' "UserItems/$media_id/UserData")"
  bob_data="$(web_get 'ha-web-bob' "UserItems/$media_id/UserData")"
  printf '%s' "$alice_data" | python3 -c 'import json,sys; assert json.load(sys.stdin)["Played"] is True'
  printf '%s' "$bob_data" | python3 -c 'import json,sys; assert json.load(sys.stdin)["Played"] is False'
fi

echo 'HA Web ingress isolation passed: no browser bearer; two non-admin users and per-user watched state'
