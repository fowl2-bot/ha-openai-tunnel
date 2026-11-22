# Media Stack 3.0 — isolated native JE + TheIntroDB privacy acceptance

**ISSUE-43, 22 November 2026 AEDT; offline-only.** This is a reproducible
**real Jellyfin 12.4** process test, not a mock of Jellyfin itself.
The backend and plugins are staged from existing pinned local artifacts in
scratch `/data/workspace/.media-30-native/native-intro-issue43-write-denial-20261122-b`
(review follow-up); earlier first boot and restart passed in a separate
fixture.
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
| Each non-admin `POST /Plugins/{JE-guid}/Configuration` with a forged synthetic Seerr API key and attempted unsafe flags | **403 for A and B**, full admin configuration readback identical after *each* POST, on first boot and restart |
| Each non-admin `PUT /Plugins/{JE-guid}/Configuration` with same forged payload | **405 (unsupported method)** for A and B; full admin readback unchanged. A 405 is *not* proof of method-level authorization; the actual POST is the write-denial control |
| Security configuration after clean restart | Entire selected security-sensitive JE policy (12 fields, including key, auto-import, script injection flags) hashes identically to first boot; unrelated plugin defaults may change during normal restart |
| Two non-admin `GET /JellyfinEnhanced/private-config` | HTTP 200 with empty `{}` (deliberate plugin contract) |
| Two non-admin `GET /JellyfinEnhanced/bootstrap` | No private configuration or synthetic server key in JSON |
| `GET /JellyfinEnhanced/public-config` as unauthenticated, admin and both non-admin users | HTTP 200 JSON, synthetic Seerr key absent |
| Two non-admin `GET /JellyfinEnhanced/jellyseerr/user` | Denied 401/403/404; no household roster enumeration |
| Five JE JavaScript/browser asset routes | Admin gets **404** on all five; anonymous and both ordinary users also get only **401/403/404**, never a successful payload. Tested across both boot phases |
| JE on-disk plugin configuration | Private XML file mode **0600**, synthetic key never emitted to stdout |
| Clean Jellyfin restart | JE private settings and all negative checks repeated successfully |

Tested credential is a random, synthetic token saved **only** in the
private fixture at mode 0600. It points to `http://127.0.0.1:5056`; no
Seerr process is started and no authentication/request was sent to Seerr.
The executable test never prints real or synthetic bearer tokens. All native
users and sessions are temporary; the test explicitly logs out both users
and the disposable administrator. The server process exits cleanly.

**Independent review follow-up:** source review of original `ac2d70d`
correctly requested negative **writes**, not just GET confidentiality.
The first extended test passed both POST denials but its check of the entire
JE config JSON across restart was too broad: benign plugin defaults changed.
The corrected test compares all 12 **security-sensitive fields** only,
using a mode-0600 scratch SHA256 digest; it also compares the **entire** admin
JSON immediately after each attempted POST/PUT. The fresh final fixture
passed both stages with actual HTTP POST=403 and PUT=405. No forged settings
were accepted, including Seerr key, auto-import and JS middleware switches.

Reproduce using a **brand-new** `native-intro-*` fixture path:

```sh
export MEDIA_STACK_NATIVE_INTRO_FIXTURE=/data/workspace/.media-30-native/native-intro-unique-je-test
export MEDIA_STACK_NATIVE_JELLYFIN=/data/workspace/.media-30-native/distribution/jellyfin/jellyfin
export MEDIA_STACK_NATIVE_FFMPEG=/data/workspace/.media-30-native/ffmpeg/ffmpeg
export MEDIA_STACK_NATIVE_LIBS=/data/workspace/.media-30-native/libs/usr/lib/x86_64-linux-gnu
umask 077
python3 media_stack/plugins/native_je_acceptance.py setup
unshare -Urn python3 media_stack/plugins/native_intro_segment_probe.py bootstrap
unshare -Urn python3 media_stack/plugins/native_je_probe.py test | tee "$MEDIA_STACK_NATIVE_INTRO_FIXTURE/je-initial-client.stdout.log"
unshare -Urn python3 media_stack/plugins/native_je_probe.py verify-restart | tee "$MEDIA_STACK_NATIVE_INTRO_FIXTURE/je-restart-client.stdout.log"
python3 media_stack/plugins/native_je_acceptance.py verify
python3 media_stack/plugins/native_je_receipt_verify.py
```

