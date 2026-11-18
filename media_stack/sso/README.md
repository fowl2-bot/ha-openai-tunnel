# Servarr ingress-only SSO proof (CI-only, 2026-11-17)

**Not exposed in the released HAOS app.** The normal `mediaImage` retains its
existing native login and port configuration. `ssoPrototypeImage` is an
additional disposable Docker image exercised exclusively in CI, not published.

## Authentication flow

Home Assistant browser session -> Supervisor ingress -> nginx on `:8099`
(verify network peer `172.30.32.2` + HA `X-Remote-User-Id` and
`X-Remote-User-Groups: system-admin`) -> each native Servarr UI on
**loopback-only** loopback-only ports (`8990`, `7879`, `9697`) using native `External` authentication.

The existing HA dashboard runs on loopback `:8100` behind the same nginx ingress
proxy. The Sonarr/Radarr/Prowlarr links are relative (`sonarr/`, `radarr/`, `prowlarr/`) inside HA ingress, so the browser
remains on Home Assistant's origin, its session stays with HA, and no tickets,
extra passwords, external DNS or cookies scoped across ports are needed.

The three native APIs remain available at host `:8989`, `:7878`, `:9696` but only for paths beginning
`/api/` or `/signalr/` **and** with a supplied API key. Each native service checks the
key; the public proxy never forwards HA identity headers. Other paths return
403. The raw unauthenticated UI at `:8990` binds only to container loopback
and should be unreachable even by another app on the Home Assistant Docker
bridge network.

