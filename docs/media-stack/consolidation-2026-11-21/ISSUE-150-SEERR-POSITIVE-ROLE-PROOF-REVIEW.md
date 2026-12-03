# ISSUE-150 — independent review of genuine-cookie Seerr positive role fixture

**2026-11-23 AEDT — CHANGES REQUESTED to the source-only proof contract.**
Exact reviewed 3.1 commit: `a20b6ce6d9167f7a7d72af3a92a7ef7cc2448f77`.
This review audits only the **UNRUN**, strictly disposable native acceptance
harness; it did **not** test Seerr 3.5.2, nginx, HAOS, production accounts,
real browser cookies, Docker/Nix/WSL, or external endpoints. No edits to
3.1. `/seerr/*` remains **HTTP 503**, whole release **STOP-SHIP**.

## What is sound in the proposed source

- `media_stack/sso/experience/real_seerr.py:95-145` checks two distinct
  independently supplied browser `connect.sid` values using cookie-only
  `/auth/me`, checks exact Seerr IDs, Jellyfin IDs and household permissions
  **176 = REQUEST32 | AUTO_APPROVE128 | MANAGE_REQUESTS16**. It deliberately
  refuses a global X-Api-Key / X-Api-User as evidence for real end-user
  browser authority, and checks negative settings/user controls (with the
  documented caveat that a POST denial can be CSRF rather than RBAC).
- `real_seerr.py:148-175` specifies a genuine cookie-only Alice `POST /request`
  for a known disposable TMDB movie 680, requiring HTTP201, status=2
  autoapproved and Alice's Seerr ID as `requestedBy.id`. In the actual
  `main()` path this runs **after** the user-cookie preflight, following
  pre-enrolment and a dedicated-household policy check.
- The fixture uses no Sonarr/Radarr integration and no admin token for these
  user-cookie checks; native test activation remains conditional on a
  separately approved and genuinely isolated disposable runner. The code
  correctly marks these as UNRUN, not empirical native acceptance.
- Existing local 3.1 host-only offline tests
  `test_real_seerr_cookie_boundary test_real_seerr_preprovision` pass
  **22/22** with `python3 -B`, read-only, no bytecode cache writes.

## Evidence defect: an already-approved HTTP409 is not positive RBAC proof

`real_seerr.py:177-199` counts two things as establishing Bob's
`MANAGE_REQUESTS`: `GET /request?take=20` returns Alice's request, then
`POST /request/{id}/approve` returns **409** for an already-approved request;
the helper reports `other_member_management_checked: True`.

This inference requires two independent **unverified assumptions** about
Seerr **v3.5.2** backend implementation: (1) the GET listing is inaccessible
to a REQUEST-only member, and (2) the approve endpoint checks
`MANAGE_REQUESTS` **before** rejecting an invalid approved→approved state
transition. A server could return listing 200 for all authenticated users
and 409 for a duplicate approval before its authorization middleware. Under
that plausible ordering, no privileged management action is actually
proven. No exact version-pinned route/middleware source or *native*
permissions-order control result was supplied in this task. These cases
must not be interpreted as real Seerr vulnerabilities without backend
verification.

**Independent reproducible in-memory counterexample:** first passed
`verify_native_household_cookies` with Alice and Bob each having exact
role176; **then** changed Bob's mock effective permission to role32
(`REQUEST` only). Simulated a generic 200 listing and 409 state conflict on
Bob's approve POST. `verify_native_household_request_rights()` nevertheless
returned `other_member_management_checked=True`. The test is deliberately
synthetic: its 409 is a *hypothetical* authorization-order counterexample,
not a claim that Seerr 3.5.2 actually behaves this way.

Recorded through `orch test` (ISSUE-150, source-only), command SHA256
`af08334f5e35860f4bd73fb1176cff9d64baebd6ce9e17660b9f1ffa912e222c`,
stdout SHA256 `8a603c827cb34b9e1212dca6308123d5065a7aeb88d6a4abe92932d0d7a8e840`.
No remote calls, native runtime or peer writes. This test demonstrates the
**acceptance helper's ambiguity**, not an effective role escalation.

## Required change before counting positive MANAGE_REQUESTS as accepted

Choose one narrowly scoped disposable **positive or differential native**
proof, still using only Bob's genuine non-admin cookie:

1. **Preferred positive state-transition test:** prepare an **Alice-owned
   pending** request (in disposable fixture only, with no automated content
   download), then Bob with verified role176 successfully approves it via
   the actual route; read back its final status and ownership. Explicitly
   verify operation succeeds with Bob but not a role32 non-manager. Restore
   temporarily modified fixture permissions and keep request IDs isolated
   from any real household data.
2. **Alternative negative differential:** on the *same* already-approved
   request and with the exact same server/version, prove a genuine
   role32 user fails the approve endpoint with a permission denial before
   a role176 user's 409 conflict; verify the server's authorization middleware
   ordering against the exact pinned Seerr route. A 409 **alone** is
   insufficient. Do not claim HTTP403 proves RBAC if CSRF validation might
   explain it.

Also keep explicit fixture freshness/no external download checks: source
comments currently require them of the operator; the helper itself does
not enforce them. `GET /request?take=20` can produce false negatives on
nonempty libraries and is not, without version-pinned auth evidence, a
permission proof. These are acceptance/fixture limitations, not new
production regressions.

## Disposition and unchanged safety gates

**CHANGES REQUESTED, bounded source-test evidence only** for the
MANAGE_REQUESTS-positive claim at exact `a20b6ce`. Alice's cookie-only
request and expected autoapproval are a useful test design; the Bob
already-approved 409 check must be replaced or independently validated
before it counts as native cross-user management acceptance. User-approved
standard role176 is unchanged. Native user-cookie identity, HA/Jellyfin
owner and revocation, backend logout, CSRF/ingress, multiworker isolation,
and full six-service ISSUE-13 remain separately STOP-SHIP. Do not activate
browser Seerr routing based on these host tests.
