# Historical proposal — Seerr zero-rights source patch (RETIRED)

**SUPERSEDED on 2026-11-23 by explicit household-owner decision.**

The proposed six-site Seerr v3.5.2 patch forcing newly created users to
permissions=0 is no longer needed for trusted household media requests.
The patch, its verifier and its tests were removed from the active 3.1
branch. The original source changes and peer ISSUE-62 static review remain
accessible through Git history (the proposal at commit 238818d, the
independent 3.0 review at f6f625b).

Current policy: docs/media-stack/SEERR-HOUSEHOLD-PERMISSIONS.md.

This is **not** authorization to expose shared Seerr admin cookies or to
enable browser access. Per-user SSO, controlled enrolment, native testing,
and HA/nginx security acceptance remain STOP-SHIP.
