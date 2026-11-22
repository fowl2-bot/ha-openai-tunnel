# Media Stack 3.0 — Release & Integration status
Updated: 2026-11-21 10:39 AEDT
Branch: work/media-3.0-release; remote dawnha.
Worktree: /data/workspace/haos-media-3.0-release.
State: Successor checkout created at 3ce5e5e from 2.0 handoff
efe6fd9. Fresh successor host tests verified:
- bash media_stack/local-ci.sh — 251 Python tests PASS
  (133 core, 56 experience, 6 Books, 35 subtitles, 21 Tizen);
  shell syntax/whitespace PASS.
- bash media_stack/local-plugin-ci.sh — PASS (host-only).
- python3 media_stack/plugins/release_audit.py — PASS for
  JE source/CLR and review-only non-selectable Reco+.
No Nix/Docker/native Jellyfin/Seerr/WebKit/iOS/TV acceptance yet.
Legacy 2.1–2.6 FINAL-HANDOFF-2026-11-21.md files requested via
coordinator outbox, NOT YET RECEIVED; do not claim retirement done.
First implementation priority: TheIntroDB first-boot unrestricted
upstream default policy. Then establish isolated runner and complete
all gates in RELEASE-GATES.md. Feature-complete preview first;
no live HAOS/device/release changes authorized.

2026-11-22 release-worker checkpoint (ISSUE-12): Added a conservative
pre-load deny gate in plugins/runtime.py: TheIntroDB is rejected for plan,
apply and verify before any data-directory mutation. This blocks unsafe
upstream 1.3.1.0 first-load defaults on fresh installs and restarts, including
invalid selections. It intentionally means TheIntroDB remains unavailable;
this is a containment measure, NOT full feature acceptance. Dedicated host
negative test (9 combinations) PASS; bash media_stack/local-ci.sh PASS;
git diff --check PASS. No Docker/Nix/native acceptance or live changes.
Next: source-level reviewed safe pre-load configuration or plugin patch,
then actual isolated Jellyfin first boot/restart and invalid-whitelist
network-negative tests; adapt existing Docker smoke's currently unsafe
TheIntroDB success expectation only after safe activation is proven.

## 2026-11-22 AEDT — ISSUE-12 source fix and isolated native acceptance

**Owner** `media-stack-3.0-release`, same branch `work/media-3.0-release`,
starting from `a3ba11f4b543afe7960d33f9e04cdf37c8f617bf`. Recovered Git,
Rhizome `ISSUE-12`, 2.1–2.6 FINAL predecessor handoffs and mandatory release
gates. This turn's provenance was recorded as **manual (self-reported)**.
Reconciled: original worktree was clean, no other in-flight owner/OS process,
ISSUE-12 unleased, then atomically claimed ISSUE-12 on same owner identity.
No other branches, schedule, HAOS app or devices changed.

**Implementation:** TheIntroDB `v1.3.1.0` upstream source commit
`59b2e5aad727cb89ce95ca44e68827c5c246bd2b` source-reviewed patch
`media_stack/plugins/theintrodb-safety.patch` SHA256
`81add33dc1881113158bd26804bc0089a1a158546b384b4b5355aa97011e7710`.
The patch makes empty/malformed/mixed library GUID whitelists fail closed in
segment-provider, on-demand event and analytics paths; show-only lists cannot
bypass library scope; default on-demand and telemetry are OFF. DLL built
with .NET SDK 10.0.404 and analyzers enabled, SHA256
`346f8063085bc1732066dc683e476bbd223af3e1c4e68ee88155bfd0003dac7a`;
**101/101 xUnit passed**. Runtime ZIP, locally deterministic and locked
in `manifest.json`/Nix and release audit: SHA256
`b50fe4192ca63a25f3f062b4e5373cbedc3892d339c5966ff441403e5c2df369`.
Plugin installer only accepts exact safe source+bundle pins and explicit
Supervisor library names, rejects unmanaged upstream copy (even when disabled)
and invalid options before filesystem mutation. `test_intro_preboot.py` four
negative/offline lifecycle tests PASS. Latest `bash media_stack/local-ci.sh`:
**255 host tests PASS** (137 core, 56 experience, 6 books, 35 subtitles,
21 Tizen). `bash media_stack/local-plugin-ci.sh` PASS (137 core, 56
experience, 35 subtitles); `python3 media_stack/plugins/release_audit.py`
PASS for JE, Reco+ and TheIntroDB; `git diff --check` PASS.

