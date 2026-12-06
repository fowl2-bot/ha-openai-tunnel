#!/usr/bin/env bash
# Sourced by smoke-test.sh after the disposable real Jellyfin 12 server starts.
# Uses only HA mock-ingress + Jellyfin's native Quick Connect + playback APIs.
# Inherited variables: name, net, root, auth and client().
# Shell xtrace MUST remain disabled: redeemed native tokens are test secrets.
set -euo pipefail

native() {
  docker run --rm --network "$net" --ip 172.30.32.4 docker.io/curlimages/curl:8.16.0 \
    --noproxy '*' -fsS --max-time 12 "$@"
}

admin_secret="$(docker exec "$name" cat /data/internal/jellyfin.admin-password)"
admin_json="$(native -X POST -H 'Content-Type: application/json' \
  -H 'Authorization: MediaBrowser Client="Media Stack CI", Device="CI Internal", DeviceId="ci-admin-only", Version="1.0"' \
  --data-binary "{\"Username\":\"admin\",\"Pw\":\"$admin_secret\"}" \
  "http://$name:8096/Users/AuthenticateByName")"
admin_access="$(printf '%s' "$admin_json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["AccessToken"])')"
unset admin_secret admin_json
client_auth='MediaBrowser Client="Media Stack CI", Device="Native profile test", DeviceId="ci-native-profiles", Version="1.0"'
# The administrator token used by SSO was issued to this exact device ID.
browser_auth='MediaBrowser Client="Media Stack CI", Device="CI Internal", DeviceId="ci-admin-only", Version="1.0"'
alice_auth='MediaBrowser Client="Jellyfin TV", Device="Alice TV", DeviceId="ci-tv-alice-12345", Version="1.0"'
bob_auth='MediaBrowser Client="Jellyfin iOS", Device="Bob phone", DeviceId="ci-phone-bob-12345", Version="1.0"'

create_household() {
  local label="$1" owner="$2" form csrf operation content status attempt row
  # One durable operation ID per profile attempt, exactly like the browser
  # form's hidden field: creation is idempotent and recoverable by operation
  # ID, so every retry of this attempt MUST reuse the same token.
  operation="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  for attempt in 1 2 3; do
    form="$(HA_TEST_USER="$owner" client "http://$name:8099/jellyfin/pair")"
    csrf="$(printf '%s' "$form" | python3 -c 'import re,sys; xs=re.findall(r"name=\"csrf\" value=\"([a-zA-Z0-9_-]+)\"",sys.stdin.read()); assert len(xs)==2; print(xs[1])')"
    content="$(HA_TEST_USER="$owner" client -X POST -H 'Origin: https://dawnha.local:8123' \
      -H 'Content-Type: application/x-www-form-urlencoded' \
      --data-urlencode "csrf=$csrf" --data-urlencode "action=create" \
      --data-urlencode "name=$label" --data-urlencode "operation=$operation" \
      -w '\n%{http_code}' "http://$name:8099/jellyfin/pair")"
    status="${content##*$'\n'}"
    content="${content%$'\n'*}"
    if [[ "$status" == 200 ]]; then
      break
    fi
    if [[ "$status" != 503 || "$attempt" == 3 ]]; then
      {
        echo "Failed to create household profile $label (HTTP $status, attempt $attempt)"
        printf '%s' "$content" | head -c 400
        echo
      } >&2
      exit 1
    fi
    sleep 2
  done
  [[ "$content" == *'Profile created'* ]] || {
    {
      echo "Household profile $label creation not confirmed (HTTP $status)"
      printf '%s' "$content" | head -c 400
      echo
    } >&2
    exit 1
  }
  row="$(docker exec "$name" cat /data/internal/jellyfin.profiles.json)"
  printf '%s' "$row" | python3 -c 'import json,sys; j=json.load(sys.stdin); p=next(x for x in j["profiles"] if x["name"]==sys.argv[1]); print(p["key"]+" "+p["id"])' "$label"
}

# Assertions for unauthorised HA identities, malformed form fields and
# unknown profile keys never mutate existing identities.
form="$(client "http://$name:8099/jellyfin/pair")"
csrf="$(printf '%s' "$form" | python3 -c 'import re,sys; print(re.search(r"name=\"csrf\" value=\"([a-zA-Z0-9_-]+)\"",sys.stdin.read()).group(1))')"
cross_user="$(HA_TEST_USER=another-ha-admin client -o /dev/null -w '%{http_code}' \
  -X POST -H 'Origin: https://dawnha.local:8123' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "csrf=$csrf" --data-urlencode "action=pair" \
  --data-urlencode 'profile=shared' --data-urlencode 'code=123456' \
  "http://$name:8099/jellyfin/pair")"
[[ "$cross_user" == 403 ]] || { echo 'Cross-HA-admin CSRF pairing was accepted'; exit 1; }

household_out="$(create_household 'Alice' 'ha-web-alice')" || exit $?
read -r alice_key alice_id <<< "$household_out"
household_out="$(create_household 'Bob' 'ha-web-bob')" || exit $?
read -r bob_key bob_id <<< "$household_out"
unset household_out
[[ "$alice_id" != "$bob_id" && "$alice_id" != "$viewer" && "$bob_id" != "$viewer" ]] || {
  echo 'Provisioned profiles must be three different Jellyfin accounts'; exit 1;
}

