# Media Stack 3.0 — isolated native JE + TheIntroDB privacy acceptance

**ISSUE-43, 22 November 2026 AEDT; offline-only.** This is a reproducible
**real Jellyfin 12.4** process test, not a mock of Jellyfin itself.
The backend and plugins are staged from existing pinned local artifacts in
scratch `/data/workspace/.media-30-native/native-intro-issue43-je-dual-3`.
All native server executions run in `unshare -Urn`, which verifies that no
outbound IPv4 route is available before starting Jellyfin. No HAOS, home
library, public ports, real Seerr, real users, Nix/Docker, client devices or
production credentials are used.

## Actual components / provenance

- Jellyfin **12.4.0** pinned local portable binary and FFmpeg already present
  in the isolated runner; no host package installs or network downloads.
- **Jellyfin Enhanced (JE) 12.16.0.0**, `reviewed-server-only`, local ZIP
  SHA256 `08575302182128f95944897d9bd83ca087ea0cc4e606e37870f974ccba8ad660`,
  source commit `321701aeb2f27eee5d9514a8ec8ce87b90074247`.
- **TheIntroDB 1.3.1.0**, source-patched fail-closed local ZIP SHA256
  `b50fe4192ca63a25f3f062b4e5373cbedc3892d339c5966ff441403e5c2df369`,
  source commit `59b2e5aad727cb89ce95ca44e68827c5c246bd2b`.
- Scratch-only `native_je_acceptance.py setup` uses the reviewed atomic plugin
  installer with **both** exact source-pinned archives, no Web injection.
  `verify` checks the installer manifest/ZIPs after native execution.

Both source-pinned plugins **actually loaded** and Jellyfin reached `Startup
complete` on two separate native process starts. A synthetic 4-second movie
was indexed at bootstrap. The native JE probe used the disposable admin to
create two real non-admin Jellyfin accounts, then two independent real Quick
Connect sign-ins, with distinct identities and native access tokens.

## Negative HTTP/security observations

| Operation | Native evidence |
| --- | --- |
| JE and TheIntroDB first boot, then restart | Both loaded and startup complete on both runs |
| Admin config written via existing `je_seerr.configure(..., apply=True)` | Synthetic loopback Seerr URL/key persisted; script injection disabled; Seerr automatic user import disabled |
| Two non-admin `GET /Plugins/{JE-guid}/Configuration` | Denied 401/403/404; no privileged full configuration |
| Two non-admin `GET /JellyfinEnhanced/private-config` | HTTP 200 with empty `{}` (deliberate plugin contract) |
| Two non-admin `GET /JellyfinEnhanced/bootstrap` | No private configuration or synthetic server key in JSON |
| `GET /JellyfinEnhanced/public-config` as unauthenticated, admin and both non-admin users | HTTP 200 JSON, synthetic Seerr key absent |
| Two non-admin `GET /JellyfinEnhanced/jellyseerr/user` | Denied 401/403/404; no household roster enumeration |
| Five JE JavaScript/browser asset routes | 404, including `script`, `js/plugin.js`, `bundle.js`, `bundle.js.map` and `Configuration/jeAdmin.js` |
| JE on-disk plugin configuration | Private XML file mode **0600**, synthetic key never emitted to stdout |
| Clean Jellyfin restart | JE private settings and all negative checks repeated successfully |

Tested credential is a random, synthetic token saved **only** in the
private fixture at mode 0600. It points to `http://127.0.0.1:5056`; no
Seerr process is started and no authentication/request was sent to Seerr.
The executable test never prints real or synthetic bearer tokens. All native
users and sessions are temporary; the test explicitly logs out both users
and the disposable administrator. The server process exits cleanly.

Reproduce using a **brand-new** `native-intro-*` fixture path:

```sh
export MEDIA_STACK_NATIVE_INTRO_FIXTURE=/data/workspace/.media-30-native/native-intro-unique-je-test
export MEDIA_STACK_NATIVE_JELLYFIN=/data/workspace/.media-30-native/distribution/jellyfin/jellyfin
export MEDIA_STACK_NATIVE_FFMPEG=/data/workspace/.media-30-native/ffmpeg/ffmpeg
export MEDIA_STACK_NATIVE_LIBS=/data/workspace/.media-30-native/libs/usr/lib/x86_64-linux-gnu
python3 media_stack/plugins/native_je_acceptance.py setup
unshare -Urn python3 media_stack/plugins/native_intro_segment_probe.py bootstrap
unshare -Urn python3 media_stack/plugins/native_je_probe.py test
unshare -Urn python3 media_stack/plugins/native_je_probe.py verify-restart
python3 media_stack/plugins/native_je_acceptance.py verify
```

## Exclusions — STILL STOP-SHIP

This does **not** test native Seerr **3.5.2** (or its Quick Connect identity,
permissions, request/revoke, session cookies), nginx HA ingress, a real WebKit
browser/SSO/session boundary, JE-to-Seerr requests, Reco+ installable release
candidate, subtitles/books, full Nix six-service build, physical clients,
backup/rollback or release. The existing `real_seerr.py` script still assumes
automatic Jellyfin account import, which ISSUE-21 intentionally blocked.
DawnHA currently has no docker/podman/Nix/Node/nginx runner, so this narrowly
covers **one more real Jellyfin plugin boundary**, not a completed preview.

Independently review source, report genuinely missing tests, then reconcile
3.1's owner-bound Seerr candidate into an approved isolated six-service
runner. Do **not** enable Seerr browser access or deploy to HAOS on this basis.
