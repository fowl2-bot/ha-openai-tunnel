# ISSUE-171: stock Jellyfin Web profile-management menu entry

2026-11-25. Source implementation and localhost broker HTTP
tests only; not a released or live HAOS change.

## Goal and prior art

Expose the existing trusted HA broker Add Profile / Web profile
management page in Jellyfin Web standard desktop navigation and
mobile drawer, without patching minified Jellyfin Web 12.4 assets,
exposing native Jellyfin bearer tokens or installing Bonfire.

Pinned Jellyfin12.4 offline native distribution confirms:

- main.jellyfin.bundle.js calls fetch("config.json", {cache:"no-store"})
  to load stock Web config.
- Stock config.json has "menuLinks": [] along with other themes,
  plugins, servers and settings.
- Cached 78701.1ce14a0baef5b694066c.chunk.js consumes
  menuLinks entries with name,url,icon on desktop/mobile.
  The item opens in a NEW TAB with rel=noopener noreferrer.

## Implemented only in the source worktree

Exact nginx location = /jellyfin/web/config.json overrides stock
config fetch only through HA ingress, checking trusted Supervisor
system-admin group, HA user ID, and canonical ingress path; GET only,
no query. It forwards only trusted ingress/user headers through
the private broker UNIX socket and strips browser cookies/auth.
Other API paths retain their existing auth_request gate. Native
Jellyfin :8096 continues to serve its unmodified stock config.json.

Broker /web-config enforces ingress syntax and nonempty trusted
HA subject. It reads ONLY the fixed local Jellyfin Web asset
/web/config.json using the existing loopback Jellyfin HTTP helper,
with no native user token, arbitrary URL or network proxying. It
preserves all native stock JSON config fields, copies existing
menuLinks and appends one entry with name "Profiles & devices",
icon "people", and URL composed of the validated ingress path
plus /jellyfin/pair. Duplicate identical URLs are not added.
Invalid ingress, malformed config or native fetch failure is a
no-store error.

Response headers: Cache-Control: no-store, Referrer-Policy:
no-referrer, X-Content-Type-Options: nosniff, correct JSON body
length. No native Jellyfin bearer, HA user ID, device token or
browser Cookie is serialized into the added entry. The absolute
link necessarily contains the same opaque HA ingress slug already
in the browser URL; that is NOT a native Jellyfin bearer.
No selected profile UID or playback permission appears in the link.

The existing /jellyfin/pair uses creator-bound trusted HA identity,
one-use CSRF, durable profile creation/recovery and explicit Web
profile linking. GET does not mutate identities and no new browser
native-token path or session issuance is added.

## Verification

New test_jellyfin_web_menu_config.py: six focused tests, including
real localhost ThreadingHTTPServer broker GET /web-config against
completely mocked stock native config. Validates native config
preservation and no mutation, URL uniqueness, canonical ingress
path from both normal /jellyfin/web/index.html and future
/_profile_route/g1/web/index.html, malformed ingress/foreign
identity, no-store/nosniff JSON response and native fetch error.
Source-level nginx test requires exact location and gate/header
containment. Full host regression runs all tests.

## Limits / STOP-SHIP

- Menu appears only after Jellyfin Web is loaded; this is NOT a
  full-screen Netflix Who's watching? startup picker.
- Stock Jellyfin menu opens NEW TAB, not an inline overlay.
  HA iOS WebView/iframe/Tizen focus and browser reload after
  profile selection are untested.
- /pair remains a basic profile/device form; native linked
  Jellyfin clients via Bonfire are not integrated.
- Experimental generation-scoped _profile_route is not wired
  into production nginx. The absolute management link works
  independent of prefix but the scoped config URL itself is
  not intercepted here.
- Real authenticated HLS/WebSocket, stale browser/session cutoff,
  Bonfire enabled-mode linking and ISSUE-14 genuine two-user
  Seerr rights/CSRF/logout remain STOP-SHIP. /seerr/* HTTP503.
