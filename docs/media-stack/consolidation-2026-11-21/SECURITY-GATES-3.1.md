# Media Stack 3.1 — Identity/rights security gates

## Offline evidence (2026-11-22)

- `bash media_stack/local-ci.sh` — 133 core + 61 experience + 6 books + 35 subtitles + 21 Tizen = **256** tests pass, and shell syntax/`git diff --check` pass. Host-only, **not** Jellyfin/Seerr runtime, HAOS, browser, iOS or TV acceptance.
- Web SSO is bound to trusted HA identity, not a browser-selected Jellyfin user. The broker rejects foreign UUID selectors, query aliases, dot-segment traversal, repeated separators, backslashes and second-stage percent-encoding. This matters because nginx authorizes `$request_uri` while forwarding a canonical `$uri`. Both direct parser tests and an actual loopback HTTP broker test cover negative cases; no native bearer is returned for rejection.
- Seerr bridge is read-only unless **both** `--apply-disposable` and `MEDIA_EXPERIENCE_DISPOSABLE=1` explicitly opt into synthetic mutation. A default REQUEST permission (32) blocks initial import. A changed default and duplicate imported identity are detected; existing nonzero rights are counted and flagged for manual review, never silently revoked.

## Explicit outstanding production gates

1. **Seerr atomicity:** API calls for checking `defaultPermissions`, importing Jellyfin accounts and verifying permissions are separate transactions. An administrator can change the default between calls; an imported account may temporarily or persistently receive unintended permissions. A subsequent run cannot infer that pre-existing grants were intentional. Post-checks/manual-review flags do **not** roll back the import. **Do not enable production automated imports** until a proven atomic zero-rights creation mechanism (or an equivalent externally enforced, exclusively held maintenance boundary) is tested against the pinned server.
2. **Runtime integration:** Request 3.0 to run the owned, disposable Jellyfin/Seerr fixture, including `media_stack/sso/experience/ci_real_api.py` and `real_seerr.py`, with two independently authenticated users, private key exposure checks, deny/request/revoke paths, and Web proxy with nginx URI normalization. The current DawnHA worker shell has no `docker` executable; no container or native Jellyfin tests were started here.
3. **Device acceptance:** Real Safari/WebKit refresh/logout/login, iOS and TV Quick Connect/revocation, resumed history and watch isolation remain unverified. Testing native playback and protected intro metadata must happen before a release gate can be passed.

No changes to live HAOS services, Seerr users, native Jellyfin accounts, public access or production secrets in this worker.

## ISSUE-36 independent review / ISSUE-14 reopened — 2026-11-22

The 3.0 independent reviewer proved that two distinct HA administrators both
received the same Seerr *administrator* credentials from `seerr-login.py`.
The previous 256-test baseline did not catch that cross-user privilege leak.

**Immediate containment** on `work/media-3.1-identity`: disable both
`/seerr/sso` and all `/seerr/` browser routes with 503 after HA gate checks,
so previously issued shared-admin cookies are also unusable. The root-owned
socket broker has no credential read, Seerr request or Set-Cookie path. New
offline actual HTTP broker tests assert two different HA IDs receive 503 and
no cookie; nginx configuration and smoke tests assert stale sessions, API paths
and direct browser routes remain blocked. `bash media_stack/local-ci.sh`:
**259 tests passed** (134 core, 63 experience, 6 books, 35 subtitles,
21 Tizen) plus shell syntax/diff checks. No native backend/proxy or WebKit run.

**Not feature complete:** this intentionally disables Seerr browser UI.
To restore safely, demonstrate a real Seerr 3.5.2-supported mechanism creating
an independent least-privileged session for each HA identity, with verified
HA-to-managed-Jellyfin-to-Seerr IDs, no browser exposure of global API key or
administrator credentials, no reliance on per-user native password resets,
no cross-user `connect.sid` reuse, no user-supplied identity header and
server-side enforcement on every mutating request. Test two-user identity,
zero permission, permission revoke, stale cookies, admin-only endpoints,
logout and restart through native Jellyfin/Seerr/nginx on a disposable fixture.
Keep ISSUE-21 non-atomic user imports disabled. **STOP-SHIP** remains.

### Investigated safe restoration path: Seerr 3.5 Quick Connect (UNWIRED)

Current upstream Seerr documents `POST /api/v1/auth/jellyfin/quickconnect/initiate`
returning `code`+`secret`, `POST /.../authenticate` returning a Seerr cookie,
and a server-side Jellyfin `QuickConnect/Authorize?code=...&userId=...`
call can authorize the exact least-privileged household user. Seerr source
`server/routes/auth.ts` also shows Quick Connect **auto-creates** a user with
`defaultPermissions` when `newPlexLogin` is enabled, so successful login does
not automatically prove pre-existing permissions or no account creation.
Sources for upstream review: `https://github.com/seerr-team/seerr/blob/develop/server/routes/auth.ts`,
`https://docs.seerr.dev/api/get-main-settings/`; **verify the exact pinned
v3.5.2 source** and native behaviour before adoption.