**Actual native (not mocked):** Jellyfin `12.4.0` standalone portable archive
SHA256 `29831bfda5699018d1d3058085c6b837fb31da34b5eab3c98259aa12da80375f`,
Jellyfin FFmpeg `8.1.3-2` portable SHA256
`1df84d04c4322902dba81c290508cdf3d89524d210b9fe03154bea6c4e3bfbb6`.
Isolated scratch `/data/workspace/.media-30-native`, private dependency
extraction (no system package installs), user+network namespace `unshare -Urn`.
`media_stack/plugins/native_intro_acceptance.py` reproduces six genuine
Jellyfin startup/restarts: fresh, clean restart, malformed empty/invalid/
partially valid persisted library scopes with both unsafe toggles forced true,
and restoration. **6/6 HTTP 200**, native `Loaded plugin: TheIntroDB 1.3.1.0`,
`Startup complete`, process orderly exit. Persisted XML first boot has
`SelectedLibraryIds` empty and both `EnableOnDemandFetch` and
`EnableAnonymousUsageReporting` false. Managed plugin `apply/verify` before,
`verify` after. Network namespace test confirmed `ENETUNREACH` for external
IPv4; no outbound packets can leave fixture. Supplementary strace startup had
0 nonloopback connect syscalls but timed out on HTTP and is not counted among
the accepted six. No actual seeded item, download, segment or scan was run.

**Boundary:** This proves native process loading, first-boot defaults,
malformed-config survival, source-enforced guards and physically isolated
network egress. It does **not** prove zero *attempted* remote calls during a
real media event, legitimate nonempty segment generation, exact-head Nix image
closure, Seerr, JE/Reco+, WebKit, or hardware clients. **Feature-complete
preview release remains STOP-SHIP**, no deploy, no origin push. No live HAOS,
no shared hardware, no schedules changed. Keep ISSUE-12 open for actual
observing-proxy/event tests and exact-head Nix six-service acceptance.

Reproduce artifacts/procedures: `media_stack/plugins/THEINTRODB-SAFETY.md`;
new source-level/package/runtime test harnesses are on this owned branch.
Transient server/FFmpeg/private apt libraries and native run logs are scratch
outside Git. Preserve full resource safety and ownership with 3.1.

### Follow-up: actual native scanner with synthetic media (2026-11-22)

Committed core safety checkpoint: `74d520c31d54ef377f6aeaa772250aa2638a6877`.
Added reusable `media_stack/plugins/native_intro_segment_probe.py`, run on
same disposable portable Jellyfin 12.4/FFmpeg in `unshare -Urn`. Synthetic
four-second MP4 SHA256 `63b843509861764de0f3de6fa2f5dfe69f03d40238f74fcb4aba60a044e0d933`;
one movie library and Jellyfin item `4223fb6523cb488a357be80d8e5f1ca2`.
Native first-run wizard and per-test admin auth via private random scratch
password; every session logged out. Bootstrap plus **three real native Media
Segment Scan executions**: empty/invalid/mixed partially valid persisted
library GUIDs, both unsafe toggles explicitly true, show-only filter nonempty.
All three `POST /ScheduledTasks/Running/{taskId}` returned 204; task result
`Completed`; `/MediaSegments/{itemId}` returned HTTP 200 with zero segments;
DEBUG log proved `TheIntroDbSegmentProvider.GetMediaSegments` ran for the
actual item. No synthetic source mutation, no external namespace route,
no orphan native processes or repo-scope ASP.NET keys, plugin integrity
verified after scans. Core patch and ZIP hashes unchanged.

