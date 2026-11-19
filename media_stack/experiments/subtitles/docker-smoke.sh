#!/usr/bin/env bash
# Disposable Jellyfin 12 plugin, subtitle sidecar and segment API acceptance test.
# Never runs against HAOS; host port is always randomly assigned on 127.0.0.1.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
: "${JELLYFIN_FIXTURE_IMAGE:=jellyfin/jellyfin:12.4@sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771}"
for tool in docker curl jq python3 sha256sum; do command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }; done
umask 077
root="$(mktemp -d)"
name="media-subs-ci-$$"
cleanup() {
  local result=$?
  if [[ "$result" != 0 ]]; then
    echo "Disposable Jellyfin fixture failed (exit $result)" >&2
    docker inspect --format 'Docker status={{.State.Status}} exit={{.State.ExitCode}} OOM={{.State.OOMKilled}}' "$name" >&2 || true
    docker port "$name" 8096/tcp >&2 || true
    echo 'Host loopback API probe:' >&2
    curl --noproxy '*' --silent --output /dev/null --write-out 'HTTP %{http_code}; connect=%{time_connect}s\n' \
      --max-time 3 "$base/System/Info/Public" >&2 || true
    echo 'Container namespace API probe:' >&2
    docker run --rm --network "container:$name" curlimages/curl:8.16.0 --noproxy '*' \
      --silent --output /dev/null --write-out 'HTTP %{http_code}; connect=%{time_connect}s\n' \
      --max-time 4 http://127.0.0.1:8096/System/Info/Public >&2 || true
    docker logs --tail 65 "$name" 2>&1 | sed -E \
      's/(Password|ApiKey|Token)[=: ][^[:space:]]+/\1=[redacted]/Ig' >&2 || true
  fi
  docker logs "$name" >"$root/server.log" 2>&1 || true
  if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    echo 'Subtitle plugin Docker fixture completed (diagnostics not published: disposable private logs)' >> "$GITHUB_STEP_SUMMARY"
  fi
  docker rm -f "$name" >/dev/null 2>&1 || true
  rm -rf "$root"
}
trap cleanup EXIT
mkdir -p "$root/config/plugins" "$root/cache" "$root/media/movies"
python3 "$here/verify.py" opensubtitles introdb tmdb-boxsets --dest "$root/config/plugins"
media="$root/media/movies/Synthetic Movie (2026)"
# Original, synthetic media; no external media inputs or rights considerations.
docker pull "$JELLYFIN_FIXTURE_IMAGE"
ffmpeg_exec=(docker run --rm --user "$(id -u):$(id -g)" \
  --entrypoint /usr/lib/jellyfin-ffmpeg/ffmpeg \
  -v "$root/media:/media" "$JELLYFIN_FIXTURE_IMAGE")
muxers="$("${ffmpeg_exec[@]}" -hide_banner -muxers)"
grep -qw chromaprint <<< "$muxers" || {
  echo 'Pinned Jellyfin FFmpeg has no Chromaprint muxer!' >&2; exit 1;
}
"${ffmpeg_exec[@]}" -hide_banner -loglevel error \
  -f lavfi -i color=c=blue:s=160x90:r=8:d=4 \
  -f lavfi -i sine=frequency=440:sample_rate=8000:duration=4 \
  -shortest -c:v mpeg4 -c:a aac -y '/media/movies/Synthetic Movie (2026).mp4'
cat > "$media.en.srt" <<'SUBS'
1
00:00:00,500 --> 00:00:02,500
Ordinary English subtitles for a synthetic scene.
SUBS
cat > "$media.en.forced.srt" <<'SUBS'
1
00:00:01,000 --> 00:00:02,000
[FICTIONAL LANGUAGE: Hello]
SUBS
before="$(sha256sum "$media.mp4" "$media.en.srt" "$media.en.forced.srt")"

docker run -d --name "$name" \
  --user "$(id -u):$(id -g)" \
  --security-opt no-new-privileges \
  --pids-limit 256 --memory 1024m --cpus 1 \
  -p 127.0.0.1::8096 \
  -v "$root/config:/config" -v "$root/cache:/cache" \
  -v "$root/media:/media:ro" \
  "$JELLYFIN_FIXTURE_IMAGE" >/dev/null
