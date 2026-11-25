# Required feature-complete preview gates

No reduced MVP or unannounced deferral. Each item needs exact tested
Git SHA, version/host and evidence; host mocks cannot substitute for
actual Jellyfin, WebKit, iOS or TV tests.

| Required acceptance | Owner | Evidence |
| --- | --- | --- |
| Exact-head Nix/HAOS six-service startup | 3.0 | Disposable full image, initial startup, restart, rollback, persistent volume and secrets |
| TheIntroDB first-load safety | 3.0 | Deny unscoped fetch/scans BEFORE plugin process starts, including failure/restart |
| JE/Reco+ native plugins | 3.0 + 3.1 | No browser injection; JE JSON public-config; Reco+ two-profile native recommendations and restart |
| Subtitles, intro and metadata | 3.0 | Real scoped download, actual skip segment, metadata safety and temporary admin token revocation |
| Household profiles and HA Web SSO | 3.1 + 3.0 | Two users, native Quick Connect, Web unlink/logout without native token revocation, history isolation |
| Seerr household permissions (approved design, not native acceptance) | 3.1 + 3.0 | Unmodified pinned Seerr 3.5.2, dedicated trusted household only; exact member mask 176 = REQUEST(32) + AUTO_APPROVE(128) + MANAGE_REQUESTS(16), no ADMIN(2)/MANAGE_USERS(8) or extra bits; admin owner separate; defaultPermissions=176 and newPlexLogin=false; reject unknown/unapproved/duplicate/mislinked members, no guest auto-create. **Explicitly enable and verify native `network.csrfProtection`** (fresh install default is **false** in pinned image), pass matching native `_csrf` cookie and `X-XSRF-TOKEN` header pairs for mutations and reject missing/mismatched pairs; enforce authenticated native session rights, logout/rotation/expiry independently, since a full valid CSRF pair is neither user-bound nor independently time-expiring. Native real user-cookie roles, two sessions, denied settings/user admin, HA/nginx CSRF and per-request binding required |
| TV Tizen | deferred 3.2 | User-approved sideload, source/signing risk reviewed, Q70A playback/skip and pairing |
| BookPlayer iOS | deferred 3.2 | User-approved actual downloads, chapter/offline and read-back resume or user-accepted limitation |
| Operability | 3.0 | Backup/restore, resources, correct auth/exposure, preview/stable not concurrent |
| Release decision | User + 3.0 | All required gates verified and explicit approval |

Ebooks 2.7 excluded.

## 2026-11-22 interim evidence (3.0, not release approval)

ISSUE-12 native TheIntroDB source-hardening: **source build + 101 xUnit PASS;
real portable Jellyfin 12.4 first boot and five restart scenarios 6/6 HTTP
200 and plugin loaded; isolated network namespace guaranteed zero external
egress; source/installer/audit pins verified**. See `media_stack/plugins/THEINTRODB-SAFETY.md`
for hashes, tests and caveats. **TheIntroDB gate is not fully complete**:
real public backend and full end-to-end user/device evidence remain pending.
ISSUE-20 later supplied synthetic positive/negative observing proxy evidence;
ISSUE-67 independently corroborated that bounded fixture, but no public
metadata/on-demand/TV/full-stack evidence. A Jellyfin portable binary outside the Nix image does
not pass six-service Nix, JE/Reco+, WebKit, Seerr rights, or device gates.
Release remains blocked until every row above has its own exact-head and
user-approved evidence. No change to required features.

Additional ISSUE-12 native negative scanner (2026-11-22): a synthetic movie
was indexed in real Jellyfin 12.4; the Media Segment Scan task was manually
started and confirmed `Completed` in **three** malformed whitelist cases,
with native TheIntroDB provider DEBUG invocation and 0 unscoped segments.
See `media_stack/plugins/THEINTRODB-SAFETY.md`. This strengthens the
first-load safety gate but does not complete valid online segment, attempted
egress observation, or full-stack release gates. **STOP-SHIP unchanged.**