pair_household() {
  local key="$1" expected_id="$2" device="$3" native_auth="$4" code secret form csrf response redeemed
  local quick_code quick_secret
  quick="$(native -X POST -H "Authorization: $native_auth" \
    "http://$name:8096/QuickConnect/Initiate")"
  quick_code="$(printf '%s' "$quick" | python3 -c 'import json,sys; print(json.load(sys.stdin)["Code"])')"
  quick_secret="$(printf '%s' "$quick" | python3 -c 'import json,sys; print(json.load(sys.stdin)["Secret"])')"
  form="$(client "http://$name:8099/jellyfin/pair")"
  csrf="$(printf '%s' "$form" | python3 -c 'import re,sys; print(re.search(r"name=\"csrf\" value=\"([a-zA-Z0-9_-]+)\"",sys.stdin.read()).group(1))')"
  response="$(client -X POST -H 'Origin: https://dawnha.local:8123' \
    -H 'Content-Type: application/x-www-form-urlencoded' \
    --data-urlencode "csrf=$csrf" --data-urlencode "action=pair" \
    --data-urlencode "profile=$key" --data-urlencode "code=$quick_code" \
    "http://$name:8099/jellyfin/pair")"
  [[ "$response" == *'Device authorized'* ]] || {
    echo "Quick Connect pairing failed for $device"; exit 1;
  }
  redeemed="$(native -X POST -H 'Content-Type: application/json' \
    -H "Authorization: $native_auth" \
    --data-binary "{\"Secret\":\"$quick_secret\"}" \
    "http://$name:8096/Users/AuthenticateWithQuickConnect")"
  printf '%s' "$redeemed" | python3 -c 'import json,sys; r=json.load(sys.stdin); assert r["User"]["Id"].replace("-","").lower()==sys.argv[1].replace("-","").lower(); assert r["User"]["Policy"]["IsAdministrator"] is False; assert r["User"]["Policy"]["IsDisabled"] is False' "$expected_id"
  printf '%s' "$redeemed" | python3 -c 'import json,sys; print(json.load(sys.stdin)["AccessToken"])'
}

alice_token="$(pair_household "$alice_key" "$alice_id" 'Alice TV' "$alice_auth")"
bob_token="$(pair_household "$bob_key" "$bob_id" 'Bob phone' "$bob_auth")"
[[ "$alice_token" != "$bob_token" ]] || { echo 'Jellyfin sessions unexpectedly identical'; exit 1; }
echo 'Two native devices redeemed distinct least-privilege Jellyfin accounts'

# One administrator can pair another family member's account, by explicit
# profile selection. A browser-supplied Jellyfin userId cannot override it.
form="$(client "http://$name:8099/jellyfin/pair")"
csrf="$(printf '%s' "$form" | python3 -c 'import re,sys; print(re.search(r"name=\"csrf\" value=\"([a-zA-Z0-9_-]+)\"",sys.stdin.read()).group(1))')"
unknown="$(client -X POST -H 'Origin: https://dawnha.local:8123' \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  --data-urlencode "csrf=$csrf" --data-urlencode "action=pair" \
  --data-urlencode "profile=non-managed-user" --data-urlencode 'code=123456' \
  -o /dev/null -w '%{http_code}' "http://$name:8099/jellyfin/pair")"
[[ "$unknown" == 503 ]] || { echo "Unmanaged identity accepted: HTTP $unknown"; exit 1; }

native -X POST -H "Authorization: $browser_auth, Token=\"$admin_access\"" \
  "http://$name:8096/Library/Refresh" >/dev/null
media_id=''
for _ in $(seq 1 45); do
  items="$(native -H "Authorization: $alice_auth, Token=\"$alice_token\"" \
    "http://$name:8096/Items?Recursive=true&IncludeItemTypes=Movie&SearchTerm=Profile%20Isolation")"
  media_id="$(printf '%s' "$items" | python3 -c 'import json,sys; items=json.load(sys.stdin)["Items"]; print(next((item["Id"] for item in items if item["Name"].startswith("Profile Isolation")), ""))')"
  [[ -n "$media_id" ]] && break
  sleep 2
done
[[ -n "$media_id" ]] || { echo 'Disposable movie absent from Jellyfin after scan'; exit 1; }

before="$(native -H "Authorization: $bob_auth, Token=\"$bob_token\"" \
  "http://$name:8096/UserItems/$media_id/UserData")"
printf '%s' "$before" | python3 -c 'import json,sys; assert json.load(sys.stdin).get("Played") is False'
native -X POST -H "Authorization: $alice_auth, Token=\"$alice_token\"" \
  "http://$name:8096/UserPlayedItems/$media_id" >/dev/null
alice_data="$(native -H "Authorization: $alice_auth, Token=\"$alice_token\"" \
  "http://$name:8096/UserItems/$media_id/UserData")"
bob_data="$(native -H "Authorization: $bob_auth, Token=\"$bob_token\"" \
  "http://$name:8096/UserItems/$media_id/UserData")"
printf '%s' "$alice_data" | python3 -c 'import json,sys; assert json.load(sys.stdin)["Played"] is True'
printf '%s' "$bob_data" | python3 -c 'import json,sys; assert json.load(sys.stdin)["Played"] is False'
echo 'Real Jellyfin per-user played status remained isolated after marking Alice watched'