Added non-executable-by-preview, offline-only candidates
`experience/seerr_quickconnect_contract.py` and `seerr_session_binding.py`.
Tests enforce an owner-bound HA → Jellyfin non-admin ID, an already-existing
Seerr record, defaultPermissions=0 and newPlexLogin=false, explicit
non-administrative rights (NONE/REQUEST only), Quick Connect approved for the
expected user, returned Seerr user ID and `/auth/me` consistency. Separate
transient binding tests verify browser cookie is only honored for the HA user
that obtained it, stale/duplicate/cross-user cookies, link switches, rights
elevation and expiry are refused; untrusted browser cookies must never directly
be forwarded to Seerr. Neither candidate is imported or callable by the live
broker, and neither bypasses the current nginx 503 gate.

**Remaining critical native/architecture gates:** pinned v3.5.2 source/security
advisory audit; Seerr/JA admin option `newPlexLogin` enforced before and during
Quick Connect (potential concurrent operator change is non-atomic); native
initiate/authenticate/cookie exchange with the real Seerr 3.5.2 and Jellyfin
12.4; verify `connect.sid` format, cookie rotation and logout; all nginx
`/seerr/*` paths require internal per-request HA/session authorization and
strip *all* client-supplied authentication/identity headers, stale cookies and
unsafe methods, including direct Seerr login API paths; validate Seerr
request/approval/revocation semantics with two users and physical/browser
clients. There is no release permission; **503 remains the executable policy**.

### 2026-11-22 further offline Seerr HTTP contract validation

The publicly indexed Seerr develop auth router (server/routes/auth.ts) defines
Quick Connect secret as an 8–128-character **hexadecimal** string. Corrected
the unwired candidate from permissive arbitrary strings and added malformed/
oversized secret regressions. Source:
https://github.com/seerr-team/seerr/blob/develop/server/routes/auth.ts
The exact v3.5.2 tag was not independently fetched; the GitHub connector
returned HTTP 403 at the time of inspection. Do not treat the develop source
as exact-v3.5.2 attestation.

Added seerr_loopback_adapter.py, an **unwired** fixed-path 127.0.0.1-only
HTTP adapter: admin-key GETs for settings and user roster; public POST
initiate/authenticate; cookie-only GET authenticated identity. It never
follows redirects, sends browser credentials or permits account mutations.
The synthetic ThreadingHTTPServer acceptance test exercises real loopback
HTTP for Alice and Bob, distinct session cookies, permission refusal,
malformed Set-Cookie, admin mutation refusal and strict port validation.
Four new tests pass. This is **not a running native Seerr 3.5.2**,
nor native Jellyfin challenge approval, ingress nginx or browser acceptance.

The production Seerr browser broker and ingress remain 503-only.
Native two-user Jellyfin/Seerr/nginx acceptance, first-login auto-create
race, per-request session authorization, real Seerr response fields and
logout remain mandatory STOP-SHIP gates.


### Native Seerr runner safety reconciliation (2026-11-22)

3.0 native JE review found a stale assumption in real_seerr.py: it expected
the now-forbidden link_profiles(..., apply=True) call to import household
accounts. The script now requires two independently pre-provisioned, exactly
Jellyfin-linked Seerr users at permissions=0 before any rights mutation.
It checks newPlexLogin=false and defaultPermissions=0, performs only GET
calls while verifying existing accounts, and refuses missing, duplicate,
mislinked, elevated or corrupt accounts. Even a deliberately empty POST
to /user/import-from-jellyfin has been removed.

