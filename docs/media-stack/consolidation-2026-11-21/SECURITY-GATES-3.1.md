# Media Stack 3.1 — current security gates (2026-11-23)

## Approved household rights policy

Seerr is a dedicated trusted-household request service, **not** a
general-purpose user/guest Seerr instance. All enrolled nonowner members
receive REQUEST (32), AUTO_APPROVE (128), and MANAGE_REQUESTS (16):
**exact permission mask 176**. ADMIN (2) and MANAGE_USERS (8) are reserved
for the owner/admin role, not household members. Default permissions are
176; newPlexLogin is false to block unknown Jellyfin users from inheriting
household-wide request management.

The zero-rights source patch, defaultPermissions=0 requirement, and
related custom-build requirement are RETIRED. Source review ISSUE-62 is
historical, not a new blocker. Full decision:
docs/media-stack/SEERR-HOUSEHOLD-PERMISSIONS.md.

## Still unresolved — STOP-SHIP

1. **Controlled household enrolment:** Establish exactly one existing Seerr
   account per owner-approved nonadmin Jellyfin identity; reject unrelated,
   duplicated, mislinked and previously privileged accounts. Never silently
   auto-create/import arbitrary Jellyfin accounts with broad request rights.
   The read-only roster/Quick Connect checks are still UNWIRED.
2. **Admin/user-management separation:** Native Seerr 3.5.2 acceptance must
   confirm mask 176 autoapproves ordinary requests and permits management
   of all household requests while refusing settings, user management and
   admin privileges. Exact source flag values and runtime API behavior need
   pinned-version proof.
3. **Per-user SSO:** Independent distinct HA owner → Jellyfin GUID → Seerr
   user ID → native Seerr cookie, no shared admin credential, no browser
   client-selected principal or global API key. Every browser request needs
   HA/nginx-side authentication and Seerr session binding.
4. **Session failure/CSRF:** Verify real Quick Connect, browser reload/logout,
   cookie rotation, late-failure upstream session invalidation, revocation,
   CSRF, forged/cross-user/replayed cookies, path normalization and restart.
5. **Feature and device acceptance:** Actual two-user native Jellyfin/Seerr/
   nginx and WebKit/iOS/TV acceptance remains incomplete. No live HAOS,
   native builds, GitHub/Actions or unapproved Docker/WSL testing.

Existing HA ingress currently **returns HTTP 503 for /seerr/**, including
stale cookies. This must not be changed before independent security
review and actual native test evidence. The previous ISSUE-36 cross-user
admin-session leak remains the primary production security blocker.

## Offline evidence

The 3.1 branch includes host-only identity, roster, Quick Connect,
session/revocation and nginx fail-closed tests. Passing synthetic tests
is not a Seerr 3.5.2 native or release acceptance.
