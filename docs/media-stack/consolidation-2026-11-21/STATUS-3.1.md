# Media Stack 3.1 Identity & Experience status
Updated: 2026-11-21 10:38 AEDT
Branch: work/media-3.1-identity; remote dawnha.
Worktree: /data/workspace/haos-media-3.1-experience.
State: Fresh successor checkout from coordinator consolidation efe6fd9.
Await final 2.1 experience and 2.2 profiles handoffs. Existing code is
integrated but recent Web/native session and Reco+ native/runtime tests
have not been accepted. No live changes.

## 2026-11-21 bootstrap execution
Worker media-stack-3.1-identity acknowledges enrollment. Task 6b00dc568dec81918f472b67e4cfc305; chat ID not observable; no wake registration or schedule changes. ISSUE-14 claimed by ULID after display-ID wrapper error. Baseline 65fb196df57c217f4b55d1f22bf7383e2d09b25d; reviewed final 2.1 b25e0dcccc95253c036ab254129e89bba945b91e and 2.2 e72d543efdffa9850bbdea05923ce44d0f5e282d. Local experience unittest discovery: 56 tests OK in 3.683s (mock/offline evidence, not real runtime acceptance). No source implementation yet. Next: add negative cross-user and Seerr default-permission race tests; coordinate isolated native fixture with 3.0. No live changes or background processes.

## 2026-11-22 regression checkpoint
ISSUE-14: added post-import defaultPermissions drift rejection and duplicate import-response identity rejection in disposable Seerr bridge. Added mock race/duplicate tests. `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s media_stack/sso/experience -p 'test_*.py' -q`: 58 tests OK (3.687s). Race detection is NOT atomic and does NOT roll back already created users; production provisioning remains blocked pending an atomic zero-permission contract. No native Jellyfin/Seerr runtime or iOS/TV acceptance performed. No live services, devices or release touched. Next: negative Web selector regression and isolated 3.0 fixture integration.

## 2026-11-22 Web identity negative regression
Added cross-user path/query selector tests, duplicate selector test and ambiguous double-encoded slash denial for Web broker. `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s media_stack/sso/experience -p 'test_*.py' -q`: 60 tests OK (3.687s). These are unit tests, not a native proxy integration or browser acceptance. Production Seerr import remains blocked by non-atomic zero-rights grant.

## 2026-11-22 further security hardening
ISSUE-14: nginx `$uri` normalization differs from `$request_uri` sent to the HA SSO broker. Added negative traversal, duplicate-slash, encoded backslash and double-encoding regression tests; verified failed cases before fix, then rejected ambiguous normalized paths without breaking a literal-percent media path. HTTP authorization negative cases return 401 with no backend token. Seerr bridge now reports `preexisting_nonzero_permissions` and `manual_review_required` rather than treating a previously raced/granted account as an unqualified safe link. A simulated bad import still persists granted permissions despite an error: production automated import remains BLOCKED until an atomic fix. Full `bash media_stack/local-ci.sh`: 256 tests OK (133+61+6+35+21) and shell/diff checks. See SECURITY-GATES-3.1.md. Native Jellyfin/Seerr/docker/HAOS/iOS/TV tests unrun. No live changes or unsupervised processes.


## 2026-11-22 20:32 AEDT — independent-review change and containment
Task-linked chat identity was recovered from current registry; 3.0 peer independently requested CHANGES on ISSUE-14 because Seerr browser SSO sent the SAME Seerr admin credentials for every HA user. Reclaimed READY ISSUE-14 after completing the separate assigned independent ISSUE-30 read-only review of 3.0 ISSUE-12 (4/4 tests, source/bundle audit PASS, source-safety only approved through native review; release not approved). Removed shared-admin Seerr browser login and locked down `/seerr/sso` AND `/seerr/` to 503 even with stale cookies; kept supervisor admin 403 and unchanged native integrations. Two-user denial tests added, production browser Seerr intentionally unavailable. `PYTHONDONTWRITEBYTECODE=1 bash media_stack/local-ci.sh`: 259 host-only tests pass (134+63+6+35+21), shell/diff clean. Full Seerr native per-HA session mapping and real integration still outstanding; no live changes, device operations, release, or Docker.

