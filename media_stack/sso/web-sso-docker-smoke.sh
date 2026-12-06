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

# Explicitly bind each HA user's Web session to the *same* household profile
# previously used by their native TV/phone via Quick Connect. Linking requires
# a fresh trusted HA identity and a one-use, purpose-bound form token.
link_form() {
  local owner="$1" target="$2" page csrf
  page="$(HA_TEST_USER="$owner" client "http://$name:8099/jellyfin/pair")"
  csrf="$(printf '%s' "$page" | python3 -c 'import re,sys; p=sys.stdin.read(); ids=re.findall(r"name=\"csrf\" value=\"([^\"]+)\"", p); assert len(ids)==3, "missing self-link form"; print(ids[2])')"
  printf '%s' "$csrf"
}
link_post() {
  local owner="$1" key="$2" csrf="$3"
  HA_TEST_USER="$owner" client -X POST -H 'Origin: https://dawnha.local:8123'     -H 'Content-Type: application/x-www-form-urlencoded'     --data-urlencode "csrf=$csrf" --data-urlencode 'action=web-link'     --data-urlencode "profile=$key" "http://$name:8099/jellyfin/pair"
}

alice_csrf="$(link_form 'ha-web-alice' "$alice_key")"
# An HA ID cannot use another account's CSRF token. Even with a fresh token,
# the broker refuses a different creator's profile.
wrong_csrf="$(HA_TEST_USER=ha-web-bob client -X POST -H 'Origin: https://dawnha.local:8123'   -H 'Content-Type: application/x-www-form-urlencoded'   --data-urlencode "csrf=$alice_csrf" --data-urlencode 'action=web-link'   --data-urlencode "profile=$alice_key" -o /dev/null -w '%{http_code}'   "http://$name:8099/jellyfin/pair")"
[[ "$wrong_csrf" == 403 ]] || { echo "Cross-HA-user link CSRF accepted: $wrong_csrf"; exit 1; }
bob_csrf="$(link_form 'ha-web-bob' "$bob_key")"
impersonation="$(HA_TEST_USER=ha-web-bob client -X POST -H 'Origin: https://dawnha.local:8123'   -H 'Content-Type: application/x-www-form-urlencoded'   --data-urlencode "csrf=$bob_csrf" --data-urlencode 'action=web-link'   --data-urlencode "profile=$alice_key" -o /dev/null -w '%{http_code}'   "http://$name:8099/jellyfin/pair")"
[[ "$impersonation" == 503 ]] || { echo "Other household user claimed Alice: $impersonation"; exit 1; }
[[ "$(link_post 'ha-web-alice' "$alice_key" "$(link_form 'ha-web-alice' "$alice_key")")" == *'Web profile linked'* ]] || {
  echo 'Could not explicitly link Alice native playback to HA Web'; exit 1;
}
# Linking immediately invalidates the previous Web-only bearer, not only
# after policy TTL, and still never exposes a Jellyfin credential in HTML.
stale="$(HA_TEST_USER=ha-web-alice client -o /dev/null -w '%{http_code}'   "http://$name:8099/jellyfin/Users/Me")"
[[ "$stale" == 401 ]] || { echo "Old Web bearer survived profile link: HTTP $stale"; exit 1; }
[[ "$(link_post 'ha-web-bob' "$bob_key" "$(link_form 'ha-web-bob' "$bob_key")")" == *'Web profile linked'* ]] || {
  echo 'Could not explicitly link Bob native playback to HA Web'; exit 1;
}
web_alice="$(web_sign_in 'ha-web-alice')"
web_bob="$(web_sign_in 'ha-web-bob')"
printf '%s' "$web_alice" | python3 -c '
import json,sys
j=json.load(sys.stdin)
assert j["UserId"].replace("-", "").lower()==sys.argv[1].replace("-", "").lower()
assert j["AccessToken"]=="ha-managed-jellyfin-session-v1"
' "$alice_id"
printf '%s' "$web_bob" | python3 -c '
import json,sys
j=json.load(sys.stdin)
assert j["UserId"].replace("-", "").lower()==sys.argv[1].replace("-", "").lower()
assert j["AccessToken"]=="ha-managed-jellyfin-session-v1"
' "$bob_id"
web_links="$(docker exec "$name" cat /data/internal/jellyfin.web-links.json)"
printf '%s' "$web_links" | python3 -c '
import json,sys
j=json.load(sys.stdin)
assert j["version"]==1
assert sorted((link["ha_id"],link["profile_key"]) for link in j["links"])==sorted([("ha-web-alice",sys.argv[1]),("ha-web-bob",sys.argv[2])])
assert "AccessToken" not in str(j) and "Password" not in str(j)
' "$alice_key" "$bob_key"
for spec in "ha-web-alice:$alice_id" "ha-web-bob:$bob_id"; do
  IFS=: read -r ha_id uid <<< "$spec"
  identity="$(web_get "$ha_id" 'Users/Me')"
  printf '%s' "$identity" | python3 -c 'import json,sys; u=json.load(sys.stdin); assert u["Id"].replace("-","").lower()==sys.argv[1].replace("-","").lower(); assert u["Policy"]["IsAdministrator"] is False' "$uid"