This now supplies **real exercised native provider negative acceptance** for
ISSUE-12, not only startup or unit tests. Do not interpret it as a positive
online segment, zero *attempted* DNS on every possible code path, full
six-service startup or release approval. Remains mandatory: real valid-GUID
online segment with controlled observing egress, exact-head Nix stack,
JE/Reco+/Seerr identity, browser and approved physical clients.

### ISSUE-20 scheduled continuation — 2026-11-22 19:05 AEDT

Acknowledged coordinator's ISSUE-20 assignment, verified ISSUE-12 remains REVIEW,
claimed ISSUE-20 under chat-bound lease and guarded the owned worktree.
Added `valid` to the native segment probe, resolving its scope from the real
Jellyfin `/Library/VirtualFolders` fixture `ItemId` during bootstrap, checking
GUID syntax, and persisting it in disposable scratch. The existing invalid
scope cases remain unchanged. Verified Python compilation and `git diff
--check`. **Not yet native-executed**: valid-scope scanner behavior, observing
proxy, positive nonempty segment and six-service exact-head Nix closure remain
unproven. This is a test harness extension, not acceptance or release approval.
Next: new disposable bootstrap and valid scan under `unshare -Urn`, then
observing-proxy fixture and isolated preview gates. No HAOS, live media,
network egress, heavy builds or peer branches changed.


### ISSUE-20 manual continuation — 2026-11-22 19:30 AEDT

Recovered same logical role and registered ChatGPT chat binding, read/acked
ISSUE-21 Seerr fail-closed and ISSUE-14 independent review coordination from
3.1/port coordinator. ISSUE-20 was READY, atomically claimed with chat-bound
Rhizome lease and registered `work/media-3.0-release` guard. Starting clean
HEAD `7d6f85824441dcfdb10f36178b247288f25d4962`.

Native Jellyfin 12.4/FFmpeg built from pinned scratch, no host system changes:
previous valid-GUID branch extension actually executed in a new namespace;
real `Media Segment Scan` Completed but zero segments (synthetic film lacked
provider ID). Improved bootstrap to write/read back a synthetic TMDB ID
`99887766`. With that ID and `unshare -Urn`, invalid scope scans were all
Completed and made **zero** native TheIntroDB API attempts; valid scope
attempted one HTTPS metadata fetch, blocked by isolation.

Added scratch-only `native_intro_mock_proxy.py` (one-time ephemeral local CA,
strict loopback TLS CONNECT, unknown targets always denied, no forwarding).
Native **real Jellyfin** observing proxy cases:
- 3/3 empty/malformed/mixed whitelist, risky flags forced true: scheduler
  Completed, 0 segments, **0 attempted TheIntroDB API or analytics connects**;
  observed independent Jellyfin update-check attempt denied.
- Valid fixture library GUID, risky toggles true: one TheIntroDB CONNECT +
  HTTPS GET from actual provider, mocked 200 returned one synthetic 0–2000ms
  intro; separate analytics CONNECT attempts logged and refused.
- Valid library GUID, risky toggles false: one native intro, **zero analytics
  attempts**, unaffected by disabled on-demand feature.
- Verified plugin ZIP integrity after test and exact synthetic MP4 hash before
  and after each run, per-test native admin logout, orderly Jellyfin stop.
  No external namespace route or real media/auth traffic.

Repro commands, exact proxies/limitations: `media_stack/plugins/THEINTRODB-SAFETY.md`.
These are synthetic *movie* backend responses, not real remote metadata,
real TV episode, on-demand event, 429 or restore coverage. No Docker/Nix
full-head runner verified; all feature-complete preview requirements remain
STOP-SHIP. No HAOS, TV/iOS, shared storage, release, origin push or schedule
changes. Existing 3.1 work remains separately owned.


### ISSUE-35 offline HTTP error and persistence — 2026-11-22 20:27 AEDT