### Additional offline SSO candidate (not activated)
Reviewed upstream Seerr 3.5 Quick Connect endpoints and discovered an existing-user passwordless route. Implemented purely offline `seerr_quickconnect_contract.py` and `seerr_session_binding.py` candidates with 14 tests: 8 principal/permission/challenge/auto-create-denial cases and 6 per-request cookie→HA binding cases. No production path imports these modules; browser ingress remains 503. Recheck exact pinned Seerr 3.5.2 semantics and build native Jellyfin/Seerr/nginx fixture before enabling. See SECURITY-GATES-3.1.md.

### 2026-11-22 original-chat manual resumption: offline Seerr HTTP candidate
Resumed same task-linked original 3.1 chat, re-read Rhizome ISSUE-14 and
clean branch c37d79b, claimed READY work with chat-bound turn and guarded
owned worktree; no pending inbox. Audited publicly indexed Seerr Quick
Connect schema: secret requires 8–128 hex chars, fixed candidate and tested
invalid values. Added entirely offline fixed-path loopback HTTP adapter
and synthetic two-user native-API-shape tests, exercising real isolated
HTTP requests to ephemeral 127.0.0.1 port. Four new transport tests pass.
No real Seerr/Jellyfin/nginx/browser runtime; Docker/Node unavailable.
Browser Seerr remains 503; see SECURITY-GATES-3.1.md.


### 2026-11-22 21:38 AEDT native script fail-closed update
Resumed original 3.1 chat, latest owned Git and Rhizome ISSUE-14 after 3.0
ISSUE-43 message. Changed stale real_seerr.py native test from forbidden
auto-import to strict read-only pre-provisioned two-user zero-rights check:
newPlexLogin=false, default NONE, managed Jellyfin identity/policy and
unprivileged Seerr roster. Removed even empty-body import endpoint POST.
Added adversarial offline negative tests. A fresh disposable Docker Seerr
fixture intentionally fails until users have been independently provisioned.
No native acceptance claimed, no live changes, browser still 503.

### 2026-11-22 — Seerr local-create/link alternative investigated
Reviewed public Seerr API: explicit permissions=0 on POST /user (local
account) and separately owner-authenticated Jellyfin Quick Connect link.
Built UNWIRED offline-only seerr_local_link_candidate.py and nine
adversarial tests for deterministic synthetic identities, strict
zero-rights creation, owner-bound linking, logout, replay/orphan-denial,
settings drift and rejection of privilege elevation. Unlike the
global-default import endpoint, this suggests a potential atomically
specified zero-rights user creation, but pinned native Seerr 3.5.2 must
prove that explicit permissions=0 is enforced on insert and linking
does not alter rights. Test mocks are not such proof. Native runner,
browser 503 and no-auto-import gate remain unchanged.

### 2026-11-22 source verification corrects prior candidate
Downloaded and inspected exact official Seerr tag v3.5.2 archive SHA256
d4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12.
POST /user in server/routes/user/index.ts ignores body.permissions:0 and
sets permissions to global settings.main.defaultPermissions. Prior
local-create-then-link candidate is NOT safe and was removed, with
nine synthetic tests removed. Current-user Jellyfin QC link itself does
not grant rights, so may be used after separately trusted provisioning.
No current production per-user zero-rights atomic create API is established.
The built-in native runner and Seerr browser 503 remain untouched. Source
was read in a temporary owned-worktree directory and discarded afterward.

### 2026-11-22 — Seerr session one-to-one binding fix
Original 3.1 chat/worker resumed clean 9158ddc and Rhizome ISSUE-14; no pending
coordinator messages at start. Hardened unwired SeerrSessionBindings against
the same Seerr cookie, same Jellyfin UID or same Seerr user ID being bound to
two HA identities (including concurrent installs with a lock). HA accounts
changing Jellyfin/Seerr principal now require explicit revoke; existing session
rotation is allowed for the same principal. Cookie headers with NUL/DEL or
control characters fail closed. Negative regression tests cover collision,
concurrency, failed install not corrupting prior sessions and expiry. Browser
Seerr and live HAOS remain unchanged/blocked; this is not native acceptance.