done

# Requesting another user's Jellyfin path or recommendation selector must
# never bypass the HA identity bound by the root-owned Web broker. Each path
# pins its own expected refusal code: 401 where the broker /authorize
# subrequest denies the cross-user selector, 403 where the nginx bad-query
# gate refuses percent-encoded query keys before auth (nginx.conf:53
# $jellyfin_bad_query map, jellyfin-ingress.conf:77 return 403). That 403 is
# deliberate ingress hardening, not a regression.
for spec in "Users/$bob_id:401" \
            "Movies/Recommendations?UserId=$bob_id:401" \
            "Movies/Recommendations?user%49d=$bob_id:403" \
            "Movies/Recommendations?UserId=$alice_id&UserId=$bob_id:401"; do
  IFS=: read -r path expected <<< "$spec"
  response="$(HA_TEST_USER=ha-web-alice client -w '\n%{http_code}' \
    "http://$name:8099/jellyfin/$path")"
  refused="${response##*$'\n'}"
  [[ "$refused" == "$expected" ]] || {
    echo "Cross-profile userId selector mis-refused: $path ($refused, expected $expected)"; exit 1;
  }
  # A refusal must also stay silent: the (bounded) body may not echo the
  # target user's id or any credential/session marker. Slice the already
  # captured variable instead of piping into head: under set -euo pipefail,
  # printf feeding a closed head dies of SIGPIPE (141) once a body exceeds
  # the 64KB pipe buffer, failing the suite spuriously.
  body="${response%$'\n'*}"
  body="${body:0:2048}"
  [[ "$body" != *"$bob_id"* ]] || {
    echo "Cross-profile refusal leaked target user id: $path"; exit 1;
  }
  [[ "$(printf '%s' "$body" | grep -icE 'access.?token|x-emby-token|x-api-key|mediabrowser|jellyfin-session')" == 0 ]] || {
    echo "Cross-profile refusal leaked credential/session marker: $path"; exit 1;
  }
done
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
  printf '%s' "$alice_data" | python3 -c 'import json,sys; assert json.load(sys.stdin)["Played"] is True'
  printf '%s' "$bob_data" | python3 -c 'import json,sys; assert json.load(sys.stdin)["Played"] is False'
  # Native Bob pauses a movie. The Web account should see precisely the same
  # resume ticks, while Alice's other account stays unaffected.
  native -X POST -H "Authorization: $bob_auth, Token=\"$bob_token\"" \
    -H 'Content-Type: application/json' \
    --data-binary '{"PlaybackPositionTicks":5000000,"Played":false,"IsFavorite":true}' \
    "http://$name:8096/UserItems/$media_id/UserData" >/dev/null
  bob_web="$(web_get 'ha-web-bob' "UserItems/$media_id/UserData")"
  alice_web="$(web_get 'ha-web-alice' "UserItems/$media_id/UserData")"
  printf '%s' "$bob_web" | python3 -c 'import json,sys; u=json.load(sys.stdin); assert u["PlaybackPositionTicks"]==5000000; assert u["IsFavorite"] is True'
  printf '%s' "$alice_web" | python3 -c 'import json,sys; u=json.load(sys.stdin); assert u["Played"] is True; assert u["PlaybackPositionTicks"]!=5000000; assert u["IsFavorite"] is False'
  # Reverse direction: Web Alice's resume/favorite update appears immediately
  # on her separately paired native TV (same Jellyfin user ID).
  HA_TEST_USER=ha-web-alice client -X POST -H 'Origin: https://dawnha.local:8123' \
    -H 'Content-Type: application/json' \
    --data-binary '{"PlaybackPositionTicks":3500000,"IsFavorite":true,"Played":false}' \
    "http://$name:8099/jellyfin/UserItems/$media_id/UserData" >/dev/null
  alice_native="$(native -H "Authorization: $alice_auth, Token=\"$alice_token\"" \
    "http://$name:8096/UserItems/$media_id/UserData")"
  printf '%s' "$alice_native" | python3 -c 'import json,sys; u=json.load(sys.stdin); assert u["PlaybackPositionTicks"]==3500000; assert u["IsFavorite"] is True; assert u["Played"] is False'
  # Both the native client and the Web proxy use the same account-dependent
  # Jellyfin movie recommendations endpoint; content can legitimately be [].
  native_recs="$(native -H "Authorization: $alice_auth, Token=\"$alice_token\"" \
    "http://$name:8096/Movies/Recommendations?UserId=$alice_id")"
  web_recs="$(web_get 'ha-web-alice' "Movies/Recommendations?UserId=$alice_id")"
  printf '%s' "$native_recs" | python3 -c 'import json,sys; assert isinstance(json.load(sys.stdin),list)'
  [[ "$native_recs" == "$web_recs" ]] || { echo 'Web/native recommendations changed despite identical Jellyfin identity'; exit 1; }
