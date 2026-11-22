# ISSUE-21 — Seerr zero-rights import safety (offline)

Seerr 3.5 `/user/import-from-jellyfin` accepts Jellyfin IDs, but this integration has **no verified atomic per-user `permissions=0` override or transactional compare-and-swap of `defaultPermissions`**. The former implementation read global defaults (0), imported, then checked the response and defaults again. An intervening administrator change could persist permission 32 before detection; failed HTTP responses and partial imports also cannot be safely rolled back. Post-write checks are not a security boundary.

`profile_seerr.link_profiles(..., apply=True)` now **refuses before POST** whenever a managed Jellyfin user is missing from Seerr, even when `MEDIA_EXPERIENCE_DISPOSABLE=1` and global defaults are zero. Existing linked accounts remain read-only; nonzero grants are flagged for operator review, never silently revoked or accepted as a new authorization. Replays, partial existing accounts and cross-user grants are covered by negative tests. The real Seerr integration smoke expecting automatic import must be redesigned; this is intentionally a breaking safety gate, not a validated native import flow.

Manual remediation: a trusted administrator must provision missing accounts and independently verify each account's Jellyfin ID and zero permissions before enabling any subsequent workflow. Do not assume a global default setting or an import response proves zero-rights creation. Any future automated implementation needs a verified upstream atomic API contract plus native race/partial-failure testing before the fail-closed gate can be removed. No live Seerr, HAOS or client operations were performed.

## Candidate avoiding the import endpoint (UNWIRED; not yet safe for deployment)

Seerr's public API describes POST /user accepting a permissions: 0
field, and a current-user POST
/user/:userId/settings/linked-accounts/jellyfin/quickconnect endpoint.
This suggests creating a separate local Seerr account with an explicit
zero-rights value in the creation request, then linking it to an
already-verified, nonadmin Jellyfin identity with Quick Connect. Unlike
/user/import-from-jellyfin, the intended rights would not depend on the
global import default. References:

- https://docs.seerr.dev/api/create-new-user/
- https://docs.seerr.dev/api/link-jellyfin-emby-account-with-quick-connect/

**Important limitations:** Public API documentation is not proof that the
pinned Seerr 3.5.2 implementation applies permissions=0 atomically,
without changing it on link, that it accepts a server-issued Quick Connect
secret through this route, or that a temporary local user session can
link the target Jellyfin account. An implementation ignoring the explicit
permission value could still create a privileged record under a changed
global default. An interrupted flow may leave a local-only account.
These failure cases are release blockers, not auto-remediable errors.

experience/seerr_local_link_candidate.py is a pure, unused offline
candidate exercising a fail-closed local-create/owner-bound Quick Connect
sequence. It never imports from Jellyfin; uses deterministic synthetic
@example.invalid email and an in-memory random password; refuses
pre-existing unlinked/replayed accounts rather than blindly adopting
them; verifies zero rights independently on creation and again after
link; asserts the local actor's session identity and logout. Adversarial
tests check mismatched users, privileges, failed links, orphan retries,
and settings. No production path imports it. The existing real_seerr.py
still requires independent pre-provisioning and the browser remains 503.

Before implementing any actual native write path, inspect/reproduce the
exact pinned v3.5.2 source and test the explicit zero-rights creation
semantics, current-user account-link authorization, logout/session
revocation, changes to defaults during create/link, duplicate partial
records, crash/restart, and privilege consistency through two real users
in an isolated fixture. A post-create permission check alone is not a
sufficient security guarantee.
