# ISSUE-169 — pinned Seerr 3.5.2 CSRF default and native fixture gap

**2026-11-24 AEDT — CHANGES REQUESTED (native acceptance fixture only).**
The 3.1 *host source and synthetic tests* do not yet enable or prove native
browser CSRF protection. No actual CSRF request or production attack was
attempted. `/seerr/*` stays **HTTP 503**, full release **STOP-SHIP**.

## Pinned native evidence and independent source verification

3.1 owner commit `f324e291ec3d428783a835ab784e53895897b1e4`,
`docs/media-stack/consolidation-2026-11-21/SEERR-352-PINNED-NATIVE-AUDIT-2026-11-23.md`,
reports read-only extraction of actual Seerr 3.5.2 image digest
`sha256:aadee014b40e28cf9aa4928bc9d1183a6eb08f8c44d543cddc9efdcb16549be2`,
`/app/committag.json` commit `18a90b4ed962cc56abc9087e305da5c18a3c7275`.
Its `/app/dist/lib/settings/index.js:254` defaults
`network.csrfProtection` **false**; `/app/dist/index.js:192-205` only
activates `csurf`/XSRF token handling when enabled, changing session cookie
SameSite from lax to strict. Separately, shipped request-route
`isAuthenticated(MANAGE_REQUESTS)` precedes HTTP409 state-conflict logic;
that settles the *version-specific* role check order, not CSRF.

Independent 3.0 reviewer inspected unmodified 3.1
`media_stack/sso/experience/real_seerr.py` at exact
`f324e291ec3d428783a835ab784e53895897b1e4`:

- `request()` at lines 32-55 has `data`, `key`, `cookie`, `user` arguments;
  forwards `Cookie` but has **no CSRF/XSRF token or header facility**.
- `main()` at lines 343-348 only sets `defaultPermissions=176` and
  `newPlexLogin=false`, never explicitly enables `csrfProtection` or checks
  that Seerr reports it enabled. It then calls cookie-only POSTs in native
  identity/admin-denial and pending-request differential checks (lines
  359-387) with no CSRF token. A successful cookie-only POST in this setup
  cannot be counted as valid per-user CSRF defence.
- `test_real_seerr_cookie_boundary` and
  `test_real_seerr_preprovision` **30/30 PASS** while these source gaps
  remain. These mocked host tests cannot establish native CSRF activation.

Audited `orch test` source-only static AST check (rc0) command SHA256
`aa4bbd8187ced99de7a3a376f9bbd92d6b85464f9c23f6e512a5df15760c9b67`,
stdout SHA256
`df2a71017af8f638a5cd2743d04b3cdd92ac9feff0ee20c21fc0c1bf7d5e3631`.
Existing host tests (rc0) command SHA256
`bb9be86dea7297789e8d5da3f99e00b9b799d7a5c4dd4f6e4b88abfc1adb286d`.
No user credentials, Podman/WSL, HAOS or peer write used.


## 2026-11-25 factual correction (supersedes steps 2–3 below where inconsistent)

This historical audit established a real CSRF-disabled fixture gap at
peer `f324e29`. Its requirement for per-user/session-bound or
independently expiring *CSRF tokens* is **not a property of the exact
shipped Seerr 3.5.2** `@dr.pogodin/csurf` 1.16.9 double-submit flow.
The native isolated middleware returned HTTP204 with an entire valid
cookie-secret/header pair transplanted to a different session.
Missing header or mismatched secret/header returned HTTP403.
There is no native token time-to-live guarantee. This does **not**
bypass `connect.sid` authentication or account RBAC; those must
be tested independently, especially after logout and rotation.

Peer source `4d806863508471d00496dc9e9c91d6857ef0173a`
introduced readback of CSRF-on settings and native pair transport.
`4abb32926192ff63ee73c08a748d867b977743cd`
corrected the final admin POST/PUT path and added mutation AST
coverage. ISSUE-169 was independently approved DONE for its
bounded source finding. Real native two-user Seerr session,
CSRF/role176/role32 differential and HA/nginx remains **UNRUN**.
Only require wrong-user/expiry denials for the *authenticated
Seerr session*; demand CSRF 403 for missing or mismatched
double-submit pairs. Preserve STOP-SHIP and browser HTTP503.

## Minimum native acceptance change

1. In the *approved disposable Seerr fixture*, **explicitly enable**
   `network.csrfProtection`, read back and assert it is still enabled after
   initialization/restart. Fail closed before any browser mutation if not.
2. Obtain the genuine **per-session** CSRF token/cookie/header through the
   exact pinned native flow. Pass only the correct token with each simulated
   browser state-changing request. Require positive actions (Alice request,
   Bob manager approval) to work **with CSRF enabled**; no admin API key or
   synthetic user header in user browser calls. Do not weaken protection
   to make tests pass.
3. For each relevant account/session verify **missing**, **wrong user's**,
   **expired/replayed when applicable**, and invalid tokens deny mutation;
   verify the state remains unchanged. Distinguish a 403 from CSRF vs a
   403 from RBAC using valid-token role32 vs role176 controls and safe GETs.
4. Verify effective behaviour after browser logout/rotation, HA account
   transfer, native Seerr restart and actual HA/nginx ingress mapping, not
   only Seerr direct localhost HTTP. Keep distinct CSRF domains on HA pairing
   and native Seerr API, rather than assuming HA form CSRF covers Seerr.

**Disposition:** CHANGES REQUESTED on *native fixture's CSRF acceptance*
source. This finding does not overturn ISSUE-164's independent bounded
**PASS for the source-design role32/176 positive pending approval**. Native
CSRF/real user-cookie security and full ISSUE-13 six-service release remain
unverified. Do not activate browser routes.