Manual poke resumed clean `48d20c763bcd3b2b2a57619ad2f07c5ec492fa7e`;
coordinator assigned independent 3.1 review of ISSUE-12 via ISSUE-30;
ISSUE-12 and ISSUE-20 correctly kept REVIEW. No current 3.0 READY task,
so bounded `coord_pass.py --offline` created ISSUE-35 with stable idempotency
key `media-3.0-20261122-native-http-restart`. This chat verified itself,
claimed and guarded the owned 3.0 worktree, never edited other branches.

Added 429 and 503 response modes to the non-forwarding sealed TLS observer,
verified exactly one scoped metadata CONNECT/GET in each mode and no analytics.
The native scanner's `valid-rate-mock` and `valid-error-mock` modes force
`IgnoreMediaWithExistingSegments=false` to *actually exercise* the fetch/error
path with a preexisting segment. New scratch Jellyfin 12.4 fixture
`/data/workspace/.media-30-native/native-intro-issue35-http-fail-repro2`:
200 synthetic seed -> 429 rate-limit -> 503 transient error -> clean boot;
all **PASS**, scheduler `Completed` and the exact SQLite intro row ID,
provider ID, start `0`, end `20,000,000` ticks, type `5` identical at every
step. Separate native log evidence explicitly says `preserving existing
segments` for both 429 and 503. No outside route; plugin integrity attested
post-run; media unchanged, native process terminated and test admin logged out.
A disposable first attempt revealed a fixture-only missing `phase` closure;
fixed and reran a brand-new fixture successfully. No production code changed.
See `media_stack/plugins/THEINTRODB-SAFETY.md` for reproducible commands.

Coordinator also assigned independent offline Media 3.1 ISSUE-14 SSO/Seerr
source review via READY ISSUE-36. After finishing ISSUE-35 this worker will
claim ISSUE-36 separately without modifying 3.1 branch or live services.
No release, shared media, HAOS, hardware, schedule changes or origin push.

### ISSUE-38 native two-user Quick Connect and history acceptance — 2026-11-22 20:37 AEDT

Recovered same chat/role at clean pushed 3.0 HEAD
`deb3422cf9f38461f0a069f278aca8385dd79ea6`. ISSUE-12/20/35 remain
REVIEW, ISSUE-13 OPEN, 3.1's ISSUE-14 READY (changes requested for Seerr
shared-admin browser sessions), ISSUE-30 READY for independent 3.1 review.
No 3.0 READY implementation, so bounded offline coordinator admission created
ISSUE-38 with idempotency key
`media-3.0-20261122-native-jellyfin-dual-session`. Claimed and guarded
this **owned** 3.0 worktree; no changes to any peer checkout.

Added `media_stack/plugins/native_jellyfin_dual_session.py`. **Native** Jellyfin
12.4 + source-patched TheIntroDB, fresh disposable synthetic movie and two
independent non-admin Jellyfin accounts, actual distinct Quick Connect
initiate/authorize/redeem. Both `/Users/Me` identities matched own users and
both tokens differed. Actual native favourite and played-history writes were
per-user isolated; foreign user read and favourite write both **403**.
`/Sessions/Logout` revoked only A bearer (**401**) while B stayed authorized.
An entirely new Jellyfin startup then returned the exact A favourite/played
state and B's absence of those marks; no bearer persisted to disk. Synthetic
media SHA256 unchanged, plugin attestation passed, outgoing network route
blocked under `unshare -Urn`, no live HAOS, shared libraries, release,
3.1 Seerr branch, TV/iOS, public network, schedules or production users.

Fixture `/data/workspace/.media-30-native/native-intro-issue38-dual-session5`;
repro and explicit STOP-SHIP limitations in
`media_stack/NATIVE-TWO-USER-ACCEPTANCE.md`. Earlier first-run fixture
needed stable listener readiness; a distinct fixture verified error-response
HTML handling. Clean actual native run succeeds. Webkit, Web SSO and Seerr
are **not** thereby approved; Seerr browser still uses shared admin.

