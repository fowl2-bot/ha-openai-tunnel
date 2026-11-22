# Historical ISSUE-21 — no per-user zero-rights creation override

**SUPERSEDED AS A RELEASE REQUIREMENT, 2026-11-23.**

The exact Seerr v3.5.2 source confirmed that POST /user and Jellyfin
import assign the mutable global defaultPermissions, ignoring an explicit
permissions=0 field. Earlier proposals for zero-rights onboarding with
a global-default check, post-write verification or caller-supplied
permissions=0 were rejected: the writes are not atomic with the read.

The household owner has now approved *standard Seerr* permissions:
REQUEST + AUTO_APPROVE + MANAGE_REQUESTS (mask 176), with ADMIN and
MANAGE_USERS separate. The custom six-site patch has been retired.
See docs/media-stack/SEERR-HOUSEHOLD-PERMISSIONS.md.

**Still prohibited:** unauthenticated or automatic Jellyfin/Seerr enrolment,
which could give unknown guests the household management role; sharing the
Seerr global key or administrator session with household users.
Trusted enrolment and per-user session isolation require native acceptance.
Browser /seerr/* remains HTTP 503.
