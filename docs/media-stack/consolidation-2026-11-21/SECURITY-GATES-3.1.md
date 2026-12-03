# Media Stack 3.1 — current security gates (2026-11-23)

## Approved household rights policy

Seerr is a dedicated trusted-household request service, **not** a
general-purpose user/guest Seerr instance. All enrolled nonowner members
receive REQUEST (32), AUTO_APPROVE (128), and MANAGE_REQUESTS (16):
**exact permission mask 176**. ADMIN (2) and MANAGE_USERS (8) are reserved
for the owner/admin role, not household members. Default permissions are
176; newPlexLogin is false to block unknown Jellyfin users from inheriting
household-wide request management.

The zero-rights source patch, defaultPermissions=0 requirement, and
related custom-build requirement are RETIRED. Source review ISSUE-62 is
historical, not a new blocker. Full decision:
docs/media-stack/SEERR-HOUSEHOLD-PERMISSIONS.md.

## Still unresolved — STOP-SHIP

1. **Controlled household enrolment:** Establish exactly one existing Seerr
   account per owner-approved nonadmin Jellyfin identity; reject unrelated,
   duplicated, mislinked and previously privileged accounts. Never silently
   auto-create/import arbitrary Jellyfin accounts with broad request rights.
   The read-only roster/Quick Connect checks are still UNWIRED.
2. **Admin/user-management separation:** Native Seerr 3.5.2 acceptance must
   confirm mask 176 autoapproves ordinary requests and permits management
   of all household requests while refusing settings, user management and
   admin privileges. Exact source flag values and runtime API behavior need
   pinned-version proof.
3. **Per-user SSO:** Independent distinct HA owner → Jellyfin GUID → Seerr
   user ID → native Seerr cookie, no shared admin credential, no browser
   client-selected principal or global API key. Every browser request needs
   HA/nginx-side authentication and Seerr session binding.
4. **Session failure/CSRF:** Verify real Quick Connect, browser reload/logout,
   cookie rotation, late-failure upstream session invalidation, revocation,
   CSRF, forged/cross-user/replayed cookies, path normalization and restart.
5. **Feature and device acceptance:** Actual two-user native Jellyfin/Seerr/
   nginx and WebKit/iOS/TV acceptance remains incomplete. No live HAOS,
   native builds, GitHub/Actions or unapproved Docker/WSL testing.