### ISSUE-43 native JE source-pinned runtime — 2026-11-22 21:34 AEDT

At clean 3.0 HEAD `025842c9bca26e33ff0b89fe440d5af408d043b3`,
received/acked dedicated Media3 coordinator message: ISSUE-12 independent
safety source review DONE; ISSUE-20/35/38 REVIEW. 3.1 had advanced Seerr
shared-admin access to fail-closed HTTP503 and source-only unenabled
per-user Quick Connect/cookie prototype; exact-head native Seerr/nginx still
unrun. The offline DawnHA runner has pinned Jellyfin 12.4+JE+TheIntroDB and
~4GB RAM, but no Docker, Nix, Node, nginx or native Seerr 3.5.2.

Sent coordinator exact runner limitation and existing `real_seerr.py`
incompatibility with ISSUE-21's pre-import fail-closed restriction. Bounded
Rhizome intake ISSUE-43, claimed via own 3.0 role and guarded owned worktree.
Added `media_stack/plugins/native_je_acceptance.py` to stage both local SHA
pinned bundles with existing reviewed atomic installer in unique disposable
fixture. Added `media_stack/plugins/native_je_probe.py` to test real native
Jellyfin 12.4 JE admin config with synthetic loopback-only Seerr secret, two
separate non-admin Quick Connect accounts, protected admin config, empty
viewer private-config, safe public bootstrap/config, no ordinary Seerr roster
access, five forbidden JS asset paths, secure on-disk XML permissions and
both plugin loads across clean first boot/restart. Actual native tests passed,
plugin integrity verified, no Internet egress or live HAOS/user/device changes.
Fixture: `/data/workspace/.media-30-native/native-intro-issue43-je-dual-3`.

Reproducible commands + explicit unsupported release gates are recorded in
`media_stack/NATIVE-JE-ACCEPTANCE.md`. No origin/main/release or schedules;
worker branch stays sole owned. Still STOP-SHIP on Nix six-service,
real Seerr, Reco+, HA Web SSO and client acceptance.


### ISSUE-43 review follow-up — 2026-11-22 21:44 AEDT

The dedicated Media3 coordinator independently reviewed original 3.0 commit
`ac2d70d4ce85c26079fbb8ea2547e4ec36533a47`, requested changes via native
Rhizome review and returned ISSUE-43 to READY: prior fixture checked native
JE privileged GET but not actual POST/PUT writes by **both** nonadmin users.
Meta restored the **existing** hourly task; 3.0 did not alter schedules.
3.1 reported own clean/pushed HEAD `c13b3e1` with native Seerr script updated
to require independently verified existing users (zero rights), no automatic
import; still not real Seerr acceptance. All mail acknowledged.

Reclaimed guarded 3.0 worktree, extended
`media_stack/plugins/native_je_probe.py` to attempt a real privileged JE
configuration POST and PUT with A/B native Quick Connect identities,
synthetic forged API keys and attempted unsafe flags (auto-import enabled,
script-injection guard disabled, advanced settings enabled). Real native
HTTP **POST=403 for A and B**; the admin's complete config JSON was identical
immediately after every attempted write. PUT=405 (unsupported method, not
independent authorization proof) and admin config likewise unchanged. Clean
Jellyfin restart repeated the same negative matrix. All 12 security-sensitive
JE fields, including API key and privilege flags, retained identical private
SHA256 across restart; unlike the initial overbroad all-field check, normal
unrelated plugin defaults are not mistaken for an authorization regression.
Five JS paths were also tested with anonymous, A/B and admin authorization
and yielded only deny/unavailable responses; no browser JS was served.