fi

echo 'HA Web ingress isolation passed: no browser bearer; two non-admin users and per-user watched state'

# Web unlink should end only Alice's transient HA Web session. The native
# Alice TV token and all of its watch/resume state must survive unchanged.
unlink_page="$(HA_TEST_USER=ha-web-alice client "http://$name:8099/jellyfin/pair")"
unlink_csrf="$(printf '%s' "$unlink_page" | python3 -c 'import re,sys; forms=re.findall(r"name=\"csrf\" value=\"([^\"]+)\"",sys.stdin.read()); assert len(forms)==4; print(forms[3])')"
wrong_unlink="$(HA_TEST_USER=ha-web-bob client -X POST -H 'Origin: https://dawnha.local:8123' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "csrf=$unlink_csrf" --data-urlencode 'action=web-unlink' \
  -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/pair")"
[[ "$wrong_unlink" == 403 ]] || { echo "Cross-user Web unlink accepted: $wrong_unlink"; exit 1; }
unlink_page="$(HA_TEST_USER=ha-web-alice client "http://$name:8099/jellyfin/pair")"
unlink_csrf="$(printf '%s' "$unlink_page" | python3 -c 'import re,sys; forms=re.findall(r"name=\"csrf\" value=\"([^\"]+)\"",sys.stdin.read()); assert len(forms)==4; print(forms[3])')"
origin_unlink="$(HA_TEST_USER=ha-web-alice client -X POST -H 'Origin: https://attacker.invalid' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "csrf=$unlink_csrf" --data-urlencode 'action=web-unlink' \
  -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/pair")"
[[ "$origin_unlink" == 403 ]] || { echo "Cross-origin Web unlink accepted: $origin_unlink"; exit 1; }
unlinked="$(HA_TEST_USER=ha-web-alice client -X POST -H 'Origin: https://dawnha.local:8123' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "csrf=$unlink_csrf" --data-urlencode 'action=web-unlink' \
  "http://$name:8099/jellyfin/pair")"
[[ "$unlinked" == *'Web profile disconnected'* ]] || { echo 'Web profile unlink failed'; exit 1; }
replay_unlink="$(HA_TEST_USER=ha-web-alice client -X POST -H 'Origin: https://dawnha.local:8123' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "csrf=$unlink_csrf" --data-urlencode 'action=web-unlink' \
  -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/pair")"
[[ "$replay_unlink" == 403 ]] || { echo 'Unlink CSRF replay accepted'; exit 1; }
stale="$(HA_TEST_USER=ha-web-alice client -o /dev/null -w '%{http_code}' \
  "http://$name:8099/jellyfin/Users/Me")"
[[ "$stale" == 401 ]] || { echo "Unlinked Web session still active: $stale"; exit 1; }
restored="$(web_sign_in 'ha-web-alice')"
printf '%s' "$restored" | python3 -c 'import json,sys; j=json.load(sys.stdin); assert j["UserId"].replace("-", "").lower()==sys.argv[1].replace("-", "").lower(); assert j["UserId"]!=sys.argv[2]' "$web_alice_id" "$alice_id"
restored_links="$(docker exec "$name" cat /data/internal/jellyfin.web-links.json)"
printf '%s' "$restored_links" | python3 -c 'import json,sys; j=json.load(sys.stdin); assert j["links"] == [{"ha_id":"ha-web-bob", "profile_key":sys.argv[1]}]' "$bob_key"
alice_native="$(native -H "Authorization: $alice_auth, Token=\"$alice_token\"" \
  "http://$name:8096/UserItems/$media_id/UserData")"
printf '%s' "$alice_native" | python3 -c 'import json,sys; u=json.load(sys.stdin); assert u["PlaybackPositionTicks"]==3500000; assert u["IsFavorite"] is True'
bob_still="$(web_get 'ha-web-bob' 'Users/Me')"
printf '%s' "$bob_still" | python3 -c 'import json,sys; assert json.load(sys.stdin)["Id"].replace("-", "").lower()==sys.argv[1].replace("-", "").lower()' "$bob_id"
echo 'Jellyfin Web unlink preserved native progress, rejected cross-user attempts, revoked HA Web session'