port="$(docker port "$name" 8096/tcp | sed -n -E 's/^127\.0\.0\.1:([0-9]+)$/\1/p')"
[[ "$port" =~ ^[0-9]+$ ]] || { echo 'Jellyfin leaked its port off loopback!' >&2; exit 1; }
base="http://127.0.0.1:$port"
status='000'
for attempt in $(seq 1 90); do
  status="$(curl --silent --output "$root/public.json" --write-out '%{http_code}' --max-time 2 "$base/System/Info/Public" || true)"
  [[ "$status" == 200 ]] && break
  sleep 2
done
[[ "$status" == 200 ]] || { echo 'Jellyfin not ready' >&2; docker logs "$name" | tail -100; exit 1; }
python3 - "$root/public.json" <<'PY'
import json,sys
s=json.load(open(sys.argv[1]))
assert (s.get('Version') or s.get('version', '')).startswith('12.4'), s
PY

# Complete wizard only inside this ephemeral container. No HA user credentials.
# Jellyfin 12 lazily creates its first user when querying /Startup/User.
user_code=000
for attempt in $(seq 1 30); do
  user_code="$(curl --silent --output "$root/first-user.json" --write-out '%{http_code}' \
    --max-time 4 "$base/Startup/User" || true)"
  [[ "$user_code" == 200 ]] && break
  sleep 2
done
if [[ "$user_code" != 200 ]]; then
  echo "Jellyfin 12 first-user initialization failed (HTTP $user_code)" >&2
  # Redact errors from the disposable server; never include API tokens or secrets.
  docker logs --tail 35 "$name" 2>&1 | sed -E \
    's/(Password|ApiKey|Token)[=: ][^[:space:]]+/\1=[redacted]/Ig' >&2
  exit 1
fi
password="$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')"
user_response="$(curl --silent --output "$root/startup-user" --write-out '%{http_code}' --max-time 15 \
  -X POST -H 'Content-Type: application/json' --data "$(jq -cn --arg p "$password" '{Name:"admin", Password:$p}')" "$base/Startup/User")"
[[ "$user_response" == 204 ]] || { echo "Jellyfin setup user failed (HTTP $user_response)" >&2; exit 1; }
complete_response="$(curl --silent --output /dev/null --write-out '%{http_code}' --max-time 15 -X POST "$base/Startup/Complete")"
[[ "$complete_response" == 204 ]] || { echo "Jellyfin wizard completion failed (HTTP $complete_response)" >&2; exit 1; }
client_header='MediaBrowser Client="Subtitles Fixture", Device="CI", DeviceId="subtitles-ci", Version="1.0"'
login="$(curl --silent --show-error --fail --max-time 15 -X POST \
  -H "Authorization: $client_header" -H 'Content-Type: application/json' \
  --data "$(jq -cn --arg p "$password" '{Username:"admin",Pw:$p}')" \
  "$base/Users/AuthenticateByName")"
if ! jq -e '(.AccessToken // .accessToken) | length > 20' <<< "$login" >/dev/null; then
  echo 'Jellyfin admin login failed in ephemeral fixture' >&2; exit 1
fi
jq -r '.AccessToken // .accessToken' <<< "$login" > "$root/token"
# Private Supervisor fixture: no provider credentials, only the explicit
# collection/segment allowlist. This never contacts an external account.
mkdir -p "$root/onboard/internal"
printf '%s\n' "$password" > "$root/onboard/internal/jellyfin.admin-password"
chmod 600 "$root/onboard/internal/jellyfin.admin-password"
cat > "$root/onboard/options.json" <<'ONBOARD'
{"auto_configure":true,"plugins":["open-subtitles","theintrodb","tmdb-box-sets"],"intro_libraries":["Fixture Movies"],"metadata_collections_libraries":["Fixture Movies"]}
ONBOARD
chmod 600 "$root/onboard/options.json"
unset login password
auth_header="$client_header, Token=\"$(cat "$root/token")\""

