# Media Stack 3.0 — isolated native Jellyfin two-user acceptance

**Scope:** ISSUE-38, 2026-11-22 AEDT; real source-pinned portable Jellyfin
**12.4.0**, patched TheIntroDB **1.3.1.0** installed by the reviewed runtime
installer, official portable Jellyfin FFmpeg, no Docker/HAOS, network egress,
shared household data, real devices, native client app or Seerr.

The committed `plugins/native_jellyfin_dual_session.py` exercises a new,
private `native-intro-*` fixture created by `native_intro_acceptance.py
setup` and the existing real `native_intro_segment_probe.py bootstrap`
(which indexes one 4-second synthetic movie and creates a disposable admin).
The test starts a genuine Jellyfin process inside `unshare -Urn`, checks no
nonloopback network routes, creates two distinct **non-admin** native users,
initiates and authorizes **separate native Quick Connect** flows using the
scratch-only admin token and separate device IDs, and redeems distinct
per-user access tokens. The browser/HA broker is **not** used. No token,
password or Quick Connect secret is printed or committed.

## Native HTTP evidence

| Real operation | Observed result |
| --- | --- |
| Users A/B created with non-admin/non-disabled policies | Distinct native user IDs |
| Separate Quick Connect initiate/approve/redeem for A and B | Distinct tokens, `/Users/Me` matches each user |
| A and B read synthetic media using own tokens | Both succeed |
| A favourites synthetic movie | A `IsFavorite=true`, B remains false |
| A attempts to POST B's favourite endpoint | **403**, B remains unchanged |
| A POSTs PlayedItems for their own media | A `Played=true`, B remains false |
| A GETs B's user-specific media endpoint | **403** |
| A logs out | Old A token rejected **401**, B `/Users/Me` still works |
| B and scratch admin log out; Jellyfin shuts down | Clean stop, patched plugin verification PASS |
| Fresh Jellyfin process reloads after both logged out | A favourite and played both true; B both false |

**Exact first successful full sequence:** fixture
`/data/workspace/.media-30-native/native-intro-issue38-dual-session5`;
indexed synthetic movie SHA256
`63b843509861764de0f3de6fa2f5dfe69f03d40238f74fcb4aba60a044e0d933`.
All private names/users, sessions, movie and rights in the acceptance are
**synthetic only**. The first earlier fixture revealed a native transient
listener restart before authentication; the harness waits for two stable
HTTP readiness observations. An earlier negative HTTP response contained
non-JSON diagnostic HTML; the harness intentionally accepts non-JSON on
error status while still failing on malformed success. Neither fixture
issue represents an upstream security failure.

## Reproduction

Set these environment variables to **local, exact pinned private paths**
(the fixture directory must **not** exist and must contain `native-intro-`
in its basename):

```sh
export MEDIA_STACK_NATIVE_INTRO_FIXTURE=/data/workspace/.media-30-native/native-intro-new-two-user-fixture
export MEDIA_STACK_NATIVE_JELLYFIN=/data/workspace/.media-30-native/distribution/jellyfin/jellyfin
export MEDIA_STACK_NATIVE_FFMPEG=/data/workspace/.media-30-native/ffmpeg/ffmpeg
export MEDIA_STACK_NATIVE_LIBS=/data/workspace/.media-30-native/libs/usr/lib/x86_64-linux-gnu
python3 media_stack/plugins/native_intro_acceptance.py setup
unshare -Urn python3 media_stack/plugins/native_intro_segment_probe.py bootstrap
unshare -Urn python3 media_stack/plugins/native_jellyfin_dual_session.py test
unshare -Urn python3 media_stack/plugins/native_jellyfin_dual_session.py verify-restart
python3 media_stack/plugins/native_intro_acceptance.py verify
```

All phases require `MEDIA_STACK_NATIVE_*` variables as shown. Never run
against live HAOS. Both native phases start/stop their own Jellyfin process;
verified identities for restart live only in the fixture's `0600`
`dual-user-state.json`, **no bearer tokens**. The actual media and identity
SQLite state persists across process restarts inside disposable scratch.

## Still NOT an end-to-end release acceptance

This proves native Jellyfin auth and user-data isolation **only for tested API
paths**. It does **not** validate HA-to-Jellyfin Web SSO linking, nginx
`auth_request`, WebKit/iOS/TV playback, Seerr browser identity or rights,
media segment access per user, real device Quick Connect UI, full Nix/HAOS
six-service stack, upgrade/rollback or backup. ISSUE-14 independently
identified a Seerr **shared-admin browser session** that remains release
blocking until fixed on 3.1's owned branch and tested with two users. All
feature-complete preview release requirements remain **STOP-SHIP**.
