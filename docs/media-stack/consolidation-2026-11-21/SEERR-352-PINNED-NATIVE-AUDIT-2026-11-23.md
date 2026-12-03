# Exact pinned Seerr 3.5.2 native authorization and CSRF audit

Date: 2026-11-23 AEDT. ISSUE-14; actual installed pinned OCI image,
inspected in devLaptop Ubuntu WSL2 rootless Podman with --network none,
no app server/accounts/cookies/host mounts or published ports.

Manifest digest: sha256:aadee014b40e28cf9aa4928bc9d1183a6eb08f8c44d543cddc9efdcb16549be2.
Image /app/committag.json: 18a90b4ed962cc56abc9087e305da5c18a3c7275.

## Actual compiled route, not simulated backend ordering

- /app/dist/routes/index.js:154 mounts /request under isAuthenticated().
- /app/dist/routes/request.js:634 registers POST /:requestId/:status
  with isAuthenticated(Permission.MANAGE_REQUESTS) BEFORE the handler.
  The handler subsequently rejects already-approved state with 409
  around line 658. For THIS exact native build, a route-generated 409
  necessarily follows MANAGE_REQUESTS authorization. ISSUE150's
  synthetic counterexample still correctly invalidates ungrounded
  assumptions about a generic server; exact compiled route ordering
  now supplies the missing version-specific evidence.
- /app/dist/middleware/auth.js obtains the principal from either
  req.session.userId or privileged X-Api-Key plus optional X-Api-User.
  Global admin key impersonation does not prove a real browser session.
- Executed the native shipped isAuthenticated and hasPermission modules
  directly inside this image with a synthetic req.user permission
  callback and no network/database. All SIX checks passed:
  REQUEST-only 32 denied 403; MANAGE_REQUESTS-only 16 accepted next();
  approved household 176 accepted next(); AUTO_APPROVE-only 128, NONE
  0 and MANAGE_USERS-only 8 all denied 403.
  This is compiled native middleware evidence, NOT real authenticated
  browser HTTP request approval. The stronger two-user pending-state
  role32-versus-role176 differential from df7f217 remains required.

## Critical additional production gate: CSRF defaults OFF

/app/dist/lib/settings/index.js:254 defines fresh network.csrfProtection
as FALSE. /app/dist/index.js:192-205 installs csurf middleware and
issues XSRF-TOKEN only when this option is explicitly enabled. The
session cookie SameSite changes from lax to strict when enabled.

A successful cookie-only POST in the existing disposable runner does
NOT prove CSRF defence. Actual native and HA/nginx acceptance must
explicitly enable CSRF and verify per-user session and token handling,
including missing, wrong-user, expired tokens and logout. Distinguish
role-based 403 from CSRF-driven 403 by a no-side-effect authenticated
GET check and the pending-state role32 vs role176 differential. Never
disable CSRF just to make a fixture pass.

## Residual STOP-SHIP

No genuine two-user Seerr/Jellyfin session cookies, native browser
role176/role32 HTTP integration, CSRF/logout/revocation tests, HA-nginx
auth_request or iOS/TV acceptance have run. The previous user-setup
bootstrap attempt was blocked and was not bypassed. HAOS /seerr/*
remains HTTP503. No host network, live services or credentials changed.
