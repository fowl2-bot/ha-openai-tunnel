# Media Stack 3.1 — Seerr household permissions (APPROVED DESIGN)

Decision: 2026-11-23 AEDT, explicit household owner instruction.

## Purpose

Use the **standard, unmodified Seerr 3.5.2 permission model**. Seerr is
dedicated to the trusted HA household. Household members can freely request
movies and TV, auto-approve their requests, and manage other members'
requests. They are not Seerr administrators and cannot manage users.

| Permission bit | Value | Household member |
| --- | ---: | --- |
| REQUEST | 32 | Yes |
| AUTO_APPROVE | 128 | Yes |
| MANAGE_REQUESTS | 16 | Yes |
| ADMIN | 2 | No |
| MANAGE_USERS | 8 | No |

The ordinary household role is exactly 176 (32 + 128 + 16), with **no
additional permission bits**. Do not imply that 4K or other optional rights
are included. Initial Seerr owner bootstrap retains ADMIN independently.

Bit values are taken from Seerr/Overseerr permission references, and the
exact packaged v3.5.2 permission enum and feature behavior remain a native
acceptance gate. Request management includes viewing, approving, declining,
modifying, removing and retrying other users' requests, and may bypass
quotas for certain operations. Approved requests can trigger downloads.
This is accepted for a trusted household, not guests.

## Enrolment / policy enforcement

- Configure Seerr defaultPermissions=176 and newPlexLogin=false.
  **Do not enable automatic sign-in/account creation** for any Jellyfin user:
  that would let a guest inherit household-wide MANAGE_REQUESTS.
- Enrol only owner-approved, already managed non-admin Jellyfin profiles.
  Bind HA owner -> managed Jellyfin user GUID -> existing Seerr user ID.
  Enrolment must be controlled separately from ordinary browser login.
- The existing Seerr roster must include precisely one owner id=1 with
  ADMIN and exactly the managed household member IDs. Reject foreign
  Plex/local/unlinked or duplicated users, missing members, and unexpected
  permission grants. No implicit permission corrections or adoption.
- Every household member must have exactly the role 176, including at
  Quick Connect initiation, session issuance and later per-request binding.
  Any changes to ADMIN, MANAGE_USERS, missing request/auto-approve/manage
  bits, or other grants invalidate the proposed session mapping.
- Keep Seerr global admin API key server-side; no shared Seerr admin
  session, no client-supplied identity/X-Api-User and no automatic account
  import from Web/Quick Connect.
- A member may use MANAGE_REQUESTS but must be denied user and settings
  administration. Monitor request/download and storage activity as an
  operational matter, not a zero-rights provisioning gate.

## Retired design

The v3.5.2 six-site zero-permission source patch and its byte verifier/tests
were REMOVED from the active branch. The zero-rights requirement, associated
custom-build/compatibility blocker and defaultPermissions=0 assumptions are
SUPERSEDED by this decision. Historical source/security findings remain in
Git and the ISSUE-21/ISSUE-62 review record, not as a shipping requirement.

The source-verified observation that Seerr 3.5.2 ignores a caller-supplied
permissions override during POST /user remains true, but no longer requires
an upstream patch for this household use case. The unresolved requirement
is **trusted enrolment and per-user SSO**, not atomic zero-permission grants.

## Still STOP-SHIP

All changes here are offline code/fixture policy and documentation only.
Native tests must confirm the exact Seerr 3.5.2 bitfield and request
management/auto-approval behavior, reject ADMIN/MANAGE_USERS and unrelated
accounts, exercise user-level Jellyfin/Seerr Quick Connect with two distinct
cookies, late logout/revocation, HA/nginx per-request authorization and
CSRF protection, and ensure no cross-user session sharing or key leakage.

The real Seerr 3.5.2 native integration test has **not** been run after this
policy change. No live HAOS, Docker, CI, GitHub API/Actions, WSL or device
changes are authorized. Seerr browser ingress remains HTTP 503. A separate
non-GitHub isolated native runner requires explicit authorization.
