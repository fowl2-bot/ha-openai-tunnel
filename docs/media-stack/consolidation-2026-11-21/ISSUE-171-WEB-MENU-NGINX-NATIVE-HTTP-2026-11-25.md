# ISSUE-171: actual nginx-to-private-broker menu route

Date 2026-11-25. TEST ONLY; no HAOS release or real users.

## Test setup

Used devLaptop WSL rootless Podman, fresh --network none
pod (no host ports), and a disposable named volume containing
only the synthetic Unix broker socket. Cached pinned images:
- nginx 1.28:
  docker.io/library/nginx@sha256:0dcc88822d45581e65ae329f8be769762bf628d3b2bb7d2a077d4aa5c98b30e3
- Seerr3.5.2 container used ONLY as Node observing backend:
  sha256:aadee014b40e28cf9aa4928bc9d1183a6eb08f8c44d543cddc9efdcb16549be2
- Jellyfin12.4:
  sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771

Test nginx config extracted the EXACT unmodified
location = /jellyfin/web/config.json block from
media_stack/sso/jellyfin-ingress.conf. It supplied only test
trusted-user/ingress maps and a 404 catch-all. Because the nginx
container runs uid101, test-only paths for its five temp dirs
were placed under writable /tmp instead of /var/cache/nginx.
Real nginx -t syntax verification PASS.

## Real HTTP evidence

The actual nginx-to-UNIX observing broker yielded **14/14 PASS**:
- Valid HA admin, user and ingress: 200; backend receives
  GET /web-config, only trusted ingress and user headers.
  Synthetic browser Cookie, Authorization, X-Emby-Token,
  X-Api-Key, X-Forwarded-User and X-Remote-User-* were
  NOT forwarded to backend.
- Invalid role/user/ingress: 403 (6 checks).
- Both credential-bearing and harmless query strings: 400.
- POST and HEAD: 405.
- Nearby, unscoped and experimental generation-scoped
  config.json URLs: 404.

Also probed the actual fresh, no-user Jellyfin12.4 process in
the same isolated pod. During initial DB migrations,
GET /web/config.json gave 503; after startup it gave
**200 application/json, 1,089 bytes**, with the keys
includeCorsCredentials, multiserver, themes, menuLinks,
servers, plugins, with menuLinks: [].
Thus the fixed anonymous local native config fetch is valid
once Jellyfin is ready.

## Reproducible fixture

Added:
- media_stack/sso/experience/native-web-menu-nginx-observer.sh
- media_stack/sso/experience/native-web-menu-nginx-observer.js

Optional script checks rootless and pinned cached images, extracts
the exact source nginx location, creates a temporary network-none
pod and socket volume, runs the observing Node and nginx containers,
asserts 14 HTTP cases, and cleans up only test-owned assets.
Host CI syntax-checks its shell file.

The whole-script run via the Laptop WSL shell job returned
job_status=lost before output capture. The identical steps were
then run individually, producing the real nginx -t and
14/14 HTTP PASS reported here. The script as a complete
single invocation remains unverified until stable job replay.

Limits: This pod did not exercise HA Supervisor trusted-peer
IP filtering, the actual HA iOS WebView or Jellyfin desktop
menu, new-tab behaviour, production generation-based sessions,
Bonfire linked profiles, authenticated HLS/WebSocket, or Seerr
two-user rights/CSRF/logout. All remain STOP-SHIP.
HAOS unchanged, /seerr/* HTTP503.