### 2026-11-22 23:04 AEDT manual turn — source-only zero-rights patch
Resumed same identity at clean 8a7a181, acknowledged coordinator: no
approved hosted CI, test-only exclusive default=0 is not production proof.
Claimed/guarded ISSUE-14. Downloaded exact official Seerr v3.5.2
archive SHA256 d4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12.
All six ordinary creation assignments use mutable global defaultPermissions.
Prepared UNDEPLOYED patch assigning zero to all six at insertion while
preserving two owner bootstraps. Added exact source digest attestor,
no-fuzz git apply and byte-for-byte source assertion plus five offline tests.
Manual source attestation PASS. No TS build, native Seerr, runtime or live ops.
See docs/media-stack/ISSUE-14-SEERR-SOURCE-PATCH.md.

### 2026-11-22 user resource directive received during this turn
Shared coordinator/meta inbox (both blocking) confirms the fowl2-bot GitHub
route is prohibited: no GitHub account login, API, origin pushes, Actions,
CI/hosted runner or account-recovery attempts. Work may continue using only
local DawnHA owned worktree Git/Rhizome and safe offline tasks. Heavy local
Docker/Nix and occupied CatPlay WSL are NOT authorised; any distinct non-GitHub
isolated native runner requires separate user approval/resource plan. Source
patch work on this turn is UNDEPLOYED and all tests are local host-only.
No /seerr/* enable, HAOS, service, release or schedule changes.

### 2026-11-22 manual continuation — Quick Connect owner race check
Same original 3.1 worker recovered clean HEAD 238818d; Rhizome ISSUE-14
claimed/guarded, no pending inbox messages. Found stale principal risk in
UNWIRED Quick Connect: HA/Jellyfin ownership was checked before challenge
but not after Seerr authentication. Added postflight HA profile + Jellyfin
name/GUID/nonadmin/enabled policy rechecks after settings, Seerr roster and
whoami; any owner transfer, rename, disable or privilege change fails
before returning a cookie. Added three offline tests. No production Seerr
browser or backend paths changed; source-only patch remains UNDEPLOYED.

### 2026-11-22 — late upstream Seerr Quick Connect cookie cleanup
Original chat resumed ISSUE-14 while peer independent ISSUE-62 review was
in_progress. Did not change pending six-path v3.5.2 source-only patch.
Fixed separate UNWIRED Quick Connect candidate to POST authenticated
Seerr logout using validated, newly minted user cookie if any post-auth
owner/rights/profile/settings check rejects. Added explicit unconfirmed
revocation errors for logout failure or exception. Extended restricted
loopback-only Seerr adapter and synthetic HTTP fixture to exercise logout,
cookie revocation and inability to reuse revoked session. No browser or live
Seerr change; source patch remains unbuilt and peer review pending.

### 2026-11-22 — ISSUE-62 completed, compatibility proposal
3.0 ISSUE-62 source-only review DONE with CONDITIONS at own
f6f625bdac1edb7b096c02f96b856536560ce6b6. Six changes affect global
Plex/Emby/local default-rights semantics and existing accounts retain
privileges. The six-route source patch is unchanged. Proposed only a
dedicated HA-household Seerr instance, new users always NONE, explicitly
approved REQUEST grants. Added UNWIRED read-only seerr_dedicated_policy.py
and eight tests denying foreign/privileged/duplicated/missing accounts,
owner loss, automatic new login, and truncated roster. No native/runtime,
production change, patch deployment, Seerr browser or heavy runner.

### 2026-11-23 — owner-approved household request-role policy supersedes zero-rights plan
User explicitly approved every trusted household Seerr member having REQUEST,
AUTO_APPROVE and MANAGE_REQUESTS, with ADMIN and MANAGE_USERS separate.
Introduced exact role 176, require newPlexLogin=false, defaultPermissions=176,
and exact owner-approved HA/Jellyfin/Seerr IDs. Retired zero-permissions
Seerr 3.5.2 source patch and its verifier/tests; source compatibility review
ISSUE-62 is now historical. Updated unwired Quick Connect/session, dedicated
roster preflight, import read-only guard, native disposable preflight and
host tests. Native fixture temporarily revokes one user to validate denial.
Remaining blockers: controlled household enrolment, native Seerr 3.5.2
permission and SSO acceptance, nginx/CSRF/browser and independent review.
Browser /seerr/* remains 503. No HAOS/production or GitHub changes.

### 2026-11-23 — ISSUE-67 independent read-only native intro evidence review
After the coordinator confirmed Seerr household mask176 and ISSUE-14
continued STOP-SHIP, claimed separate guarded ISSUE-67. Reviewed 3.0
ISSUE-20 original SHA 48d20c7 and current f6f625b in read-only mode,
pinned source/mock proxy hashes, original Git blobs, reviewed DLL/ZIP,
two preserved native Jellyfin12.4 fixtures and their read-only SQLite
MediaSegments rows/logs/observed proxy events. Added read-only replay
attestor review_intro_issue67.py and separate bounded source/evidence
review at ISSUE-67-INTRO-INDEPENDENT-REVIEW.md. BOUNDED PASS on three
malformed-whitelist negatives, synthetic positive 0..2000ms persisted
INTRO, and telemetry-off zero analytics CONNECT attempts; NO public
backend/episode/Nix/HAOS/clients/release approval. Did NOT rerun native,
inspect secrets, edit 3.0 branch or use GitHub/external network.

### 2026-11-23 10:00 AEDT — formal parent ISSUE-20 review and Seerr session race
Coordinator explicitly asked for formal ISSUE-20 REVIEW transition.
Under same established 3.1 chat, acknowledged inbox and used native
Rhizome review-claim ISSUE-20 with zero write resources. Independently
rechecked ISSUE-67 source/fixture hashes and persisted intro/proxy data.
Formal review-outcome APPROVED changed ISSUE-20 REVIEW to DONE, strictly
bounded to synthetic Jellyfin12.4 TheIntroDB scoped scanner/privacy
evidence, NOT full six-service/public provider/HAOS/device/release
acceptance. 3.0, media coordinator and meta coordinator notified.

Then claimed and guarded 3.1 ISSUE-14, staying in own branch.
Found UNWIRED session race: in-flight failed HA/Seerr whoami check could
unconditionally revoke a new valid same-person session after cookie rotation.
Implemented compare-current-before-revoke under RLock and three negative
tests (owner failure, whoami failure, success after rotation). Existing
cross-user/privilege and browser 503 gates unchanged. No actual Seerr,
live HAOS, external GitHub, heavy native runner or other branch edits.

### 2026-11-23 — non-admin browser cookie proof added to native plan
Recovered original role, ACKed separate ISSUE-110 session binder review
assigned to 3.0 and did not modify that candidate. Guarded ISSUE-14.
Found the disposable native Seerr test using global admin X-Api-Key plus
X-Api-User to claim non-admin settings/user management denial, which does
not establish actual browser session rights. Native runner now requires
two distinct operator-approved, private 0600 Seerr cookies and verifies
each /auth/me, Jellyfin UID and role176 before idempotent denied settings/
user writes using only the actual cookie. Missing/duplicated cookie
refuses before any native API. Added synthetic adversarial/AST tests;
no native Seerr or HAOS changes; browser 503.

### 2026-11-23 — ISSUE-110 independent requested changes implemented
Late inbox from 3.0 independent source review ISSUE-110 at fbef597
identified deterministic same-cookie fixed-clock tuple equality ABA
and TTL expiration while backend whoami/HA owner callback runs.
Acknowledged review with own original 3.1 chat turn, reopened guarded
ISSUE-14. Replaced equality by exact tuple object identity in
_revoke_if_current and final locked authorize; added post-backend
time.monotonic expiry recheck with fail-closed removal of the
current expired binding. Added four fixed-clock negative regression
tests. No actual native Seerr/logout, HAOS/nginx, GitHub or devices;
browser remains HTTP 503. Request independent rereview before
considering this source candidate approved.

### 2026-11-23 — unified orch enrollment and request policy offline
The original 3.1 chat migrated successfully to orch control plane:
role media-stack-3.1-identity, unchanged chat ID, reviewed grant, ISSUE-14
ready, own branch c29249f clean, no blocking inbox. Read AGENTS.md
and orch/README.md, and used ONLY orch start/mail/claim/guard for state.
Legacy Rhizome/tools registries remain read-only archives.

ISSUE-110 remains source REVIEW at original cba0ae0; independent
rereview of the corrected c29249f was not yet recorded. Did not
modify seerr_session_binding.py pending that review. Added separate
UNWIRED Seerr per-request HA/Jellyfin account policy helper and eight
host-only negative tests, checking Jellyfin disabled/admin/name/GUID
and HA owner change BEFORE last-session HA/Seerr/TTL check. No native
Seerr runner, HA/nginx/browser, devices, HAOS or GitHub changes.

### 2026-11-23 — orch ISSUE110 approved, per-request postflight race
Recovered same 3.1 chat through orch with reviewed grant and clean own
9e05adc. Coordinator independent orch source review formally approved
ISSUE110 DONE for c29249f same-cookie ABA/TTL; ACKed message. No real
Seerr/HAOS/CSRF or browser approval. Claimed guarded ISSUE14.

Found standalone unwired per-request HA/Jellyfin check only validated
account disabled/admin status before a potentially slow Seerr whoami
callback. Added postflight HA owner/Jellyfin policy recheck after
Seerr reply, inside wrapped whoami, before binder final TTL/generation.
Four deterministic negative tests cover mutation/HA transfer/outage
during Seerr whoami and stale failure after newer cookie rotation.
No edits to source-approved binder. Browser /seerr/* still HTTP503,
native Seerr and full release remain STOP-SHIP.

### 2026-11-23 — ISSUE14 positive household request-role native plan
Resumed same 3.1 chat through orch, no blocking mail, owned branch
ee4d660 clean. Native acceptance previously checked only that two
non-admin Seerr user cookies could not read/write admin settings/user
accounts; it did not establish the explicitly approved AUTO_APPROVE
and MANAGE_REQUESTS positive actions. Official Seerr API confirms
POST /request auto-approval semantics, GET /request cross-user
visibility, and POST /request/{id}/approve conflict on already
approved requests. Added a second disposable-only cookie-authenticated
native positive role test after independently checking Alice and
Bob's exact user cookies and BEFORE revoking Bob; new synthetic
negative host tests. No native Seerr/HAOS, Docker, GH, browser,
actual household credentials or content operation executed.

### 2026-11-23 — devLaptop WSL Podman preparation and ISSUE150 correction
User approved installing rootless Podman directly into existing devLaptop
Ubuntu WSL. Read-only preflight: Ubuntu26.04, ~3.9 GiB WSL available,
Podman 5.7 apt candidate, unshare -Ur works, subordinate uid/gid ranges
already configured, WSL normal root administrative entry available,
no Podman yet. No network/package/Windows changes made. ISSUE14 currently
only has own worktree resource, not devLaptop WSL package-host lease:
requested one canonical host-level package lease from meta via orch
before host-wide apt changes. Separate CarPlay Wi-Fi/USB locks untouched.
Independent ISSUE150 confirmed role176 409 conflict alone insufficient.
Updated UNRUN native test to use same pending request role32 403 versus
role176 200 approval and state readback, with Alice's role restored in
finally; new offline adversarial regression coverage.

### 2026-11-23 — devLaptop Podman and genuine native HTTP smoke
With direct user authorisation, installed Ubuntu rootless Podman5.7
on existing devLaptop WSL2; no extra distro or QEMU. Network-none
pod with no routes/egress/host ports passed BusyBox cross-container
localhost test. Real pinned Jellyfin12.4 and Seerr3.5.2 both returned
HTTP200 inside pod; ~163/204MB memory observed. Disposable
Jellyfin first user startup: configuration HTTP204, attempted admin
user POST HTTP404; local OpenAPI showed actual initial name root.
Next account-bootstrap attempt blocked by safety filter BEFORE run.
No real two-user Seerr permissions acceptance. Stopped pod, removed
disposable app containers and retained images/pod definition.
See WSL-PODMAN-NATIVE-SMOKE-2026-11-23.md. Existing HAOS
/seerr/* HTTP503; no live HAOS/Windows network/CarPlay USB change.

### 2026-11-23 — actual pinned Seerr compiled authorization audit
Under same ISSUE14 orch turn, inspected exact Seerr3.5.2 OCI JS source
in rootless network-none Podman. Approval route attaches
MANAGE_REQUESTS authorization BEFORE state 409. Executed shipped
isAuthenticated/hasPermission directly: six role variants all PASS.
Not genuine browser-session HTTP approval. Actual native default
network.csrfProtection is FALSE, so native/HA nginx security plan
MUST enable/test CSRF per-user tokens. No live, network or credential
changes. Full evidence in SEERR-352-PINNED-NATIVE-AUDIT-2026-11-23.md.

### 2026-11-24 — ISSUE169 CSRF-native source remediation
ISSUE164 source-only formally approved. ISSUE169 reviewer found
real_seerr.py did not enable/read back CSRF or send XSRF credentials.
Executed actual shipped Seerr csurf1.16.9 inside network-none
Podman: valid pair 204; absent/mismatched token403; complete
pair replay204. Confirms cookie-double-submit is not identity-
or TTL-bound. Added native fail-closed network.csrfProtection
GET requirement, CSRF pair extraction from real Seerr Set-Cookie,
X-XSRF-TOKEN and _csrf header transport, bounded real route
probe, browser/admin protected mutations and preinitialized
Seerr continuation. Offline transport tests; genuine account
bootstrap still blocked (no bypass); no live HAOS or WSL networking
change. See SEERR-352-REAL-CSRF-FIXTURE-2026-11-24.md.

### 2026-11-25 — ISSUE14 final privileged PUT CSRF and AST coverage

Fixed independent 3.0 reviewer finding: final role revoke in
real_seerr.main() now carries sealed fixture operator cookie and
admin_csrf, same as every other native admin mutation. New AST
regression enumerates all main() POST/PUT/PATCH/DELETE calls
and enforces CSRF credentials, and for admin-key operations requires
the real operator cookie and correct admin_csrf identifier. Regression
failed before fix, 45 focused tests PASS after. Real two-user
native auth, logout/revoke, HA/nginx and iOS/TV remain UNRUN.

### 2026-11-25 — Bonfire2.1.1 released source/package account ownership

ISSUE171 source and release audit (no server plugin install).
Pinned tag ad536d51295c5f5c970dbfd0c24ee82fb87572c0;
official release ZIP SHA256 77c72c047048a404f978127d55f51f69db8aeaa6ec2099ddd8a569f464ead6be
matches GitHub API and MD5 manifest 90c49d622a79a25539db6c8a24ed7991;
ZIP contains single verified DLL. Found non-disruptive Linked Accounts
for existing Jellyfin UserId and Web switcher, distinct from admin
Make Profile which rotates credentials and revokes all sessions.
Moonfin beta picker excludes linked accounts. Bonfire switch returns
real native bearer, incompatible with current HA server-only bearer
boundary. Source-and-archive SHA-pinned independent audit script
included. No live/native plugin/runtime user changes. Full acceptance
still STOP-SHIP pending actual Jellyfin12.4 plugin behavior, user
sessions, HLS/WebSocket/in-flight and Seerr HA nginx.

### 2026-11-25 — ISSUE171 observing-backend HTTP credential containment

3.0 reviewer correctly noted test-only nginx fixture forwarded raw
args and unspecified alternate native authentication headers.
Reproduced synthetically with official nginx against isolated
observing Node: ApiKey query + X-Emby-Token reached backend.
Hardened TEST-ONLY config by allowlisting request headers, rejecting
credential-shaped query keys/encoded parameter names and any raw
encoded PATH, including decoding that escaped initial scoped
location. Optional native-scoped-proxy-observer.sh/.js runs actual
nginx+Node observer 25/25 PASS (no forwarded synthetic credentials,
status/302/HLS-range206/WebSocket101/stale403); original
native-scoped-proxy-smoke.sh real Jellyfin12.4 HTTP15/15 PASS.
No live accounts, no HAOS ingress modification or public ports.
Note live Jellyfin Web ApiKey placeholder currently intentionally
HTTP400 until proper backend sanitization/replacement; real
two-user streaming/WebSocket/Bonfire and ISSUE14 Seerr acceptance
remain STOP-SHIP.

### 2026-11-25 — ISSUE171 canonical broker Add Profile idempotency

Created owner-bound durable operation journal BEFORE native POST and
recorded exact native UID before canonical registry commit. Replays
validate native exact ID/name/nonadmin/active policy and can resume
known-UID creation after ambiguous local persistence without a
second native POST. Unknown native response remains fail-closed
for trusted operator reconciliation; never auto-adopt by name.
HA form carries distinct operation ID and one-time CSRF, retains
operation with refreshed CSRF after HTTP error. Fifteen new
offline fault-injection tests and real localhost HTTP broker retry
case PASS; full host CI PASS. No actual accounts or HAOS changed.
STOP-SHIP for linked Bonfire cross-device creation, operator
recovery UI and real Web/Seerr acceptance. Detailed in
ISSUE-171-IDEMPOTENT-ADD-PROFILE-2026-11-25.md.

### 2026-11-25 — ISSUE171 creator-only Add Profile reload recovery

Added owner-filtered pending create status to GET /pair. A stored
known native UID can be resumed via a new purpose-scoped one-use
CSRF without reissuing native user POST; an unknown UID displays
admin-reconciliation-required information without an unsafe retry
button. Local HTTP broker test simulates losing original create
response, GET reload under original and foreign HA users, and same
operation resume; cross-creator disclosure denied. Focused fault
injection now 17 PASS, full host suite PASS. No HAOS deployment;
unknown native response operator path and Bonfire cross-client
link remain STOP-SHIP.

### 2026-11-25 — ISSUE171 capacity reservation and root-only reconciliation

Fixed peer-reproduced race: 15 committed + one pending native create
now reserve all 16 slots, even when pending UID is unknown; old
completed intents count once by immutable profile key. Added
root-only dry-run-by-default operator recovery CLI for unknown native
UID: exact operation+creator+UID (repeated) and evidence required;
native inventory unique full name, exact UID, active/nonadmin policy,
journal/registry conflict guards, root-only fsynced audit event
before --apply UID binding. No name-only auto-adoption, no native
create or external accounts touched. Pending owner then resumes
through existing HA UI with fresh CSRF. Real operator provenance
verification is still an explicit human responsibility and
production rollout remains STOP-SHIP pending independent review.

Operator recovery and pending-capacity regression currently have
24 focused offline tests passing, including dry-run-by-default CLI
and audit-fsync fail-closed behavior. Neither the operator recovery
command nor any real account creation has been executed against
live Jellyfin.

### 2026-11-25 — Bonfire 2.1.1 actual plugin startup on Jellyfin12.4

Official SHA256-verified Bonfire2.1.1 DLL loaded and bootstrapped
under rootless isolated Jellyfin12.4.0/.NET10.0.14. Plugin metadata
Active/targetAbi12.4; public JS/info HTTP200, protected
startup/list/links/status HTTP401 without login. New install
defaults Bonfire off (intentional, tagged-source BonfireOn=false).
Added optional test-only Bonfire load smoke runner (syntax verified);
full wrapper attempts lost their remote shell job, so only the
individually executed native runtime checks are recorded PASS.
No real users, HAOS or production ingress modified.
More: BONFIRE-211-JELLYFIN-124-NATIVE-LOAD-2026-11-25.md.

### 2026-11-25 — ISSUE171 no-effect cancellation with permanent stale replay fence

Added root-only dry-run-by-default retire-no-effect CLI requiring
original operation repeated, exact HA creator and independent
non-secret evidence confirming native POST had no effect and cannot
finish late. Pending id:null only. Explicit --apply fsyncs audit
attempt and writes state=retired atomically into the protected v2
create journal; v1 journals migrate safely. Tombstones permanently
deny the old operation but free 16-profile capacity and display
name; no name-based automatic cancel/adopt. Unknown native outcome
still requires manual proof; name absence alone is insufficient.
Journal 64-record lifetime cap remains fail-closed with no unsafe
tombstone deletion. New focused unit and real localhost HTTP broker
tests cover stale browser form rejection, creator isolation and
safe same-name reuse. No HAOS or native user changes.
Details: ISSUE-171-IDEMPOTENT-ADD-PROFILE-2026-11-25.md.

### 2026-11-25 — stock Jellyfin Web menu entry for Add Profile

Added source-only ingress-scoped Jellyfin Web config.json override:
nginx exact /jellyfin/web/config.json checks HA admin/subject,
permits GET only and strips untrusted browser headers before
private UNIX broker /web-config. Broker preserves native stock
config and appends one ingress-qualified "Profiles & devices"
menuLinks entry to existing HA owner/CSRF-protected /jellyfin/pair.
Direct/native Jellyfin config and all other proxy routes untouched.
Six focused unit/real localhost broker HTTP tests PASS; full host
CI also checks the source. This is stock desktop/mobile navigation
once deployed, not an automatic profile overlay, native linked
client, or authenticated HLS/WS acceptance.
See ISSUE-171-STOCK-WEB-PROFILE-MENU-2026-11-25.md.

### 2026-11-25 — ISSUE171 actual nginx profile-menu route

The exact ingress source location ran under rootless zero-network
nginx with private Unix observing broker: 14/14 real HTTP checks
PASS for HA role/identity/ingress gating, rejection of unwanted
method/query/paths, and no synthetic browser bearer/cookie
forwarding. Fresh pinned Jellyfin12.4 served its anonymous stock
/web/config.json HTTP200 JSON with menuLinks:[] after first-run
startup (temporary HTTP503 during migrations). Reusable optional
source-extracted nginx+Node fixture added, shell syntax tested.
Whole-script remote job returned lost; manual individual steps PASS.
No production/HAOS or real account actions. New-tab UX, HLS/WS,
Bonfire enabled-mode, Seerr two-user still STOP-SHIP.
Details: ISSUE-171-WEB-MENU-NGINX-NATIVE-HTTP-2026-11-25.md.

### 2026-11-26 — ISSUE171 Who's watching? offline candidate

Added server-rendered profile cards/controller linked to the unwired
BrowserProfileSessions store, creator-owned registry visibility,
one-use initial CSRF callback, per-session switch CSRF/generation
and canonical scoped redirects. Eight focused tests PASS. No native
bearer/UID in HTML or redirect. HTTP cookie/origin/CSRF adapter,
actual browser rendering and generation/media transport remain
unimplemented/unaccepted. Current HA admin gate unchanged; do not
install outdated store versions or deploy live. /seerr/* HTTP503.

### 2026-11-26 — StreamFlix prior-art architecture gate

Pause bespoke picker UI expansion pending StreamFlix review. Public
README/manifest confirm broad UI overlap, current 0.9.3.3 published
Nov25. Historical release notes describe native admin token elevation,
browser token sync and Seerr admin fallback: concrete incompatibility
questions for our broker-held bearer and per-user fail-closed policy.
No exact source/binary obtained (public source-tree fetch restricted);
not a security audit or verified runtime. Prefer separate direct-native
evaluation or broker-owned reusable UI only after immutable source
review. Keep existing candidate, Bonfire evidence, HA admin gate and
/seerr/*503; no live deployment.
See ISSUE-171-STREAMFLIX-EVALUATION-2026-11-26.md.

### 2026-11-26 — provisional profile direction and shared runner gate

Recommend reversible Bonfire Linked Accounts for direct clients plus
existing minimal broker-owned HA picker, pending review and native
acceptance. StreamFlix remains deferred pending authorized exact
source/artifact; no additional bespoke UI or live enablement.
ISSUE13 release owner must resolve approved operator-only disposable
runner access, and ISSUE14 remains blocked on genuine native sessions.
See the StreamFlix evaluation decision addendum for constraints.
