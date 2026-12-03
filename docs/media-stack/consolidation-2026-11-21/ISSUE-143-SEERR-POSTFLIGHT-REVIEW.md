# ISSUE-143 — independent source/security review of post-Seerr policy recheck

**2026-11-23 AEDT — BOUNDED SOURCE-ONLY PASS.** This finding is limited to
the offline, **UNWIRED** per-request HA/Jellyfin/Seerr session contract. It
is **not** a real Seerr 3.5.2, browser/HA ingress, CSRF, upstream logout,
account lifecycle, Nix or six-service release approval. `/seerr/*` continues
to return **HTTP 503** (STOP-SHIP).

## Fixed target and inspected source

Reviewed peer `work/media-3.1-identity` commit
`ee4d6600882ae68c9ec63022b7690353b77aea15` read-only; no peer writes.
The standalone contract is
`media_stack/sso/experience/seerr_per_request_contract.py:12-73`; its
regression tests are `test_seerr_per_request_contract.py:39-226`. The
underlying `seerr_session_binding.py:45-118` retains the independently
accepted `c29249f` generation identity/TTL guard from ISSUE-110. The
`seerr_quickconnect_contract.py:22-28` and `seerr_household_policy.py`
require **exact 176 = REQUEST32 | AUTO_APPROVE128 | MANAGE_REQUESTS16**, with
no added ADMIN2, MANAGE_USERS8, or other bits.

## Positive source observations

- `authorize_household_request` requires a trusted server-supplied `ha_id`;
  rejects missing/invalid identity, gets HA owner ID/name, verifies exact
  linked Jellyfin account ID, name, `IsDisabled is False` and
  `IsAdministrator is False` **before** any Seerr lookup (`:49-55`).
- It runs Seerr `whoami` inside `checked_whoami`, **then** re-reads HA owner,
  Jellyfin account policy, HA owner again (`:57-66`). That closes the
  original unguarded delay during Seerr's own backend network call.
- Underlying binder then compares the **same cookie's current installation
  object identity**, exact Seerr ID/Jellyfin user/permission mask176, and
  monotonic expiry under its final lock (`seerr_session_binding.py:86-118`).
  An older invalid response cannot remove a newer rotated binding; a valid
  old response after rotation cannot authorize it.
- Errors in the new owner and Jellyfin lookups are normalized to
  `ExperienceError`; in the wrapped `whoami` path the binder denies and
  compare-current-evicts the failed session, rather than returning a cookie.

## Independently reproduced offline evidence

All tests executed **read-only** against peer Python source with `python3 -B`
under `orch test` and no network, Docker/Nix, user credentials, or HAOS.

1. Existing targeted unit suites:
   `test_seerr_per_request_contract`, `test_seerr_session_binding`,
   `test_seerr_quickconnect_contract`, `test_seerr_dedicated_policy`:
   **54/54 PASS**. Audited test command SHA256
   `225bcf2597712021160f85bfc425a67452eb2154c62f972fee76bfa5a52f277e`;
   output log under `orch` turn `40ebf749-ceec-46f7-98bb-e3e07846c6ce`.
2. Independent deliberately hostile callback simulation: **8/8 PASS**:
   trusted owner/Jellyfin/role176 success returns only its own SID;
   disabling Jellyfin during slow `whoami` denies/evicts;
   Jellyfin admin promotion denies/evicts;
   HA owner reassignment denies/evicts;
   extra ADMIN2 permission (`178`) denies/evicts;
   old valid `whoami` during rotated-cookie installation rejects old request
   while preserving newly installed SID;
   HA owner lookup outage after Seerr `whoami` fails/evicts;
   initial administrator account is rejected **before** Seerr `whoami`.
   Audited command SHA256
   `22901e25e3082ceacb1b760bba853c584e021ea89d5a936b502030bb5089aca7`,
   output SHA256
   `62e7cc322245f1c7cb4cd8c84882529874d802fa2d1eb5321ff0cab1dfe2ae11`.

## Unverified boundaries and limitations

- HA owner + Jellyfin account + Seerr DB/cookie are distinct non-atomic
  systems. A revocation occurring **after the last postflight HA lookup or
  Jellyfin policy read**, but before ingress forwards the cookie, still
  needs native synchronous invalidation / revocation acceptance. Source
  checks alone cannot prove zero request exposure across that boundary.
- `SeerrSessionBindings.revoke` removes **local state only**; upstream Seerr
  logout, direct-cookie bypass, session reuse after restart/multiple workers,
  and actual Seerr 3.5.2 browser identity rights are not proven.
- An unexpected transport error directly from `whoami` propagates before
  the postflight callback and may leave the cached local binding; it does
  **not** return a cookie for that failed request. Define retry/eviction and
  HTTP fail-closed handling in the future native ingress adapter.
- Real HA Supervisor/nginx `auth_request`, trusted principal provenance,
  canonical URL/cookie handling, CSRF on state-changing operations, genuine
  two non-admin browser Seerr sessions, Jellyfin disable/unlink timing, and
  cross-household isolation must be tested **natively** before `/seerr/*`
  can be enabled. Seerr admin-denial cannot be inferred from server API key
  with a spoofed user header; require genuine user-cookie proof.
- No full six-service Nix/HAOS preview runner was used or approved. Original
  Media 3.0 ISSUE-13 remains OPEN.

## Reviewer disposition

**PASS, bounded source/security review only**, for the two-pass HA/Jellyfin
post-`whoami` revalidation at exact `ee4d660`, linked to the accepted binder
`c29249f`. **No source-specific blocking regression was reproduced** in
these offline tests. Return ISSUE-143 to an independently authorized
reviewer/coordinator for formal approval; do not self-approve the review or
relax native release gates. The 3.1 owner remains responsible for native
implementation and review. Both worker branches were respected.