## ISSUE-20 scoped native observing-proxy evidence — 2026-11-22

The isolated real Jellyfin 12.4 + patched TheIntroDB 1.3.1.0 scanner now
passes three **identified-movie** invalid-scope cases with **zero observed
TheIntroDB API/analytics CONNECT attempts**, despite both risky options
forced true and an identifiable TMDB source ID. Valid-library scanner with
sealed loopback TLS/HTTPS proxy returned one synthetic 0–2000 ms intro;
Jellyfin persisted the segment. A separate valid scope with on-demand and
telemetry OFF likewise produced one segment with **zero analytics** attempts.
Non-TheIntroDB background update connections were denied by the proxy and
external network namespace. See `media_stack/plugins/THEINTRODB-SAFETY.md`.

These satisfy a narrow negative + positive **synthetic controlled backend**
acceptance, not actual public provider metadata, on-demand/error/restore
coverage, public provider metadata/episodes, native Seerr/Reco+/SSO or
exact-head six-service Nix image. Independent 3.1 ISSUE-67 is DONE for
this bounded synthetic HTTP/SQLite proof, but original ISSUE-20 remains
formally REVIEW awaiting authorised independent disposition. **All unverified rows remain STOP-SHIP.**

## ISSUE-35 verified native 429/503/restart preservation — 2026-11-22

Actual isolated Jellyfin 12.4 with TheIntroDB source-patched plugin and a
sealed localhost-only TLS backend: 200 seed persisted a synthetic 0–2000ms
intro; real native Media Segment Scan after 429 with Retry-After 60 and 503
both retained the *same exact SQLite ID, provider, timestamps and type*.
A separate clean Jellyfin restart served the unchanged persisted segment.
No external network route, analytics disabled, no live deployment. Detailed
repro steps and boundaries in `media_stack/plugins/THEINTRODB-SAFETY.md`.
Remaining full-service, real-metadata, on-demand events and physical clients
still **STOP-SHIP**.

## ISSUE-38 isolated actual native two-user Jellyfin smoke — 2026-11-22

Source-pinned real portable Jellyfin **12.4** in private `unshare -Urn`
fixture: 2 distinct non-admin users signed in through independent actual
Quick Connect native flows, checked their `/Users/Me` identities, favourites
and played history remained isolated, foreign read and foreign favourite
write were rejected **403**, logging out A invalidated its old token **401**
while B remained authorized, and both users' user data persisted correctly
across a fresh Jellyfin restart. Native plugin attestation and network
isolation passed. Reproducible script + exact endpoints/limitations:
`media_stack/NATIVE-TWO-USER-ACCEPTANCE.md`.

This is **not** HA Web SSO/nginx/Seerr, real client UI, or six-service Nix
acceptance; independent 3.1 review found its Seerr shared-admin browser
login violates per-household identity. **STOP-SHIP unchanged.**

## ISSUE-43 isolated native Jellyfin Enhanced server-only privacy — 2026-11-22

Real Jellyfin **12.4.0** loaded reviewed/pinned JE **12.16.0.0** and
TheIntroDB **1.3.1.0** on native first boot and clean restart. Two separate
non-admin Quick Connect principals could not read JE administrator config or
Seerr roster; private-config was `{}`, synthetic key absent from public-config
and bootstrap, all five browser JS asset paths returned 404, JE XML mode 0600.
A synthetic loopback Seerr API key was saved only into disposable admin config;
no real Seerr backend/SSO was run. Reproduction and limits:
`media_stack/NATIVE-JE-ACCEPTANCE.md`. Full native Seerr/nginx, Reco+ installable
and six-service Nix preview remain **STOP-SHIP**.