After preflight, the disposable runner may grant synthetic requester rights
32 and revoke to 0, strictly as a permission/revocation test. Existing
empty Docker Seerr fixture now intentionally FAILS the prerequisite: this
is a known blocker, not evidence of passed native acceptance. A verified
trusted pre-provisioning fixture or proven atomic creation contract is
required; never restore risky global-default import simply to pass CI.
Offline adversarial tests cover the prerequisite. Browser /seerr/* still 503.

### Source-verified v3.5.2 blocker: POST /user ignores explicit permissions

On 2026-11-22 the exact official v3.5.2 source tarball was retrieved from
codeload.github.com and SHA256 measured as
d4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12.
server/routes/user/index.ts POST /user persists **global**
settings.main.defaultPermissions irrespective of any caller-supplied
permissions:0. The proposed local-create workaround is **REJECTED** and its
unwired code/tests removed. The Quick Connect current-user link in
server/routes/user/usersettings.ts does preserve existing permissions and
remains available only after independent safely provisioned accounts exist.
See docs/media-stack/ISSUE-21-SEERR-ATOMIC.md for source line references.

The real Seerr Docker script still intentionally fails pre-provisioning
without two independently verified zero-rights users; no Seerr browser or
native release acceptance was obtained. Native test-only *exclusive fixture*
preprovisioning is possible to investigate but should not be described as
source-level atomicity, nor enabled for shared or production Seerr.

### Seerr cookie-to-HA binding invariants tightened (offline)

The still-UNWIRED SeerrSessionBindings candidate now refuses any attempt to
reuse the same Seerr cookie, Jellyfin account ID OR Seerr user ID for two
different HA identities. This protects the original shared-admin regression
even if a future session supplier erroneously delivers distinct cookies for
the same privileged Seerr account. Explicit revocation is required before
switching a given HA identity to another Jellyfin or Seerr account. The
binding retains HA-safe same-principal cookie renewal, expiry and revocation.
Incoming Cookie headers containing NUL, DEL or other control characters fail
closed; only the one verified connect.sid cookie is ever returned.

Added offline tests for duplicate principals, same cookie across two HA users,
same-account rotation, cross-account switch, rejected-collision preservation,
expiry, and concurrent double-binding. All are pure mock/host tests; **no
nginx auth_request or production Seerr browser route imports this class**.
Actual native Seerr cookie/HA ingress binding remains STOP-SHIP and requires
trusted HA identity derivation, CSRF protections, revocation and logout.

### ISSUE-14 pinned Seerr source-only zero-rights patch (UNDEPLOYED)

Reviewable patch modifies six non-owner creation paths in Seerr v3.5.2
auth.ts and user/index.ts to set permissions=0 directly at creation,
not via global defaultPermissions. Two first-run owner ADMIN assignments
remain unchanged. This changes default-rights semantics for new Plex,
Emby and local users and needs compatibility/security review. Official
tarball SHA256 was attested:
d4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12.
Git apply without fuzz + exact byte comparison PASS on pinned source.
See docs/media-stack/ISSUE-14-SEERR-SOURCE-PATCH.md for details.

UNDEPLOYED. No Seerr compile, native image, database insert race, nginx
auth_request, HA WebKit/iOS/TV or native Jellyfin/Seerr integration test.
Custom-image and isolated runner approvals remain open. Browser 503 and
the import prohibition are unchanged.

### Seerr Quick Connect challenge race (offline-only hardening)

The UNWIRED prepare_existing_qc_session flow previously verified HA ownership
and Jellyfin non-admin policy only *before* authorizing the Jellyfin Quick
Connect challenge. During an extended challenge the HA profile may transfer,
rename or be disabled, or the Jellyfin account can become an administrator.
A post-authenticated Seerr cookie could otherwise be returned from an
outdated pre-challenge assumption. The candidate now re-reads the HA-to-managed
Jellyfin owner mapping and Jellyfin user state after the Seerr session identity,
rights, current settings and roster are re-verified. Any owner, name, GUID,
disabled/admin policy drift refuses returning the session cookie. Three
additional offline tests cover transfers, privilege/disable/rename/UID
changes and an unchanged normal user. The later offline-only minted-session
cleanup below now attempts upstream logout on post-auth rejection; its native
revocation behavior still requires verification. Browser /seerr/* remains HTTP 503.

### Seerr Quick Connect minted-session cleanup (UNWIRED, offline)

The source-only Quick Connect candidate previously rejected late HA/Jellyfin
owner changes but did not revoke a Seerr session already minted by the
upstream /auth/jellyfin/quickconnect/authenticate call. It now treats the
validated connect.sid as a cleanup capability: any failed *post-auth*
principal/owner/rights/default-settings/roster check requires an authenticated
POST /api/v1/auth/logout with that cookie before refusing. Failed or
unconfirmed cleanup raises a distinct fail-closed error; it is never taken as
a successful revocation. Normal accepted sessions are not logged out.

The fixed-path loopback-only HTTP adapter supports this exact Seerr logout
route with a user cookie, never an administrator key. A synthetic real
127.0.0.1 HTTP test verifies that post-auth rights elevation causes logout
and the old cookie is denied by subsequent /auth/me calls. Other offline
tests cover HA-owner drift and failure/exception during logout, plus
successful logout after stable authentication.

Limits: the native Seerr v3.5.2 session destroy/cookie and end-to-end HA
binding have **not** been exercised. If upstream issues a malformed or
unavailable session cookie, it cannot safely be targeted for revocation:
browser ingress remains 503, and full native failure-case tests are a
release blocker. This candidate remains UNWIRED.

### ISSUE-62 independent review / dedicated-household policy candidate

Separate 3.0 source review ISSUE-62 completed at peer
f6f625bdac1edb7b096c02f96b856536560ce6b6. The six zero-rights
substitutions are conditionally reasonable ONLY at source-design level.
Reviewer flagged global defaultPermissions UI mismatch, changed semantics
for Plex/Emby/local accounts and existing users retaining privileges.
No full pinned-source replay by peer or native/release acceptance.

Propose a custom patched Seerr ONLY for a dedicated HA household instance:
new nonowner users start NONE and REQUEST is explicit operator approval.
New UNWIRED read-only roster preflight verifies exact allowed Jellyfin IDs,
only approved request grants, owner ADMIN, disabled newPlexLogin, default
zero, no unknown/duplicated users or truncated roster. Eight host tests.
This does not fix truthful UI setting semantics or establish native
provisioning/CSRF/session safety. Coordinator policy decision, native and
independent security reviews remain open. Browser /seerr/* HTTP503.
