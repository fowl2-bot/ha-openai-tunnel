# Seerr 3.5.2 native CSRF: actual packaged middleware and fixture contract

2026-11-24 AEDT. ISSUE-14 source/worktree-only continuation. Operator
account bootstrap is **not complete** and no authenticated real Seerr
two-user browser test is claimed.

## Exact native middleware observed, without Jellyfin accounts

The actual pinned Seerr3.5.2 OCI image (SHA256
aadee014b40e28cf9aa4928bc9d1183a6eb08f8c44d543cddc9efdcb16549be2,
image source tag 18a90b4ed962cc56abc9087e305da5c18a3c7275) bundles
@dr.pogodin/csurf 1.16.9. Running that middleware and its actual
Express/cookie-parser dependencies in an ephemeral rootless Podman
network-none container, on 127.0.0.1 **inside the container only**:

- correct _csrf cookie plus X-XSRF-TOKEN header: HTTP204;
- missing X-XSRF-TOKEN: HTTP403;
- valid token paired with a DIFFERENT _csrf secret: HTTP403;
- complete secret+token pair transplanted together: HTTP204.

The last test matters: this is a **cookie-based double-submit
scheme**, not an authenticated user-session-bound CSRF secret.
A complete pair will work independently of a Jellyfin or Seerr
session. The library does not embed expiry timestamps in tokens;
the secret cookie's lifetime/revocation is a separate concern.
Thus review ISSUE169's demanded "wrong user" and "expired token"
negative cases cannot be asserted as standalone guarantees of
this native CSRF implementation. We instead MUST test that
the Seerr **login session** enforces user rights and invalidation
independently; cross-user complete-pair replay is not an RBAC bypass.

Seerr shipped settings default network.csrfProtection=false.
Seerr shipped network route at /api/v1/settings/network is admin-gated
in routes/index.js. The setting is consumed when middleware initializes
in dist/index.js; changing it requires restarting the isolated
instance before accepting any CSRF test.

## Offline fixture source remediation

real_seerr.py now:

- Asserts authenticated administrative GET /settings/network reports
  csrfProtection is literally True (not integer 1/string "true")
  BEFORE accepting any real household cookie/permission evidence.
- Handles the preinitialized Seerr path without blindly repeating
  /settings/initialize or resetting policy, after admin login.
- Supports a validated _csrf cookie and X-XSRF-TOKEN header pair on
  real HTTP calls. It obtains a fresh pair for each authenticated
  native cookie using GET /auth/me, and a separate pair for admin
  session and optional pre-login authentication. Never prints tokens.
- Probes the real Seerr manager route using a deliberately nonexistent
  request 2147483647. For role176, valid CSRF + actual authenticated
  cookie must reach the handler and return 404; missing/mismatched
  XSRF must return 403 BEFORE that handler. No media is created or
  existing request changed by this probe.
- Injects matching CSRF credentials into ALL synthetic browser-cookie
  mutating permission tests, and also privileged fixture admin
  role-change operations.
- Retains the real two-user role32-denial vs role176-pending-approval
  differential and exact native cookie checks.

Host-only tests cover cookie extraction/header validation, absent and
bad settings, missing/mismatched token failures and a false
CSRF-disabled server, plus static ordering. These remain simulated
transport tests; they do not count as native authenticated acceptance.

## Genuine disposable user bootstrap is still mandatory

1. A trusted operator must perform the isolated Jellyfin first-run
   account setup through an accepted local supported UI, rather than
   have this agent retry the previously blocked credential-setting
   action. Initial Jellyfin first-user name is root on pinned 12.4,
   so any fixture alias/username must be reconciled first. Use
   synthetic users only; do NOT supply passwords or Seerr cookies
   through this chat or orch mail.
2. Pre-enrol two separate Jellyfin users in disposable Seerr through
   the supported account-management flow; verify exact role176
   per user, no administrator rights or automatic unknown-user
   import. Obtain two independently authenticated connect.sid
   cookie fixtures stored 0600 inside the isolated environment.
3. Explicitly set network.csrfProtection=true using the
   administrative Seerr settings flow, restart the isolated Seerr
   server and renew login/browser cookies. No public network
   listener; tests must run from within network-none pod.
4. Run native cookie/CSRF probe and real role176/role32 differential.
   Verify valid-token role32 gets RBAC403 but role176 can approve
   the SAME pending request HTTP200 with readback. Check logout
   invalidates connect.sid even when a valid double-submit CSRF
   pair is reused, and verify separate Alice/Bob principals.
5. Next verify HTTPS/HA nginx auth_request, real CSRF and reverse
   proxy cookie scopes, logout/revocation/restart, then independent
   release review. HAOS /seerr/* remains HTTP503 until accepted.

The existing docker-jellyfin.sh fixture starts fresh instances but
real_seerr.py requires previously enrolled accounts+real cookies before
any network call: the operator setup stage must be distinct. This
source patch does NOT pretend to provision missing users or make
the fresh automated runner instantly pass.