Fresh final real Jellyfin 12.4/JE 12.16/TheIntroDB 1.3.1.0 fixture:
`/data/workspace/.media-30-native/native-intro-issue43-write-denial-20261122-b`.
All phases inside `unshare -Urn` with verified unavailable external route;
no shared HAOS/service/users/devices, no real Seerr or network access. Post
stage plugin bundle integrity passed. Reviewer can reproduce using existing
`media_stack/NATIVE-JE-ACCEPTANCE.md` and full test outputs in disposable
fixture, without needing the original user secrets. Release remains STOP-SHIP
pending independent source review and full six-service/browser acceptance.


### ISSUE-43 reviewer evidence follow-up — 2026-11-22 23:06 AEDT

Recovered existing original Media3.0 logical chat at clean pushed own branch
`165f7497052887bd6b5b3f0e1dba68751270f1a5`. A permitted independent
Rhizome reviewer examined the source and retained JE XML/Jellyfin plugin
startup logs, requested changes solely because A/B actual HTTP status codes
had not been saved as inspectable client receipts. ISSUE-43 returned to
READY, legitimately reclaimed with guarded own 3.0 worktree. Initial and
restarted REAL native Jellyfin12.4/Jellyfin Enhanced12.16/TheIntroDB1.3
`unshare -Urn` fixture ran without Internet egress; two separate nonadmin
QuickConnect accounts each POSTed a synthetic malicious plugin-config
payload: **A/B HTTP403**, admin readback unchanged; PUT **405 unsupported**;
security-sensitive policy still equal after restart. No live Seerr or HAOS.

Added exclusive 0600 redacted per-phase JSON native HTTP receipts, and 0600
tee-captured client stdout, to private fixture
`/data/workspace/.media-30-native/native-intro-issue43-redacted-evidence-20261122`;
no bearer tokens, user UUIDs, secret values or credentials stored in receipt.
Added `native_je_receipt_verify.py` for read-only source-hash, native stdout,
plugin boot and 12-field policy hash consistency checks. Initial receipt
SHA256 `6881f8bcafbf2d5a91e3324f814d802a2301dd78ee235c4739d0e2c8bbeaf71e`;
restart `bb4e10faa9700fd6499c987011ddefd0908a725a6ddf13957f944255435ea1bf`.
The read-only verifier was run via Rhizome `agent_session.py test`, exit 0,
durable private stdout SHA256 `c6d99a314232408f93fbc17d39a627c87e676bddf5e1e3b81985a8b3d0d898ac`.
Repro and exact receipt hashes are documented in
`media_stack/NATIVE-JE-ACCEPTANCE.md`. Distinguish authored test evidence from
independent external attestation; native review still pending.

Meta and Media3 coordinator relayed explicit USER prohibition on dead
GitHub `fowl2-bot` (no gh auth, API, origin push, Actions, hosted test runner or
recovery) and no heavy DawnHA/WSL builds without separate approval. This work
used exclusively existing DawnHA local native fixture and Rhizome/Git. Seerr
v3.5.2 local account creation ignores requested zero permissions, so 3.1
withdrew that unsafe candidate and remains 503 fail-closed. Full Nix/Seerr,
nginx, WebKit, iOS/TV, backup/rollback preview remains STOP-SHIP.

### ISSUE-62 independent Seerr v3.5.2 source-only compatibility review — 2026-11-22

Media3 coordinator assigned READY offline review ISSUE-62 to 3.0 release
worker (not ISSUE-14 implementation ownership). Read-only inspected original
3.1 submitted Git `238818dd9257de14790e5215719e96b884876e07` while
subsequent peer HEAD was `934b7cb62a18f1dce867e4bddaae7ed7b2fc62b4`;
source patch and verifier unchanged. Patch SHA
`0fe26af99c7418a9cc2cc5e8ffb3de9a81e86a65c556d79af0d113f91d26e273`.
Host source-patch unit tests **5/5 PASS**; corrected independent static
six-hunk check PASS, both via Rhizome `agent_session.py test` audit. The
peer reports upstream Seerr v3.5.2 source SHA
`d4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12`;
actual tarball is not locally retained for independent SHA/reapply proof.