**ISSUE-43 independent review remediation:** two real nonadmin Quick Connect
bearers A/B each attempted POST of a forged synthetic JE key, disabled
script-injection guard and enabled auto-import against the privileged JE
configuration. **Both POSTs returned 403** on initial and clean restarted
Jellyfin; immediate full admin readback was unchanged after each. PUT attempts
returned **405** (method unsupported; not a separate auth proof), with no
mutation. All 12 security-sensitive JE fields (including key and flags) had
identical SHA256 digests across restart; anonymous/nonadmin/admin probes of
all five JS asset paths found no successful payload. Independent Rhizome
review subsequently approved ISSUE-43 as DONE at 3.0 Git `e3ff465`,
**only for native JE server-only privacy**; Seerr and full-stack gates unchanged.


### ISSUE-43 redacted native HTTP verification receipts — 2026-11-22 23:06 AEDT

Reviewer requested saved native client HTTP-status proof, not source or
logic changes. A fresh private `unshare -Urn` Jellyfin12.4/JE12.16/TheIntroDB
first-boot + restart wrote **0600 redacted A/B POST403, PUT405** JSON
receipts and 0600 client stdout, plus startup logs. The read-only verification
script confirms both A/B denied, no full admin-config mutation, same 12-field
policy digest across process restart, all 20 JS endpoint checks and both
pinned native plugin loads. Receipt SHA256 and exact reproduction in
`media_stack/NATIVE-JE-ACCEPTANCE.md`; Rhizome `agent_session.py test` exit 0.
These are independently inspectable **source/test-produced** receipts, not
external attestations or permission to run Seerr. The meta independent
reviewer re-ran the read-only verifier and marked ISSUE-43 **DONE**;
this is not real Seerr/SSO, Nix, client or release proof. No GitHub runner,
live HAOS, Nix build, client or release.


## 2026-11-23 current Seerr household role and retired 3.0 runner (ISSUE-104)

**User-approved design supersedes previous 3.1 zero-rights custom source
patch** (historic 3.0 ISSUE-62 review is retained for audit only). Standard
**unmodified Seerr v3.5.2** serves a dedicated, *trusted* HA household,
never general guests. Its ordinary member permission mask is **exactly 176**:
REQUEST(32) + AUTO_APPROVE(128) + MANAGE_REQUESTS(16). It deliberately
permits a trusted user to manage other members' requests and may trigger
automatic downloads; it does **not** include ADMIN(2), MANAGE_USERS(8) or any
other permission bit. Initial independent Seerr owner retains ADMIN.
The Seerr operator/default settings are `defaultPermissions=176` and
`newPlexLogin=false`. Only explicitly approved, independently associated
HA owner ↔ nonadmin Jellyfin GUID ↔ pre-enrolled Seerr user IDs can sign in;
never create/import any unknown, guest or mismatched Jellyfin user
implicitly. Exact roster must be reconciled and non-owner members must
have 176, not 0, 32, 128 or 40. This is an **approved design decision**,
not evidence that Seerr behaves as intended yet.

The older **3.0** `media_stack/sso/experience/real_seerr.py` command and
`docker-jellyfin.sh` launcher have been retired and now **refuse before any
credentials, HTTP, Docker, downloads or startup**. Likewise the legacy
`profile_seerr.py --apply-disposable` CLI refuses its previously permitted
automatic import; old mock helper/source remain historical only, not an
approved household integration. The reviewed 3.1 specialised role-176
implementation is **not merged into 3.0** pending actual native acceptance.
Run `media_stack/local-ci.sh` for non-networked host regressions only.

Required **real** Seerr v3.5.2 pinned native test: verify permission enum,
AUTO_APPROVE and MANAGE_REQUESTS on two independent household actors, and
strict refusal of user/settings management, unknown/guest account creation,
foreign/duplicate profiles, altered rights and owner takeover. Verify
Jellyfin and Seerr Quick Connect each yield distinct bound identities and
independent cookies, including logout/revocation/expired and malformed
sessions, restart, CSRF, forged and cross-account cookies, and HA/nginx
per-request identity mapping and path-normalisation guards. Disable all
browser `/seerr/*` routes with HTTP **503** until the complete native flow
passes and an authorised independent reviewer accepts it. No hidden
backdoor shared admin browser session or client-supplied X-Api-User.

