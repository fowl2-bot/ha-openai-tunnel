# ISSUE-62 — independent Seerr 3.5.2 zero-rights source/compatibility review

**HISTORICAL / SUPERSEDED 2026-11-23:** The owner subsequently approved
standard unmodified Seerr v3.5.2 for a dedicated trusted household with
exact member mask 176, not the source-patched zero-rights design. 3.1 removed
the proposal at `5dc43e1`; this static review documents past reasoning,
**not an active custom-build gate**. Current policy is in `RELEASE-GATES.md`
and 3.1 `docs/media-stack/SEERR-HOUSEHOLD-PERMISSIONS.md`.

22 November 2026 AEDT. **Source-only conditional design assessment; NOT a
build, native Seerr acceptance, SSO approval or release approval.** Reviewer's
role `media-stack-3.0-release`. Specialist implementation stays owned by
`media-stack-3.1-identity` with Seerr browser ingress **HTTP 503**.

## Exact target and independently reproducible evidence

- Inspected 3.1 **original submitted** local DawnHA Git commit
  `238818dd9257de14790e5215719e96b884876e07` on read-only branch
  `work/media-3.1-identity`, source-only proposal
  `media_stack/sso/experience/patches/seerr-3.5.2-zero-rights-new-users.patch`.
  At review time, 3.1 had progressed to `934b7cb62a18f1dce867e4bddaae7ed7b2fc62b4`;
  the patch file and source verifier were **unchanged** between these commits.
  No 3.1 Git worktree file was modified.
- Patch byte SHA256: `0fe26af99c7418a9cc2cc5e8ffb3de9a81e86a65c556d79af0d113f91d26e273`.
  Verified with read-only `git show TARGET:PATH` and static six-hunk count.
  Original 3.1 independently reports upstream Seerr v3.5.2 source tarball
  SHA256 `d4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12`.
  **The complete source tarball was not retained in accessible DawnHA local
  paths for this review; I could not independently replay full pinned-source
  archive SHA, byte-for-byte apply or check all upstream call sites.** No
  GitHub account, API, codeload, CI or external fetch was attempted.
- `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -q
  test_seerr_zero_rights_patch` run in peer's experience directory: **5/5
  PASS** without writing the peer worktree. Rhizome `agent_session.py test`
  retained command, return code **0** and stderr SHA.
- A second corrected, independent read-only `git show TARGET:patch` test
  confirmed **exactly six** `- permissions: settings.main.defaultPermissions`
  and six `+ permissions: 0` lines in two changed source paths, with **no
  removal of a `Permission.ADMIN` assignment**. Rhizome test return code
  **0**. An earlier one-line check failed due a duplicated count predicate in
  the review command, not a Seerr patch discrepancy; the corrected test
  supersedes it.

## Scope of exactly six changes

| Pinned source path / approximate patch line | Creation flow | Source change |
| --- | --- | --- |
| `server/routes/auth.ts:195` | Plex first-login account | Mutable default → `0` |
| `server/routes/auth.ts:495` | Jellyfin/Emby first-login account | Mutable default → `0` |
| `server/routes/auth.ts:812` | Jellyfin Quick Connect first-login account | Mutable default → `0` |
| `server/routes/user/index.ts:208` | Admin-created local account | Mutable default → `0` |
| `server/routes/user/index.ts:729` | Plex user import | Mutable default → `0` |
| `server/routes/user/index.ts:810` | Jellyfin/Emby user import | Mutable default → `0` |

The patch does not change the two owner-initialization `Permission.ADMIN`
lines. The peer verifier checks those original upstream lines were present,
using a pinned source archive. **This review confirms the patch diff, not the
actual first-owner creation flow or its permission to become ADMIN.**

## Findings and conditions

1. **The security intent is structurally reasonable for the six targeted
   assignments.** Replacing a mutable global default with a literal `0` at
   user object creation removes *that specific* check-then-create race: a
   concurrent global-default change cannot make these assignments grant
   REQUEST or ADMIN. This is only a source-level observation, **not** proof
   of the persisted value, other ORM callbacks, concurrent requests or
   indirect grants. Unit tests don't execute Seerr 3.5.2.
2. **Significant product compatibility change:** All six flows now create
   `NONE` users **even when** Seerr administrator configuration says
   `defaultPermissions=REQUEST` or another value. This affects ordinary
   Plex, Emby, Jellyfin, local accounts and imports, not just HA household
   profiles. The global-default setting/UI becomes misleading for these
   paths; onboarding consumers expecting immediate request rights break.
   **Before integration:** explicitly approve this cross-product policy,
   make the setting/UI/doc contract truthful (or make the hardening
   opt-in/HA-scoped), and require an explicit subsequent owner grant.
3. **Existing users are unchanged.** This is not a migration/revocation
   policy: users already imported under nonzero defaults still retain
   privileges. Add startup inventory/reconciliation and enforce exact
   per-HA ownership/least privilege on every session. Never equate the new
   source patch with a secure existing household database.
4. **Creation coverage is not a complete authority-flow proof.** The
   supplied verifier catches six literal `permissions:
   settings.main.defaultPermissions` references in pinned server TS/TSX and
   applies the patch byte-for-byte; it does not itself audit renamed
   aliases, subsequent `.permissions` assignments, ORM event hooks,
   alternate user API routes, existing-user login, upgrades, role-management
   endpoints or first-owner ADMIN takeover. The pinned tarball and full
   alternate code-path inventory are necessary for independent confidence.
5. **Native proof required:** From an explicitly approved **non-GitHub**
   disposable runner, test all six paths with nonzero default permissions,
   including adversarial concurrent default changes. Immediately read
   persisted user permissions and deny privileged endpoints (request,
   settings, import, user management); test retries, duplicates, aborts,
   restart, existing-user rights, first-owner bootstrap, and grant/revoke.
   Verify source archive SHA, reviewed patch bytes, built image provenance
   and package contents. Do not use an unsafe production creation fallback.
6. **SSO is separate.** A constant zero on creation does not bind Seerr's
   cookie to an HA principal, prevent cross-account reuse, revoke sessions,
   stop CSRF or normalize nginx proxy paths. 3.1's later separate commit
   `934b7cb` rechecks the HA/Jellyfin owner after Quick Connect but may have
   issued a backend cookie before discovering a changed owner; native
   invalidation/logout is still a gate. Browser `/seerr/*` must remain 503.

## Disposition

**Source-only design review completed with conditions; not approved for
merge/deploy or activation.** I found no unexpected permissions escalation
*within the six substitutions themselves*. The visible patch deliberately
changes all normal new-user default-rights semantics, and the full source
archive, persisted native behaviors, owner bootstrap, migration and
cross-user sessions remain unverified independently here. 3.1 retains
ISSUE-14 implementation authority; its source proposal remains **UNDEPLOYED**.
An independently authorised safe runner and compatibility policy decision
are prerequisites. Entire six-service preview remains **STOP-SHIP**.