The proxy rewrites each Servarr client bootstrap's `urlBase` and `apiRoot`, its
static asset URLs, redirects, and image URLs to the dynamic HA ingress prefix.
The approach is adapted from the MIT-licensed HA ingress implementation in
[halali/ha-apps](https://github.com/halali/ha-apps/tree/main/sonarr), modified
to enforce administrator identity at ingress and prevent native UI bypass.

## Validation requirements and limitations

- CI must verify actual all three Servarr HTML interfaces, `/initialize.json` responses and APIs, plus both
  negative HA-identity and Docker-network bypass cases. Only real tests passing
  should justify enabling this on a test HAOS install.
- Full Safari navigation, websocket/SignalR handshake, CSRF protections,
  browser cookies, absolute redirects, requests from external domains, API
  clients using query-string keys and HA session invalidation still require
  test coverage. Requests coming from ingress are reauthorized by Supervisor
  on every navigation and websocket handshake, rather than relying on our own
  session cookie.
- This is deliberately *not* a general reverse proxy/SAML/OIDC implementation.
  Seerr has an unconfigurable Next.js base path, and Jellyfin has native players
  with different authentication requirements. Each service needs its own
  capability and bypass tests before replacing native logins.
- API credentials remain independent of HA sessions. The default published
  image does not change the original app's authorization or network bindings.

## Expanded isolated native UI scope

The same CI-only image now also wraps **qBittorrent**. Its native WebUI moves
from :8080 to **127.0.0.1:8081**, with localhost-only authorization bypass so
HA-admin requests can render the UI through ingress without credentials. All
ordinary inbound traffic to :8080 returns 403; this experiment cannot be
released without preserving a separately authenticated native WebUI API for
external download clients. The original `mediaImage` continues to expose the
native Forms login on :8080 and is unaffected.

**Seerr** has an experimental ingress route with the upstream-documented
unsupported Next.js base-path rewrites. A separate root-owned Unix-socket
broker exchanges the stored Jellyfin administrator password with Seerr's
native Jellyfin login endpoint, then returns only the resulting HttpOnly
Seerr session cookie, scoped to the HA ingress path. The browser never
receives the Jellyfin password. It is reachable by nginx's `proxy` group,
not the other services. This maps HA administrators to the common Seerr
administrator identity and needs a *real* end-to-end initial-provisioning
smoke test before claiming Seerr SSO works.

The remaining Jellyfin Web client stores native access tokens in browser
storage. A legitimate session handoff will need to follow Jellyfin's normal
client credential format and not expose the stored administrator password.
This prototype has **not** implemented that handoff or per-user identity
mapping. Do not infer six-app SSO from passing the three Servarr tests.

## Jellyfin Web (experimental, not yet an identity-provider integration)

Jellyfin's native TV/mobile clients still require their normal Jellyfin
credentials and can connect to the original :8096 port. For the embedded HA
browser, an ingress-only Unix-socket broker exchanges the *existing* stored
Jellyfin administrator password for a native Jellyfin Web token via the
Jellyfin `Users/AuthenticateByName` API. The broker returns only the normal
user access token to HA's already-authenticated administrator browser. Its
short bootstrap page stores that native credential in Jellyfin Web's standard
`jellyfin_credentials` localStorage format, then opens the Jellyfin UI under
`/jellyfin/web/`. No password is sent to the browser; the Jellyfin backend
continues its normal authentication for every media request.

Caveat: HAOS ingress puts all panels on the same *Home Assistant origin*, so
Jellyfin's browser bearer token is stored in that origin's localStorage. A
malicious HA custom panel/integration sharing the origin could access it.
This is one reason the current code remains **unpublished and experimental**;
for an eventual hardened release we should prefer a dedicated per-service
origin with a short-lived audience-bound handoff, especially for Jellyfin.

## Test matrix / release gate

`smoke-test.sh` first proves raw ports cannot bypass HA ingress and a non-admin
HA identity cannot open any privileged UI. It then runs the actual one-shot
six-app provisioning on throwaway Docker state and checks the Jellyfin session
token response and Seerr session cookie without logging secrets. Only if that
passes should we attempt Playwright/WebKit checks of frontend navigation,
logout, CSRF, resource paths and websocket SignalR before enabling this mode
in the HAOS manifest. No migration path for existing accounts is claimed yet.

### Servarr SPA API authentication

Sonarr/Radarr/Prowlarr's `External` UI mode authenticates HTML requests but
**does not remove API-key checks**. The native SPA includes its API key in
`initialize.json` and submits it in `X-Api-Key` on API calls. The trusted
HA-ingress proxy must preserve that header (only after Supervisor validates
its administrator session); stripping it makes UI translations and settings
fail to load. The direct published API ports continue to require valid keys,
and tests explicitly reject missing/invalid ones. No API key is placed into
our dashboard, ingress URL or browser-launch links.

## Persistent dashboard navigation

The HAOS sidebar entry is a single `ha-panel-app` iframe. Home Assistant's
`navigate()` emits a `location-changed` event even when an already-selected
sidebar item is clicked, but the app panel itself only reloads its iframe when
switching app slugs. For the SSO preview, the dashboard now stays mounted as a
small **outer shell**, with a second iframe containing the active native UI.
The shell listens only to the same-origin HA parent's supported
`location-changed` event; a reselect of the same HA panel route clears the
child iframe and returns to the dashboard. An explicit **Dashboard** button is
provided if the client doesn't emit the navigation event. A CSP nonce permits
just this inline controller; its iframe is restricted to same-origin requests.
The stable Media Stack image retains its original direct links and CSP.

The iOS WebKit smoke now uses a disposable two-frame HA panel emulator that
checks every native UI opens inside the shell without changing the top-level
HA route, and that each reselect returns to the dashboard. It also checks the
native child frame is removed to stop playback and websocket activity.

## Native Jellyfin device sign-in

Jellyfin-native phone and TV players cannot use Home Assistant's web ingress
session. Instead, the preview provisions a separate **Media Stack Viewer**
account (non-administrator) after initial library wiring. Only its opaque
Jellyfin user ID is retained in root-owned private state; its generated strong
password is never displayed or required on a device. The restricted local
Jellyfin sign-in broker exposes an HA-admin-only pairing form via ingress.
Entering the device's six-digit Jellyfin Quick Connect code causes the broker
to use its root-owned admin secret *server-side* to authorize that Quick Connect
request for the managed viewer ID, not the administrator ID. CSRF tokens are
short-lived, single-use, and bound to the verified HA user identity; the form
requires a same-origin POST. Rate limiting/expiration are enforced by Jellyfin
for the Quick Connect request. The browser sees no Jellyfin credential.

Native playback needs Jellyfin's authenticated TCP 8096 endpoint; it remains
unpublished by default in the SSO preview. Enable it in HAOS Network settings
for a reachable LAN/Tailscale hostname. HA ingress does not substitute for a
stable server origin on TVs. The provider's native clients keep separate
sessions and can be individually revoked in Jellyfin's Devices UI.