## Independently inspectable native HTTP receipts — ISSUE-43 follow-up

The independent reviewer found that the previous native A/B POST=403
results existed in chat/issue summaries, **not in saved client-status
artifacts**. The follow-up genuinely reran both native Jellyfin 12.4 phases
in a **fresh** no-egress fixture:

`/data/workspace/.media-30-native/native-intro-issue43-redacted-evidence-20261122`

Each phase now creates a mode **0600**, exclusive (no-overwrite), redacted
`je-{initial,restart}-denials.redacted.json` **after** all tests and native
startup-log checks succeed. The JSON contains only actor labels A/B, HTTP
POST/PUT status codes, full admin-readback-unchanged booleans, 20 JS asset
negative status codes, source SHA256, the synthetic policy SHA256 and pinned
plugin versions. **No** passwords, private config contents, Seerr API keys,
session tokens, user UUIDs or cookies are written to the receipt. Captured
redacted per-phase stdout is also 0600. SHA256 from the completed native run:

| Evidence (fixture-local) | SHA256 |
| --- | --- |
| `je-initial-denials.redacted.json` | `6881f8bcafbf2d5a91e3324f814d802a2301dd78ee235c4739d0e2c8bbeaf71e` |
| `je-restart-denials.redacted.json` | `bb4e10faa9700fd6499c987011ddefd0908a725a6ddf13957f944255435ea1bf` |
| `je-initial-client.stdout.log` | `6225a690acbc251b56d78137bf5fe3c8ada0fd2b5c82f40c60aa1167ccee622f` |
| `je-restart-client.stdout.log` | `fb41d0bcb3d2c66b952a7ec29b898aafd56bd513bff883f0debddf46acbe9edf` |

The separate **read-only** `native_je_receipt_verify.py` checks restricted
permissions, schema whitelist, source-file SHA256, two distinct real A/B
statuses, all 20 JS routes, captured stdout markers, actual native Jellyfin
startup logs with both source-pinned plugins and the identical
security-sensitive policy digest across reboot. It returned
`JE_TWO_PHASE_PRIVATE_RECEIPTS_AND_RESTART_POLICY_PASS`; Rhizome's
`agent_session.py test` durably recorded its return code **0**, command hash
and stdout SHA256. This corroborates the native test's own report, but is
**not cryptographic attestation by an external observer**; the authorised
independent reviewer must still assess the evidence.

## Exclusions — STILL STOP-SHIP

This does **not** test native Seerr **3.5.2** (or its Quick Connect identity,
permissions, request/revoke, session cookies), nginx HA ingress, a real WebKit
browser/SSO/session boundary, JE-to-Seerr requests, Reco+ installable release
candidate, subtitles/books, full Nix six-service build, physical clients,
backup/rollback or release. The older 3.0 copy of `real_seerr.py` assumes automated import;
3.1 has since corrected its owned copy to require separately preprovisioned
zero-rights accounts (historical `c13b3e1`); subsequently superseded
by user-approved unmodified dedicated household role 176 in 3.1 `5dc43e1`.
No real Seerr native test has run, and the old 3.0 runner is RETIRED.
DawnHA currently has no docker/podman/Nix/Node/nginx runner, so this narrowly
covers **one more real Jellyfin plugin boundary**, not a completed preview.

Independently review source, report genuinely missing tests, then reconcile
3.1's owner-bound Seerr candidate into an approved isolated six-service
runner. Do **not** enable Seerr browser access or deploy to HAOS on this basis.
