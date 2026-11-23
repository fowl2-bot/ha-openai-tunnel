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

## Real-browser user-cookie acceptance prerequisite

The disposable native runner now requires two independently issued,
owner-approved Seerr user browser session cookies in private 0600 files
ci-allowed-seerr-cookie and ci-denied-seerr-cookie under its throwaway
fixture root. They must be generated through legitimate isolated Seerr
3.5.2 login for pre-enrolled Jellyfin accounts, not fabricated, copied
from the administrator or borrowed from live HAOS. If absent, the runner
refuses before any Seerr API request or mutation.

Before accepting the sessions, the native runner checks GET /auth/me
for each user's Seerr ID, Jellyfin UID and mask176. Using each genuine
cookie WITHOUT global X-Api-Key or X-Api-User, it checks that an admin-only
settings GET is denied (independent of CSRF), then attempts idempotent
settings and user writes and requires denied responses. POST/PUT rejection
alone could arise from missing CSRF tokens, not insufficient privilege;
native browser role acceptance must distinguish those explanations.
Server-side Jellyfin Enhanced API-key delegation is not evidence of
non-admin browser authority.

### Positive household rights fixture (UNRUN)

The disposable native runner also has an explicit **positive** test using
the two already-verified, distinct *non-admin* Seerr cookies, before it
temporarily revokes the second test user:

1. The first household user requests one additional test movie (TMDB 680)
   with a direct POST /request. Native Seerr must return HTTP 201,
   status=2 APPROVED, and requestedBy.id equal to that user's Seerr ID.
2. The second household user, still with exact role 176, must see the
   first user's created request via GET /request?take=20.
3. An attempt to approve that already-approved request must return
   HTTP 409, but this is **only** evidence of a state conflict.
   It cannot prove MANAGE_REQUESTS: upstream might check the state
   before permission.
4. For actual management proof, the disposable fixture administrator
   temporarily downgrades Alice to REQUEST-only mask32, verifies the
   changed permissions via Alice's real browser cookie, then Alice
   creates a *different* pending request (TMDB 603).
5. Alice's own REQUEST-only cookie must receive HTTP 403 when trying
   to approve that pending request. Bob's genuine mask176 cookie must
   approve the **same pending request** (HTTP 200/status=2) and
   read back the approved state and Alice as original requester.
6. Finally restore Alice to mask176 using the sealed fixture-only
   administrator API, even on failures, and verify her actual cookie
   reads back mask176. Administrator API credentials are NEVER used
   for the browser rights assertions. No download services are configured.

The source contract is documented in the official Seerr API:
https://docs.seerr.dev/api/create-new-request/
https://docs.seerr.dev/api/get-all-requests/
https://docs.seerr.dev/api/update-a-requests-status/
Checked 2026-11-23; behavior is still unverified against the pinned
3.5.2 container. The manager-state conflict 409 false-positive was
reported in independent ISSUE150 (changes requested); the disposable
fixture now uses pending-state role32/role176 positive+negative proof. The native fixture must be disposable, have no
Sonarr/Radarr service connections, and contain no real household user
credentials. Missing real user cookies fail before first network call.

These checks currently have only synthetic host tests. Native cookie
acquisition, positive auto-approval and cross-household request-management,
CSRF/logout/revocation and HA/nginx remain unverified; no native runner
approved. Never log or commit browser session cookies.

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