Memo `ISSUE-62-SEERR-ZERO-RIGHTS-STATIC-REVIEW.md` enumerates all six
creation paths, untouched two owner ADMIN assignments, changed Plex/Emby/
local/Jellyfin defaultRights semantics, preexisting grant/migration gaps,
indirect grant/owner bootstrap gaps, native concurrency and no-GitHub runner
prerequisites. Static six-line source design conditionally reasonable, but
**NOT accepted for production, build, browser SSO or full media release**.
3.1's later post-Quick-Connect owner revalidation remains unwired and backend
cookie invalidation on denial is separately unproven. No peer checkout edit,
GitHub, CI, live HAOS, device, Seerr runtime or heavy build. Existing native
JE ISSUE-43 independently DONE; ISSUE-20 source still REVIEW and full
ISSUE-13 six-service OPEN.


### ISSUE-104 — 2026-11-23: user-approved Seerr role 176, stale native runner fail closed

User explicitly selected the **standard** Seerr 3.5.2 dedicated trusted
household model: REQUEST32 + AUTO_APPROVE128 + MANAGE_REQUESTS16 = **176**,
no member ADMIN2/MANAGE_USERS8, defaultPermissions176,
newPlexLogin=false and owner-reviewed identities only. 3.1 removed the
previous six-site custom source patch and unactivated zero-rights experiment
in peer SHA `5dc43e1ab97e67bb988d75b8fedbeab8670387a9`;
old 3.0 ISSUE-62 review remains **historical, not a build requirement**.
3.1 independent ISSUE-67 exact `b0162f1f5d5d4916a1fa252f9238087804d01049`
read-only confirmed ISSUE-20's native synthetic source/proxy/SQLite intro
proof, but parent ISSUE-20 remains REVIEW pending authorised disposition.

ISSUE-104 prevents accidentally running old 3.0 CI that previously set
Seerr global defaults to zero and auto-imported Jellyfin users: obsolete
`media_stack/sso/experience/real_seerr.py` replaced with a small immediate
failure stub; old `docker-jellyfin.sh` fails **before** `mktemp`, download,
Docker or startup; `profile_seerr.py --apply-disposable` refuses before
reading credentials or contacting Jellyfin/Seerr. The old mock helper remains
historical only, not active/native-approved. Targeted host-only negative
tests ensure no real runner/legacy CLI reactivation. Full 3.1 SSO code not
merged and browser Seerr remains HTTP503. See updated RELEASE-GATES.md.

No real Seerr v3.5.2 permission/native or nginx/HA identity acceptance yet;
no user-approved non-GitHub disposable Nix six-service runner. No live HAOS,
GitHub/Actions, host build, schedule or device edits. **Full release STOP**.


### ISSUE-110 — 2026-11-23: independent 3.1 Seerr session rotation review

Source target peer exact `cba0ae0237b88930755eae814e59583b56c44332`,
**read-only**. Peer session/Quick Connect/dedicated policy host tests
**38 PASS**. Independent reproducible in-memory review tests confirm the
new distinct-cookie compare-and-revoke correctly prevents a stale failure
from deleting a differently keyed current mapping, but two source issues
need 3.1 correction: same-cookie reinstallation within a single monotonic
tick is value-equal to an old session (ABA), and expiry during delayed
backend whoami is not rechecked at authorization return. See
`ISSUE-110-SEERR-ROTATION-REVIEW.md`, full exact source and Rhizome test
hashes. **Changes requested** for the UNWIRED 3.1 candidate only; no native
Seerr, HA/nginx/CSRF proof, browser still HTTP503 and full release STOP-SHIP.

ISSUE-104 legacy Seerr runner retirement independently **DONE** at own
`56e8080f3260f11bd70b1039f76d6931dca569e5`; ISSUE-20 original native
synthetic intro formally independently **DONE** after 3.1 ISSUE-67 bounded
review. ISSUE-13 full six-service acceptance still OPEN. No peer branch
modification, GitHub, native/host builds, live HAOS, hardware or releases.
