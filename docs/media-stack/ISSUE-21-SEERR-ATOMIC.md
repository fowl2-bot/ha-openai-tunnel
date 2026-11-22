# ISSUE-21 — Seerr zero-rights import safety (offline)

Seerr 3.5 `/user/import-from-jellyfin` accepts Jellyfin IDs, but this integration has **no verified atomic per-user `permissions=0` override or transactional compare-and-swap of `defaultPermissions`**. The former implementation read global defaults (0), imported, then checked the response and defaults again. An intervening administrator change could persist permission 32 before detection; failed HTTP responses and partial imports also cannot be safely rolled back. Post-write checks are not a security boundary.

`profile_seerr.link_profiles(..., apply=True)` now **refuses before POST** whenever a managed Jellyfin user is missing from Seerr, even when `MEDIA_EXPERIENCE_DISPOSABLE=1` and global defaults are zero. Existing linked accounts remain read-only; nonzero grants are flagged for operator review, never silently revoked or accepted as a new authorization. Replays, partial existing accounts and cross-user grants are covered by negative tests. The real Seerr integration smoke expecting automatic import must be redesigned; this is intentionally a breaking safety gate, not a validated native import flow.

Manual remediation: a trusted administrator must provision missing accounts and independently verify each account's Jellyfin ID and zero permissions before enabling any subsequent workflow. Do not assume a global default setting or an import response proves zero-rights creation. Any future automated implementation needs a verified upstream atomic API contract plus native race/partial-failure testing before the fail-closed gate can be removed. No live Seerr, HAOS or client operations were performed.

## Source-verified rejection of the local-user workaround (2026-11-22)

**REJECTED.** The Seerr 3.5.2 local-user API does *not* honor a per-user
permissions override on POST /user. Earlier docs/API-schema inference was
unsafe: a supplied permissions:0 field is discarded.

Verified directly against official Seerr tag v3.5.2 archive:

- URL: https://codeload.github.com/seerr-team/seerr/tar.gz/refs/tags/v3.5.2
- Measured SHA-256 of the downloaded source archive:
  d4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12
- server/routes/user/index.ts lines 171–226: POST /user uses
  permissions: settings.main.defaultPermissions, **not req.body.permissions**.
  The creation handler saves the User with that value.
- server/entity/User.ts line 107: database model has default permissions=0;
  this does not help because the route explicitly substitutes current global
  defaults before saving.
- server/routes/user/usersettings.ts lines 538–600: authenticated
  current-user Jellyfin Quick Connect account linking can update the linked
  Jellyfin ID, but never changes permissions; this *linking step alone*
  remains a candidate after independent safe account provisioning.
- server/routes/auth.ts lines 786–810: login for an unmatched Jellyfin
  identity creates a new Seerr user with global default permissions if
  newPlexLogin is enabled; keep it disabled.

The prior unwired seerr_local_link_candidate.py (assuming permissions:0 on
POST /user) and its nine mocked tests were removed as misleading. A
follow-up PUT /user/:id permissions:0 after creation is also insufficient:
there would be a window with default grants. Never re-enable it.

**Potentially safe disposable test-only route:** a genuinely exclusive,
fresh, isolated Seerr fixture with no concurrent administrative writers could
set defaultPermissions=0, create two local test users via POST /user, and
independently verify their persisted zero rights before linking Jellyfin
accounts. This is an *external exclusivity precondition*, NOT a source-proven
atomic per-user API, and must never be offered as live automated onboarding.
A confirmed native fixture and separate independent security review are still
required. In production, pre-provision only under a trusted maintenance
boundary or after an upstream atomic-zero-rights contract is implemented.

The runnable real_seerr.py smoke remains read-only for account creation,
refusing missing zero-rights users. The HA Seerr browser remains HTTP 503.