# Index the generated title, then verify external English + English forced
# subtitles survive a restart without rewriting any source media/sidecars.
code="$(curl --silent --output "$root/create-library" --write-out '%{http_code}' --max-time 15 \
  -X POST -G -H "Authorization: $auth_header" \
  --data-urlencode 'name=Fixture Movies' --data-urlencode 'collectionType=movies' \
  --data-urlencode 'paths=/media/movies' "$base/Library/VirtualFolders")"
[[ "$code" == 204 || "$code" == 200 ]] || { echo "Library creation failed (HTTP $code)" >&2; exit 1; }
curl --silent --show-error --fail --max-time 15 -X POST \
  -H "Authorization: $auth_header" "$base/Library/Refresh" >/dev/null
id=''
for attempt in $(seq 1 75); do
  code="$(curl --silent --output "$root/items.json" --write-out '%{http_code}' --max-time 3 \
    -H "Authorization: $auth_header" \
    "$base/Items?Recursive=true&IncludeItemTypes=Movie&Fields=MediaSources&Limit=20" || true)"
  if [[ "$code" == 200 ]]; then
    id="$(jq -er '(.Items // .items)[] | select((.Name // .name) | startswith("Synthetic Movie")) | (.Id // .id)' "$root/items.json" 2>/dev/null | head -1 || :)"
    if [[ -n "$id" ]] && python3 - "$root/items.json" "$id" >/dev/null 2>&1 <<'PYREADY'
import json,sys
j=json.load(open(sys.argv[1])); entries=j.get('Items', j.get('items', []))
def f(x,k,d=None): return x.get(k,x.get(k[:1].lower()+k[1:],d))
items=[x for x in entries if f(x,'Id') == sys.argv[2]]
subs=[s for x in items for src in f(x,'MediaSources',[]) for s in f(src,'MediaStreams',[]) if f(s,'Type') == 'Subtitle']
assert any(f(s,'Language') in ('en','eng') and not f(s,'IsForced') for s in subs)
assert any(f(s,'Language') in ('en','eng') and f(s,'IsForced') for s in subs)
PYREADY
    then
      break
    fi
  fi
  sleep 2
done
[[ -n "$id" ]] || { echo 'No synthetic Jellyfin media indexed' >&2; exit 1; }

# The read-only probe verifies authorization boundaries AND native segment API.
python3 "$here/probe.py" --url "$base" --token-file "$root/token" \
  --item-id "$id" --expect-plugin 'Open Subtitles' \
  --expect-plugin 'TheIntroDB' --expect-plugin 'TMDb Box Sets'

# Exercise the real Jellyfin 12 plugin configuration, persisted library
# options and repeat-safe onboarding. No OpenSubtitles credentials in this test.
python3 "$here/onboarding.py" --data-dir "$root/onboard" --port "$port" > "$root/onboard-plan.json"
python3 - "$root/onboard-plan.json" <<'PYONBOARD'
import json,sys
j=json.load(open(sys.argv[1]))
assert j['state']=='plan' and j['intro_policy_changed'] and j['libraries_changed']==1, j
PYONBOARD
python3 "$here/onboarding.py" --data-dir "$root/onboard" --port "$port" --apply > "$root/onboard-apply.json"
python3 - "$root/onboard-apply.json" <<'PYONBOARD'
import json,sys
j=json.load(open(sys.argv[1]))
assert j['state']=='applied' and j['intro_policy_changed'] and j['libraries_changed']==1, j
PYONBOARD
python3 "$here/onboarding.py" --data-dir "$root/onboard" --port "$port" --apply > "$root/onboard-repeat.json"
python3 - "$root/onboard-repeat.json" <<'PYONBOARD'
import json,sys
j=json.load(open(sys.argv[1]))
assert not j['intro_policy_changed'] and j['libraries_changed']==0, j
PYONBOARD
curl --silent --show-error --fail --max-time 15 -H "Authorization: $auth_header" \
  "$base/Plugins/c9e41b95-63e4-45e2-9db6-b83df21ae5e7/Configuration" > "$root/intro-config.json"
curl --silent --show-error --fail --max-time 15 -H "Authorization: $auth_header" \
  "$base/Library/VirtualFolders" > "$root/libraries-post-onboard.json"
