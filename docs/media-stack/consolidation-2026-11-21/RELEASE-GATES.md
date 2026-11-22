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
| Seerr rights | 3.1 | Explicit per-user rights, no browser-selected identity, no auto-grant |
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
real identified-media segment generation and observing attempted outbound
requests are pending. A Jellyfin portable binary outside the Nix image does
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
coverage, independent review of ISSUE-12, native Seerr/JE/Reco+/SSO or
exact-head six-service Nix image. **All unverified rows remain STOP-SHIP.**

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
all five JS asset paths found no successful payload. Independent re-review
still pending; Seerr and full-stack gates unchanged.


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
external attestations or permission to run Seerr. An independent review is
still required. No GitHub runner, live HAOS, Nix build, client or release.