Existing HA ingress currently **returns HTTP 503 for /seerr/**, including
stale cookies. This must not be changed before independent security
review and actual native test evidence. The previous ISSUE-36 cross-user
admin-session leak remains the primary production security blocker.

## ISSUE-14 native browser-role acceptance correction (2026-11-23)

Earlier real_seerr.py tests used an administrator X-Api-Key combined with
X-Api-User to claim household member settings/user-management denial.
That tests only a server-delegated API-key behavior, NOT real user browser
cookie privileges. The runner now refuses until two distinct, private
operator-provisioned Seerr connect.sid files are present, verifies each
cookie via independent /auth/me, requires an admin settings GET denial
(independent of CSRF), and denied settings/user writes using cookie ONLY,
no admin API key or X-Api-User. POST/PUT 403 alone could be CSRF rather
than a permissions decision; native proof still needs that distinction. Synthetic hostile
responses and static no-delegation tests added, but no actual Seerr native
cookie test or permission outcome has been run. Positive auto-approval,
cross-member requests, CSRF and nginx/HA binding remain separate gates.
ISSUE-110 independent review of session binder is assigned to 3.0.

## Offline evidence

The 3.1 branch includes host-only identity, roster, Quick Connect,
session/revocation and nginx fail-closed tests. Passing synthetic tests
is not a Seerr 3.5.2 native or release acceptance.

## Offline Seerr cookie rotation race fix (2026-11-23)

The still-UNWIRED SeerrSessionBindings used to unconditionally revoke the
HA user's binding after an in-flight HA owner or Seerr whoami failure. A
newly installed, correctly verified session could be deleted by the stale
request's failure, even though the new cookie was never itself rejected.
The candidate now revokes **only if the exact old session tuple remains
current** under the existing lock. Stale successful whoami responses
continue to fail the second locked session comparison and cannot authorize
a superseded cookie. Three negative host tests cover owner change,
rights/whoami failure, and stale success during cookie rotation.

This prevents accidental session destruction and stale-cookie return only
in the pure offline candidate. It does **not** establish a production
HA/nginx auth_request, native Seerr cookie rotation, CSRF, or the timing
semantics of actual HA account revocation. Browser /seerr/* remains 503.

## ISSUE-110 independent review corrections (2026-11-23)

Independent 3.0 read-only source review at fbef597 requested two changes
in the UNWIRED SeerrSessionBindings: (1) a same-cookie reinstall within
one monotonic tick yields a fresh tuple object with identical values;
tuple equality could cause stale failed authorization to revoke the new
binding, or stale successful authorization to accept an old installation
(ABA). Both post-whoami checks now compare the exact in-memory tuple
OBJECT identity under the lock. (2) expiration used to be checked only
before potentially slow HA owner/whoami callbacks; a session may expire
while they run. The final locked authorization now rechecks monotonic
expiry and revokes an expired *still-current* binding before refusal.

Four deterministic tests freeze/advance monotonic time for same-cookie
same-tick stale failure and stale success, expiry inside HA owner lookup
and expiry inside Seerr whoami. They pass offline; this is not native
Seerr cookie expiration or production HA/nginx/CSRF acceptance.
An independent rereview is required; browser HTTP 503 remains unchanged.

## UNWIRED per-request HA/Jellyfin status gate (orch continuation, 2026-11-23)

A previously installed HA-to-Seerr session could remain usable even
if the linked Jellyfin account was disabled or promoted to administrator
between logins. Without an actual HA/nginx auth_request implementation,
the current SeerrSessionBindings candidate only verifies current HA
uid and upstream Seerr mask 176; it does not independently read the
Jellyfin admin/disabled flags on each request.

An independent, UNWIRED per-request contract was added at
media_stack/sso/experience/seerr_per_request_contract.py. It takes ONLY
a server-authenticated HA actor, rechecks the managed HA profile and
Jellyfin ID/name/policy (IsDisabled=false, IsAdministrator=false),
then checks the same HA owner again, then calls the existing protected
SeerrSessionBindings.authorize last. That last call independently checks
the latest HA mapping, native Seerr whoami, session install generation,
and final TTL. It returns only the validated connect.sid string. Denial
does not unconditionally revoke a potentially newer session.

Eight host-only adversarial tests verify distinct users, cross-cookie
failure, disabled/admin Jellyfin, bad GUID/name/policy, HA reassignment
during lookup, revoked session, Seerr rights/owner drift, and that the
Seerr session check occurs AFTER the Jellyfin checks. It does not use
a browser/client-supplied principal or admin Seerr API key.

**This is not production ingress security.** The HA uid must be supplied
by trusted server-side authentication; disabled/promotion state can
change again after the policy read. Native session invalidation/change
notifications, nginx auth_request semantics, CSRF, real Seerr v3.5.2,
response/cookie/header sanitization and end-to-end iOS/TV remain
independent STOP-SHIP gates. Existing /seerr/* remains HTTP 503.
No changes to the independently reviewed session binder were made.

## Per-request delayed-whoami postflight check (orch continuation, 2026-11-23)

The standalone UNWIRED seerr_per_request_contract.py previously checked
the HA/Jellyfin profile and disabled/admin policy only *before* calling
SeerrSessionBindings.authorize. A slow native Seerr whoami callback could
allow the Jellyfin household account to become disabled/admin or HA
ownership to transfer before the cookie was returned. That is a separate
time-of-check/time-of-use gap from the binder's already reviewed expiry
and same-cookie reinstall checks (ISSUE-110, now DONE source-only).

The wrapper now places a second HA owner and Jellyfin disabled/admin
validation *inside* a wrapped whoami callback, **after** the Seerr
response and **before** the binder's final under-lock tuple-generation
and monotonic expiry check. Failure goes through the binder's existing
compare-current conditional revocation: an older failed request does
not delete a freshly installed valid session.

Four additional deterministic host tests cover disable/promotion during
Seerr whoami, HA reassignment, failure during the second Jellyfin lookup,
and stale failing request after a concurrent cookie rotation. No change
was made to the ISSUE-110 approved binder. Backend state can still
change after the last read: production requires server-side account
revocation/event delivery and real HA nginx ingress/cookie/CSRF tests.
The Seerr browser remains HTTP 503; this wrapper remains UNWIRED.

## Disposable native positive request-role acceptance (2026-11-23)

A trusted household mask176 must be tested for *positive* AUTO_APPROVE
and MANAGE_REQUESTS, not just negative Admin/Manage Users denial. The
unrun real_seerr.py disposable native fixture now requires genuine
operator-provisioned Alice/Bob connect.sid cookies (as before), then
Alice requests a separate fixture movie (TMDB 680), checks native
201 / approved status=2 and request ownership, Bob lists Alice's
request using his own cookie, and Bob reaches the approve route on
that already-approved request, expected 409. Both cookies are sent
directly, without X-Api-Key/X-Api-User. No Sonarr/Radarr endpoint is
configured, and no HAOS or household credentials are used.
The check runs before temporary revocation of the second fixture user.
The official Seerr REST API documents the endpoints but actual pinned
Seerr 3.5.2 native results remain NOT RUN. Pending-state cross-user
mutations and CSRF are still separate release acceptance gates.

## ISSUE150 native manager authorization false-positive correction (2026-11-23)

Independent 3.0 review ISSUE150 CHANGES_REQUESTED: a request list 200
and reapproving an already-approved request 409 can both happen before
the backend evaluates role MANAGE_REQUESTS. The original native
fixture incorrectly claimed other_member_management_checked=True
from those outcomes. This is now explicit visibility/STATE-CONFLICT
evidence ONLY, never management proof.

The UNRUN native disposable fixture now separately demonstrates a
true pending-state differential: temporarily downgrade Alice's
preapproved test identity to REQUEST-only mask32 via sealed admin
fixture mutation, verify Alice's *own cookie* sees mask32, create one
pending movie request, require Alice's browser cookie POST approve to
return 403, and require Bob's separate role176 cookie to approve
the SAME pending request (HTTP200/status2) and read back approved
state and original requester. Always restore Alice mask176 in a
finally path and verify with her own cookie. Admin key is NEVER sent
by either browser assertion. No Sonarr/Radarr/download integration,
and the full native 3.5.2 runner remains unexecuted/STOP-SHIP.

## Native Seerr3.5.2 permission ordering and CSRF default (2026-11-23)

Exact pinned OCI commit 18a90b4ed962cc56abc9087e305da5c18a3c7275
shows /request/{id}/approve checks MANAGE_REQUESTS BEFORE status 409.
Compiled actual native middleware run without sessions/network:
roles 16/176 accepted and 0/8/32/128 denied 403 (six PASS).
This resolves ISSUE150's generic ordering uncertainty for the exact
image but does NOT prove distinct real user-browser cookies, and the
stronger pending-state native role32/176 differential remains required.

New STOP-SHIP: fresh Seerr network.csrfProtection is FALSE by default.
Production/native integration must explicitly enable it and assert
real per-user XSRF token protection, not count cookie-only POST success
as proof. See SEERR-352-PINNED-NATIVE-AUDIT-2026-11-23.md.

## CSRF review ISSUE169 native contract (2026-11-24)

ACTUAL packaged Seerr3.5.2 @dr.pogodin/csurf1.16.9 executed in
isolated network-none Express: correct token+_csrf secret HTTP204,
missing and mismatched token HTTP403; complete matching pair replay
HTTP204. Tokens are **cookie-secret bound**, not Seerr user-bound and
not independently time-limited. Do not insist on impossible
"other user full-pair token forbidden" or "expired token" semantics;
test actual login-session revocation and user binding separately.

Native fixture source now fail-closes on real GET /settings/network
csrfProtection=true, obtains actual pairs from native Set-Cookie,
sends X-XSRF-TOKEN and _csrf on mutating user-cookie operations, and
probes privileged manager 404 with valid CSRF versus 403 with
missing/mismatched CSRF on a nonexistent test request. Host-only source
tests PASS; real authenticated two-user Seerr tests remain UNRUN
pending operator-controlled first-run credential/bootstrap flow.
See SEERR-352-REAL-CSRF-FIXTURE-2026-11-24.md.

## 2026-11-25 — ISSUE14 terminal native Seerr admin revoke CSRF fix

Independent 3.0 source-only review found a final real_seerr.main()
privileged user-role revoke PUT that still passed key=key with no
admin cookie/XSRF credentials. This would risk HTTP403 once Seerr's
csrfProtection=true is enabled. Applied the *existing* validated
operator cookie plus admin_csrf pair on that terminal PUT. New
AST-based host regression scans ALL state-changing request() calls
in main(), requires a CSRF argument on each, and requires the
genuine operator cookie plus admin_csrf on every API-key-privileged
mutation. The new test failed on the original omission and passed
after fixing it. Focused native-fixture host suite 45/45 PASS.
No actual account setup, real Seerr user-cookie role acceptance,
CSRF HTTP or production ingress testing was run. Full ISSUE14
release remains STOP-SHIP; /seerr/* remains HTTP503.

## 2026-11-26 — ISSUE14 unwired browser CSRF transport contract

The previous per-request session guard returns ONLY the verified native
connect.sid. That is correct for whoami but insufficient for actual
native CSRF-protected mutations. Added a separate, unwired
seerr_browser_headers.py adapter contract; existing principal binder
and postflight checks unchanged.

The caller must supply trusted HA subject, configured external origin,
confirmed native csrfProtection=true, and raw duplicate-preserving
HTTP header pairs. No browser Host/forwarded-origin authority.
Reject ambiguous Cookie/Origin/X-XSRF-TOKEN headers, protected-cookie
aliases and duplicates, invalid shape/control characters and missing
same-origin mutation proof. GET/HEAD preserve the native _csrf secret
when present, but not the XSRF header; POST/PUT/PATCH/DELETE require
both native _csrf secret and X-XSRF-TOKEN header. No browser-provided
admin key, alternate identity header, unrelated HA cookie, or
broker-created admin CSRF pair is forwarded. Only after the existing
HA/Jellyfin/Seerr per-request principal and role guard succeeds can
the server-only auth header mapping be returned.

This checks transport shape, not CSRF cryptography: actual Seerr
middleware must validate the native pair. A full pair is not inherently
user-bound; the separate session guard is essential. No claim of
native HTTP acceptance, automatic account provisioning, ingress
integration or release. Adapter must separately implement safe
Set-Cookie rewriting, trusted raw-header transport, forwarding
allowlists, endpoint restrictions, cookie paths and logout/revocation
and native two-user CSRF tests. /seerr/* stays 503.

Host tests cover independent users, wrong HA and cookie, malformed
and duplicate headers/cookies, cross-origin/forwarded-header spoof,
native CSRF configuration and role loss. No live changes.

## 2026-11-26 — ISSUE14 loopback Quick Connect CSRF compatibility

The existing unwired loopback Quick Connect HTTP adapter had no native
CSRF pair on initiate/authenticate/logout POSTs. Updated its synthetic
HTTP fixture to require the matching secret and header; the old adapter
failed. Each POST now checks the native admin read-only network setting
for literal csrfProtection=true, then fetches a native pair via the
anonymous public settings GET or that specific user's /auth/me GET.
Only the native _csrf cookie and X-XSRF-TOKEN header are added to the
original request. No admin key is sent on any mutation; no admin CSRF
pair or browser input substitutes for the native pair. Missing, malformed,
duplicate or aliased pair fields deny before the mutation. No secret
is persisted or printed. The existing post-auth principal check and
logout attempt remain in place.

Synthetic loopback HTTP tests cover two distinct users, post-auth
rights change revocation, normal logout, disabled/missing/duplicate
CSRF, and policy becoming disabled before logout. If the latter occurs,
native logout is unconfirmed, not successful; the integration must
withhold browser access and report revocation failure. The synthetic
fixture does not prove that actual native endpoints return the expected
status, issue the expected cookies, or accept the exact pair, and a
configured setting is not proof of active native middleware after
restart. Actual pinned two-user Quick Connect/CSRF/logout and ingress
acceptance remain STOP-SHIP, pending operator bootstrap. /seerr/*
remains 503. No native accounts or production service changed.

## 2026-11-26 — pinned Seerr Quick Connect and logout source audit

Read compiled files in exact cached Seerr 3.5.2 OCI
aadee014b40e28cf9aa4928bc9d1183a6eb08f8c44d543cddc9efdcb16549be2,
using read-only rootless network-none ephemeral containers on devLaptop.
No server or accounts started. Native evidence:

- dist/index.js:192–219 enables global csurf and _csrf HttpOnly,
  XSRF-TOKEN cookies when configured, before API session middleware.
  dist/routes/index.js:115 exposes public settings and :151 guards
  settings as ADMIN. dist/routes/auth.js:36 guards /me.
  This confirms the selected GET endpoints and CSRF pair source,
  not actual login acceptance. Production-mode CSRF cookies are
  Secure; actual HA HTTPS response scoping remains unverified.
- dist/routes/auth.js:528/585 accepts initiate/authenticate POSTs,
  returns code/secret or filtered user JSON with HTTP200; rejects
  unknown users if newPlexLogin=false; sets req.session.userId.
  Existing user's Jellyfin token is stored on the user record.
  dist/entity/User.js:290–303 makes native device/token columns
  select:false; filtered login JSON excludes both. No actual token
  leakage test has been performed.
- dist/middleware/auth.js:35–41 returns HTTP403 for absent user.
  dist/routes/auth.js:744–813 can return logout status ok without
  a user session; otherwise destroys the session, while native
  Jellyfin device deletion errors are logged without preventing
  the logout acknowledgement. Therefore a 200/ok alone is not
  proof of actual session invalidation.
- Native Quick Connect instantiates a Jellyfin API client without
  a distinct device ID. dist/api/jellyfin.js:16–30 defaults to
  base64(BOT_seerr). auth.js:618–626 records instead a username-
  derived base64(BOT_seerr_<name>) device on the user record and
  overwrites that user's stored Jellyfin token at each login.
  Logout :756–787 attempts DELETE /Devices for the stored device
  using Seerr's private service credential. Actual Jellyfin device
  mapping, whether this revokes the correct underlying token, and
  cross-browser/cross-user effects are NOT established. Do not
  infer per-browser independence from separate Seerr cookies.
  Require native two-user PLUS two same-user-browser tests, before
  and after login/logout and Jellyfin playback token checks.

Corrected the unwired loopback adapter: logout now requires native
200/status ok followed by exact 403 on GET /auth/me using the same
cookie. A still-authenticated 200, server error or transport failure
does not prove revocation. Two failing-first synthetic HTTP tests
cover false successful logout and backend error; 12 loopback tests
now pass. The 403 is evidence of denial at that moment, NOT proof of
Jellyfin token revocation or permanent session destruction.

Pinned file SHA256:
- routes/auth.js cc7d7d05df699b717ff9b96c43b7bf557d15efb193dbb656d1f5a15185d26e51
- index.js cbc9f08e17407d6d1ab56e60a62636a0d08b3a8e07a6ad5a1c69add15ae3d54d
- routes/index.js 5f284f08ca51b369a6fda5b3dc355f05d7af7f1635c49b4515005c808d063305
- api/jellyfin.js 62d90fb89b697043ee371ffa76415aa5d07eaaf865d7cd3b4c3a65bc0a18eb11
- middleware/auth.js 5918f077ac134947bd3f5ebdba984bcfb9fb8042ea488a0d6fac747a7888bd02
- entity/User.js 9cbb4fcd42f404f152b27d970c5ae3d5c67b52fc31ba994165e8d7fa644239b0

WSL logical session s_8d52bf22b84c157b1f085d71. No running test
containers remained. Existing native operator setup gate and /seerr/*
503 remain; no production change.

## 2026-11-26 — native logout isolation acceptance harness

The disposable real_seerr.py runner now requires a third independently
authenticated, operator-provisioned browser session, for the same
nonadministrator household member as the first. Private file
ci-allowed-second-seerr-cookie is required alongside the existing
two private cookie files. All three must be distinct and validated
before any network request. Never provide real household credentials
or cookie values through chat or coordination mail.

After native CSRF enablement and the existing two-user cookie boundary
checks, the runner verifies the exact three native principals and
role176, logs out only the second session using its own native CSRF
pair (no API key or delegated user header), requires acknowledgement
and subsequent exact HTTP403 on /auth/me, then verifies the other two
sessions retain their original identities and rights. This intentionally
consumes the disposable second session; renew it before a rerun.

Eight new synthetic tests distinguish genuine denial from backend
failure, false logout acknowledgement, same-user or cross-user
collateral revocation, changed roles, and malformed or aliased
sessions. This is source-level acceptance scaffolding only.
Actual native three-browser tests remain UNRUN. Even successful
Seerr /auth/me checks cannot prove independent Jellyfin device/token
revocation or continued native playback. Those checks, Quick Connect
and actual HA ingress remain separate STOP-SHIP gates.
