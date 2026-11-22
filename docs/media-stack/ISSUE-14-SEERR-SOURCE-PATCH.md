# ISSUE-14 — Source-only Seerr zero-rights creation patch (UNDEPLOYED)

**State:** reviewable proposal, not production or native acceptance. No service,
Docker container, HAOS app, home-user record, or browser route was changed.

## Pinned source and the flaw

Official Seerr v3.5.2 source archive:
https://codeload.github.com/seerr-team/seerr/tar.gz/refs/tags/v3.5.2

Measured SHA-256:
d4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12

The six ordinary user-creation flows in server/routes/auth.ts and
server/routes/user/index.ts assign permissions from the mutable
settings.main.defaultPermissions value. Neither local account creation nor
Jellyfin import has an atomic per-user zero-rights override. Reading global
defaults before a POST cannot prevent an intervening grant; a response
validation happens too late to prevent transient access.

## Proposed source-only change

media_stack/sso/experience/patches/seerr-3.5.2-zero-rights-new-users.patch
replaces exactly six non-owner creation assignments with permissions: 0:

- Auth first login: Plex, Jellyfin/Emby, Jellyfin Quick Connect
- Admin create/import: local user, Plex import, Jellyfin/Emby import

Both permissions: Permission.ADMIN assignments for the initial owner bootstrap
in auth.ts remain untouched. Existing users, explicit admin rights changes,
request/revoke paths and Jellyfin linked-account Quick Connect are unchanged.

This deliberately changes default-rights semantics for *all* new Seerr users
via these routes, including Plex/Emby users, not just Media Stack. Compatibility
and security review are mandatory; the verifier checks every occurrence of
the mutable-default assignment in pinned server TypeScript, but cannot claim
to audit every possible future account-creation route.

## Reproducible offline source attestation

Using a previously obtained operator-provided copy of the pinned source archive (no GitHub account/API workflow), run:

    PYTHONDONTWRITEBYTECODE=1 python3 \
      media_stack/sso/experience/verify_seerr_zero_rights_patch.py \
      /path/to/seerr-v3.5.2.tar.gz

The verifier requires the exact archive SHA-256, scans all server TypeScript
for mutable-default assignments, extracts only two source files into a fresh
temporary directory, runs git apply without fuzz, and compares the resulting
files byte-for-byte against exactly six zero-rights substitutions. Both owner
ADMIN bootstraps are preserved. The source attestation PASSED on 2026-11-22.
This does not imply a compiled image, runtime privilege-race safety,
native Seerr acceptance or browser access.

## Release gates — all OPEN

1. Independent source/security review and explicit acceptance of changing
   default permissions for Plex, Emby and local users.
2. Explicit user approval for a *non-GitHub* isolated native runner and
   any custom image. The user has prohibited GitHub authentication/API,
   origin push, Actions and hosted CI, as well as unapproved heavy DawnHA
   Docker/Nix and CatPlay WSL. No live HAOS is authorised by this patch.
3. Pinned Seerr build and native test: six creation flows persist NONE at
   first insert even when global default permissions change concurrently;
   no transient grants, account duplication or first-login fallback grants.
4. Two real Jellyfin users with distinct Seerr account sessions; Quick
   Connect, logout, revoked rights, restart/abort/orphan/retry and cross-user
   backend access checks.
5. Per-request trusted HA/nginx/Seerr mapping including forged/replayed
   cookies, CSRF, session switching, and path normalization.
6. Independent six-service feature-complete preview and iOS/TV acceptance.

Browser /seerr/* remains HTTP 503; real_seerr.py still refuses to create
missing Seerr accounts. A patched-source proposal is NOT a production fix.
If a custom Seerr image is unacceptable, only an independently approved,
provably exclusive production maintenance window or upstream atomic-rights
contract can provision users without the global-default race. A test-only
exclusive fixture is not production evidence.
## Independent ISSUE-62 review and proposed compatibility boundary

The separate 3.0 reviewer completed read-only ISSUE-62 at owned peer
commit f6f625bdac1edb7b096c02f96b856536560ce6b6. Review memo:
docs/media-stack/consolidation-2026-11-21/ISSUE-62-SEERR-ZERO-RIGHTS-STATIC-REVIEW.md
(on 3.0 worktree). Six substitutions were checked independently;
the design is conditionally reasonable at SOURCE level only, with two
untouched owner ADMIN assignments, but the reviewer did not have the full
pinned upstream archive and did not claim native acceptance.

Proposed compatibility policy for coordinator approval: this patched Seerr
must be a DEDICATED HA-household instance, never general-purpose Seerr.
All new nonowner accounts start NONE even if Seerr's UI claims a different
default. Operator UI/docs must explain defaultPermissions is intentionally
ineffective for six patched paths. REQUEST requires explicit owner grant.

To avoid treating EXISTING users as safe, added an UNWIRED read-only
seerr_dedicated_policy.py preflight with negative tests: requires
newPlexLogin=false, defaultPermissions=0, owner id=1 with ADMIN, full roster,
exact managed Jellyfin ID allowlist, no unexpected Plex/local or duplicate
nonowner users, and NONE or explicitly approved REQUEST only. No writes,
auto imports, repairs or session issuance. Eight offline tests pass.
This is a bounded product policy PROPOSAL, not patch/SSO activation approval.

Outstanding: coordinator/owner decision on dedicated-versus-general Seerr,
truthful UI/operator settings contract, native concurrent rights/race and
existing-user acceptance, owner bootstrap, and multiuser SSO/CSRF/nginx.
No user-approved non-GitHub runner; browser remains HTTP503 and STOP-SHIP.