**ISSUE-67** independently reviewed original ISSUE-20 synthetic positive
movie/media-segment and sealed network proxy results (3.1 SHA `b0162f1`).
Formal independent native **ISSUE-20 is DONE** for that bounded synthetic
TheIntroDB scope only; public metadata, real episodes, clients, Seerr/SSO
and full six-service **ISSUE-13 OPEN** remain unverified. Other approved native-only ISSUE-35/38/43
remain separate narrow results. No live HAOS, banned GitHub fowl2-bot route,
Actions, unapproved host builds/Nix, WebKit/iOS/TV, or release. **STOP-SHIP**.


## 2026-11-23 independent Seerr session rotation review (ISSUE-110)

Read-only independent source/test review of 3.1 unactivated source at exact
`cba0ae0237b88930755eae814e59583b56c44332` confirmed 38/38 host
session/QC/policy tests PASS. The new distinct-cookie `_revoke_if_current`
logic protects a newer binding from a stale failed old request **when the
stored values differ**. Independent adversarial in-memory reproductions
found two remaining source-candidate bugs: same-cookie `install()` with
identical expiry can create a **value-equal ABA generation** and let a stale
request revoke/accept against the new install; expiration during delayed
backend `whoami` is **not rechecked before forwarding** an already-expired
cookie. Exact tests/lines/limits in `ISSUE-110-SEERR-ROTATION-REVIEW.md`.
**CHANGES REQUESTED** to 3.1 for two source safeguards, not a claim of a
real Seerr exploit or authorisation for live ingress. Browser stays 503,
Seerr trusted household role176 unchanged, native/HA nginx/CSRF/Seerr
acceptance and full release still **STOP-SHIP**.

## 2026-11-24 independent Seerr native CSRF fixture gate (ISSUE-169)

**STOP-SHIP: native Seerr browser mutations with CSRF disabled are not an
acceptable household-authentication proof.** 3.1's native-pinned Seerr
3.5.2 image audit (`f324e291ec3d428783a835ab784e53895897b1e4`,
`SEERR-352-PINNED-NATIVE-AUDIT-2026-11-23.md`) reports shipped
`/app/dist/lib/settings/index.js:254` fresh `network.csrfProtection=false`
and conditional `csurf` registration in `/app/dist/index.js:192-205`.
The exact shipped image also shows `MANAGE_REQUESTS` middleware preceding
already-approved 409, but does not prove genuine browser session protection.

Independent read-only source audit of 3.1 `real_seerr.py:32-55,343-387`
found **no** explicit `csrfProtection` setting, CSRF token acquisition,
or token/header forwarding in its user-cookie state-changing request helper;
its cookie-only synthetic fixture's **30/30 tests still pass**. These tests
cannot establish CSRF enabled even when they eventually run on genuine
native user cookies. Full evidence and required no-CSRF/mismatched-CSRF
negative and valid token positive native acceptance:
`ISSUE-169-SEERR-CSRF-NATIVE-FIXTURE-REVIEW.md`.

The 3.1 Podman `network=none` Jellyfin/Seerr HTTP200 two-service smoke is
real native availability evidence, **not** two genuine Seerr user sessions,
per-request Jellyfin owner revocation, CSRF/logout, HA/nginx route, six-service
image, or feature release proof. `/seerr/*` remains HTTP 503 until those
separate gates are accepted.

## 2026-11-25 peer 3.1 native evidence and CSRF gate correction

