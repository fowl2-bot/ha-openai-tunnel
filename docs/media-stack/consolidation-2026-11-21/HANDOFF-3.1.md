# 3.1 — Identity & Experience handoff

Branch work/media-3.1-identity; isolated worktree
/data/workspace/haos-media-3.1-experience.
Combines old 2.1 experience + 2.2 household profiles.
3.0 reviews/integrates changes; 3.1 owns no live releases.

Canonical identity: actual validated NON-ADMIN Jellyfin user ID.
Never use a shared Jellyfin Viewer, HA display name or browser-supplied
userId to infer identity. Trusted Supervisor HA subject ->
creator-owned private profile key -> explicitly linked Jellyfin ID.
Native Quick Connect TV/iOS devices must use that same real ID
after user-controlled linkage, while unlinked Web identities remain
separate. Web user self-unlink is CSRF-protected, origin-checked,
owner-bound and non-replayable. Reject foreign selectors in paths
and queries. POST /Sessions/Logout must revoke ONLY broker Web
session, not phone/TV native tokens; consider broker restart fallback.

Validate with genuine Jellyfin 12.4: two people, independent watch
history and favourites, cross-client playback progress, session
expiry, web link/unlink, native token survival and failed provider
calls. HA Web broker must avoid token leaks and impersonation.
Revisit Jellyfin policy/identity lifecycle after native validation.

Jellyfin Enhanced and Reco+: own source-level recommendation/
Seerr integration and per-user API contracts. Coordinate compiled
artifact install with 3.0. JE must retain server JSON, no Web
scripts or embedded browser assets. Reco+ candidate native DLL
has been compiled twice reproducibly but lacks real Jellyfin
load/restart/two-user validation. Do not enable it in manifest
unilaterally. Current owner-approved Seerr household role is exactly
REQUEST(32) | AUTO_APPROVE(128) | MANAGE_REQUESTS(16) = 176; no ADMIN or
MANAGE_USERS for members. newPlexLogin=false to prevent uncontrolled guest
enrolment; no browser-selected requesters or leaking global key.
See docs/media-stack/SEERR-HOUSEHOLD-PERMISSIONS.md.
Prior 2.1 helpers for Seerr bridge are disposable-only; do not
silently promote to production.

Starting code:
media_stack/sso/experience/{je_seerr.py,profile_seerr.py,real_seerr.py}
media_stack/sso/experience/{ci_real_api.py,ci_reco_native.py}
media_stack/sso/experience/{docker-jellyfin.sh,docker-recoplus.sh}
media_stack/sso/profiles-docker-smoke.sh
media_stack/sso/web-sso-docker-smoke.sh
docs/media-stack/parallel-2026-11-19/server-only-package-contract.md
docs/media-stack/parallel-2026-11-19/workers/{experience,profiles}/

Obtain legacy 2.1/2.2 FINAL handoffs and verify their exact SHAs.
Use a separate branch/mailbox; 3.0 owns full runtime fixture and
reviewed integration, and no live HAOS, main/release, devices,
user data or remote origin may be changed without approval.
