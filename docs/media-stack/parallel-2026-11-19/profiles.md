# Stream: household profiles and least-privilege native Quick Connect

**Branch:** `work/media-profiles` · **Worktree:** `/data/workspace/haos-media-profiles` · **Owner:** this stream only

## Baseline

PR #51 built root-owned `media_stack/sso/jellyfin-viewer.py` and `jellyfin-login.py`, creates a managed non-admin `Media Stack Viewer`, uses local admin credentials server-side and native Quick Connect. Docker smoke actually redeems a native Jellyfin session and asserts `IsAdministrator == false`. Current one shared profile merges history/preferences on all TVs and phones. HA browser SSO still injects an administrator Jellyfin token into Home Assistant's **shared-origin** browser storage; not a production isolation boundary.

## Goal

Provide **separate household playback profiles** (watch history, ratings, resume, favourites and recommendations) with simple HA-secured device enrollment. Never create/manage Jellyfin admins for household devices. Keep default shared Viewer for backwards compatibility without silently changing existing users.

## First deliverables

1. Inspect native Jellyfin 12.4 auth/user APIs, Jellyfin user management policies, official Quick Connect constraints and current identity provenance of Supervisor's `X-Remote-User-Id`. The current paired user is selected by broker, not by a TV's credential.
2. Add idempotent root-owned mapping from HA identity to a managed Jellyfin user **or** an explicit account selection scheme; design for multiple viewers, same HA admin pairing for children's devices, non-admin HA user who may not have access to admin-only HA dashboard, and controlled name collisions. Document tradeoffs before UI.
3. Extend `/jellyfin/pair` with an explicit, safe **which playback profile** action (never expose secret/password), bound to CSRF token, HA caller, expiration, pending Quick Connect code. Confirm Jellyfin 12 Quick Connect `userId` is actually honoured. Never pair a TV to administrator.
4. Prove: two different devices redeem to two distinct non-admin users; history/progress isolated; unknown or disabled account fails; cross-user CSRF replay and mismatched identity rejected; root-owned persisted IDs protected against symlink/partial write, race and version migration.
5. Preserve API-layer authorization and reject malicious origin, no Supervisor peer, non-admin HA identity where disallowed, duplicate/unmanaged names, missing config, bad/expired codes and replay.
6. Investigate safer Jellyfin Web login: browser token scoped to HA origin is currently *admin*; avoid treating per-device profiles as sufficient if this still leaks. Document an eventual per-user origin-bound alternative and tests, but don't silently introduce an insecure shortcut.

## Files / safety

Exclusive main ownership `media_stack/sso/jellyfin-viewer.py`, `jellyfin-login.py`, `jellyfin-ingress.conf`, related unit tests and pairing-specific fixtures; coordinate modifications to `media_stack/configure.py`/`flake.nix` through plugin-runtime. No real HA/Jellyfin account writes. Commit/push after isolated tests and Docker CI with negative cases. For production, require verified account policy; never trust a browser-supplied userId. Produce a draft PR plus status file.