python3 - "$root/intro-config.json" "$root/libraries-post-onboard.json" <<'PYONBOARD'
import json,sys
cfg=json.load(open(sys.argv[1])); libraries=json.load(open(sys.argv[2]))
field=lambda x,k:x.get(k,x.get(k[0].lower()+k[1:]))
matched=[x for x in libraries if field(x,'Name')=='Fixture Movies']
assert len(matched)==1, libraries
library_id=field(matched[0],'ItemId')
assert field(cfg,'SelectedLibraryIds').replace('-','').lower()==library_id.replace('-','').lower(),cfg
assert field(cfg,'EnableOnDemandFetch') is False and field(cfg,'EnableAnonymousUsageReporting') is False,cfg
assert field(field(matched[0],'LibraryOptions'),'AutomaticallyAddToCollection') is True
PYONBOARD
printf '%s\n' 'Verified actual Jellyfin 12 plugin+library options onboarding and idempotence'

# MediaSources is a Jellyfin 12 API field; distinguish full and forced subtitles.
# This accepts ISO-639 language normalization (en/eng) but not missing flags.
python3 - "$root/items.json" "$id" <<'PY'
import json,sys
from pathlib import Path
items=json.loads(Path(sys.argv[1]).read_text())
items=items.get('Items', items.get('items', []))
def field(x,k,default=None): return x.get(k, x.get(k[:1].lower()+k[1:], default))
matches=[i for i in items if field(i,'Id')==sys.argv[2]]
assert matches, 'fixture title missing'
subs=[s for src in field(matches[0],'MediaSources',[]) for s in field(src,'MediaStreams',[]) if field(s,'Type')=='Subtitle']
assert any(field(s,'Language') in ('en','eng') and not field(s,'IsForced') for s in subs), subs
assert any(field(s,'Language') in ('en','eng') and field(s,'IsForced') for s in subs), subs
print('Verified standard + forced English subtitles on real Jellyfin 12 media sources')
PY

docker restart "$name" >/dev/null
# Docker may reallocate ephemeral host ports across a restart; never assume the
# original host mapping survived. Preserve loopback-only port safety.
new_port="$(docker port "$name" 8096/tcp | sed -n -E 's/^127\.0\.0\.1:([0-9]+)$/\1/p')"
[[ "$new_port" =~ ^[0-9]+$ ]] || { echo 'Restart lost loopback host port binding' >&2; exit 1; }
if [[ "$new_port" != "$port" ]]; then
  echo 'Docker reallocated a loopback-only ephemeral port on restart'
  port="$new_port"
  base="http://127.0.0.1:$port"
fi
# Public HTTP 200 precedes full plugin/database readiness; probe authenticated
# endpoints until loaded again. An unhealthy restart is a hard CI failure.
restarted=false
for attempt in $(seq 1 75); do
  if python3 "$here/probe.py" --url "$base" --token-file "$root/token" \
    --item-id "$id" --expect-plugin 'Open Subtitles' \
    --expect-plugin 'TheIntroDB' --expect-plugin 'TMDb Box Sets' \
    >"$root/restart-probe.json" 2>"$root/restart-error"; then
    restarted=true
    break
  fi
  sleep 2
done
if [[ "$restarted" != true ]]; then
  echo "Jellyfin restart did not recover: $(head -1 "$root/restart-error")" >&2
  exit 1
fi
cat "$root/restart-probe.json"
python3 "$here/onboarding.py" --data-dir "$root/onboard" --port "$port" --apply > "$root/onboard-after-restart.json"
python3 - "$root/onboard-after-restart.json" <<'PYONBOARD'
import json,sys
j=json.load(open(sys.argv[1])); assert j['libraries_changed']==0 and not j['intro_policy_changed'],j
PYONBOARD
[[ "$before" == "$(sha256sum "$media.mp4" "$media.en.srt" "$media.en.forced.srt")" ]] || {
  echo 'Source media or subtitles modified unexpectedly!' >&2; exit 1;
}
echo 'PASS: 12.4 plugin load, synthetic full/forced subtitles, segment API, authorization, restart, immutable fixture'