**Seerr CSRF native contract:** The 2026-11-24 ISSUE-169 requirement
that a CSRF token itself reject a wrong user or expire was over-specific.
The pinned Seerr 3.5.2 `@dr.pogodin/csurf` 1.16.9 double-submit
middleware accepts a valid `_csrf` secret-cookie and matching
`X-XSRF-TOKEN` header with **no binding to a Seerr login principal
and no independent token TTL**. In an actual isolated rootless
`--network none` middleware test, valid pair gave HTTP204, omitted
header HTTP403, mismatched pair HTTP403, and a complete pair
transplanted together still HTTP204. Browser release acceptance must
independently prove separate real `connect.sid` principals,
role32 negative versus role176 positive, logout/rotation/expiry,
and HA/nginx origin, **even if a valid complete CSRF pair is reused**.
Explicitly enable `network.csrfProtection` (fresh native default
**false**) and verify true after restart. Peer source
`4d806863508471d00496dc9e9c91d6857ef0173a` added native
CSRF-on assertions, paired cookie/header flow and HTTP probes;
`4abb32926192ff63ee73c08a748d867b977743cd` fixed the
final admin mutation and introduced all-mutations AST coverage.
Host tests passed; genuine authenticated two-user Seerr+HA nginx
acceptance was **not run**. See original reviewer memo's dated
factual correction and peer `SEERR-352-REAL-CSRF-FIXTURE-2026-11-24.md`.

**Actual component HTTP, not six-service acceptance:** Peer
`72d0c6d5997325c48c9c225f66053d63a7f5537e` probed
pinned Jellyfin 12.4 and nginx 1.28 in a rootless network-none
pod: **15/15 actual basic HTTP** scoped prefix checks; protected
Jellyfin HLS had no authenticated user. Peer
`c5fa4ccfeafba9c2b307a852ad29aab7a67e8431` fixed
an actual synthetic browser credential forwarding leak in the
TEST-ONLY proxy and achieved **25/25 observing-upstream HTTP**
tests including *synthetic* ranged HLS and WS101; not real
authenticated Jellyfin HLS/WS. Peer
`384e0320426ac0194b5f5ab4c3594b958413b832` added a
source-only Jellyfin Web `menuLinks` entry to existing trusted
`/jellyfin/pair`; follow-up
`50fc979cc2143b5b4e842db974d25bf5ac4b5d90`
recorded **14/14 manual actual isolated nginx-to-UNIX HTTP**
tests, with the standalone wrapper's whole-run result **lost**.
Fresh Jellyfin 12.4 returned stock `/web/config.json` JSON.
The stock menu opens a NEW TAB; it is **not** a startup
Netflix-like profile picker, and actual HA Supervisor trust,
iOS WebView/Tizen and per-browser generation-stale stream
cutoff remain unverified.

**Bonfire and Add Profile:** Peer
`3bc7a75d4a0d08a43fca012607ad12f7d3030f8d`
pinned real Bonfire 2.1.1 source and released ZIP SHA256
`77c72c047048a404f978127d55f51f69db8aeaa6ec2099ddd8a569f464ead6be`.
Peer `f499013905c139f7d3a3e33c3c2eff7cbc477bfe`
actually loaded the DLL on isolated pinned Jellyfin 12.4:
public info/JS HTTP200, privileged endpoints HTTP401;
plugin was **disabled** at first install. This is native load
proof, not enabled linked-account or playback proof. Pinned
source distinguishes consent-based Linked Accounts from
disruptive make-profile conversion (password rotation/native
session revocation); never replace an existing Jellyfin identity
just to render profiles. Peer
`a5be556d1ddd7e8996ca401a028ba846e1106787`
added source-only durable, owner-scoped Add Profile intents,
known-UID recovery, root-audited unknown-effect retirement and
permanent tombstones. No real Jellyfin user was created in
these host fixtures. Independent 3.0 source-focused test on
`50fc979cc2143b5b4e842db974d25bf5ac4b5d90`:
**71/71 passed** (profile create/recovery, menu and broker session).
Bonfire linked-client adoption and real HA browser generation
bindings remain unverified.

**Full release stays STOP-SHIP:** ISSUE-13 still OPEN; none of
these separate pods, test-only proxies, source tests or plugin
load checks proves exact six-service Nix/HAOS image startup,
restart/rollback, media volumes and backups, genuine Seerr
cookie/CSRF/logout, real authenticated media HLS/WS or actual
user-approved iOS/TV acceptance. Retain `/seerr/*` **HTTP503**;
no production enablement or release approval.
