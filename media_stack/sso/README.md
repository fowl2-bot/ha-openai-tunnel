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

**Seerr browser ingress is disabled (503)**. Independent ISSUE-36 review
confirmed the old broker signed *every* HA administrator into the same
privileged Seerr account. Both `/seerr/sso` and the whole `/seerr/` subtree
are now blocked after Supervisor admin/ingress checks; blocking only SSO
would leave old `connect.sid` cookies usable. The Unix-socket broker also
refuses login without touching Jellyfin credentials or Seerr. Seerr's
independently authenticated non-browser API is not altered. The former
Next.js URL rewriting and admin cookie exchange are retained only in Git
history, not the executable preview. A per-HA, least-privileged session
contract and native two-user test are release blockers; do not re-enable the
old admin bridge or treat 503 as a complete SSO implementation.

The remaining Jellyfin Web client stores native access tokens in browser
storage. A legitimate session handoff will need to follow Jellyfin's normal
client credential format and not expose the stored administrator password.
This prototype has **not** implemented that handoff or per-user identity
mapping. Do not infer six-app SSO from passing the three Servarr tests.

## Jellyfin Web (experimental, HA identity-bound without browser bearer)

Jellyfin's native TV/mobile apps continue to use their separately authenticated
port and Quick Connect; HA Web uses a root-owned, *different* session broker.

- Supervisor's verified `X-Remote-User-Id` is bound to a private, versioned
  non-administrator Jellyfin identity (`jellyfin.web-users.json`) created only
  on first Web launch. There is **one Web playback account per HA identity**,
  independent of native household profiles. Managed names are derived from
  hashes of HA IDs, not browser-supplied account names. Existing users are
  never silently adopted or privileged. Admin/disabled/renamed accounts fail closed.
- The broker obtains native user sessions using Jellyfin Quick Connect:
  server-side admin authorization specifies the **non-admin Web user ID**;
  server-side redemption verifies it, then caches the real bearer in root-only
  process memory. No password or Jellyfin bearer is ever persisted in the
  browser or account mapping. A legacy-admin `jellyfin_credentials` entry
  is purged when the new HA login bootstrap runs.
- Jellyfin Web's localStorage holds only the constant **non-secret** placeholder
  `ha-managed-jellyfin-session-v1`, allowing it to use upstream's normal
  credential format. Every Jellyfin browser API request passes through nginx's
  **internal** `auth_request` check; the broker verifies the current HA
  identity and returns its non-admin Jellyfin bearer to nginx alone. The proxy
  overwrites incoming auth headers, strips query auth parameters and blocks
  native login endpoints. Mutating requests require matching HA Origin.
  The real token **never leaves server-side nginx/broker/Jellyfin**.
- HA ingress's trusted peer, authenticated HA identity, and administrator group
  checks remain intact. No non-admin HA access is granted by this change; the
  installed HA dashboard remains administrator-only. Server-side Jellyfin
  sessions are cached for at most one hour and account policy is rechecked
  every 30 seconds; browser clients can re-open the SSO bootstrap when expired.
- **Opt-in Web/native identity continuity:** the HA-admin `/jellyfin/pair`
  form includes a self-only link for a household profile whose root-owned
  `created_by` is the currently verified HA ID. The private versioned
  `jellyfin.web-links.json` maps that HA ID to its own opaque managed profile
  key, not an arbitrary Jellyfin ID. A user cannot claim a different HA
  user's household profile; the shared Viewer is never offered as a personal
  Web identity. Linking invalidates the previous browser backend session and
  re-opening `/jellyfin/sso` signs in as the **same** non-admin Jellyfin user
  selected for native Quick Connect devices. Watch history, playback resume,
  favourites and recommendation inputs now follow that user ID. Existing
  Web-only Jellyfin history is **not** merged automatically, and non-admin HA
  users still lack access to the administrator-only ingress.
- **Web account unlink and revocation (2.2):** an HA user who owns an
  explicitly linked profile can disconnect it through a separate one-use,
  purpose-bound, same-origin CSRF form. The broker logs out **only** its active
  Web token with Jellyfin `POST /Sessions/Logout` (expected HTTP 204), then
  atomically removes the `ha_id -> opaque profile_key` mapping. Native
  TV/phone Quick Connect tokens, Jellyfin account and watched/resume/favourite
  records are unchanged. The next HA Web sign-in returns to the preserved
  Web-only account (if one existed), never silently migrates watch history.
  Relinking or renewing a Web sign-in revokes its prior Web token too. If
  Jellyfin logout fails, the HA proxy discards the in-memory session and
  refuses to switch/unlink the persisted identity until a safe retry.
  Session expiry or policy failure similarly revokes and fails closed.
  This uses Jellyfin's documented logout endpoint:
  https://skmtc.dev/jellyfin/apis/jellyfin-api/docs/Sessions/Logout/post
- **Caller-supplied user selectors:** nginx forwards the original URI into
  its private broker `auth_request`, which rejects `/Users/<other user ID>`
  and `UserId`/`UserIds` query values that differ from the HA-verified playback
  account. It cannot override the `ha_id` or provide a raw Jellyfin ID to
  the linking form. Jellyfin still enforces its own API authorization for
  request bodies and other routes. The check protects the HA Web proxy,
  **not** the separate native API address.
- **Revocation after broker restart:** transient Web bearer values were not
  persisted (by design). If the broker restarts before logout, it cannot
  individually revoke the abandoned token by value. It no longer serves
  that token to HA browsers, but a Jellyfin administrator should revoke
  historical Web devices if a stronger server-side revocation is needed.
  This is not a blanket logout of all native household devices.
- **Shared-origin caveat:** another malicious HA-origin script can still make
  same-origin requests *as the currently signed-in HA user*. This design avoids
  exposing a reusable privileged/Jellyfin bearer but is **not** script isolation.
  A separate Jellyfin service origin remains preferable if untrusted scripts
  need to coexist with Web SSO. Native Jellyfin 8096 remains independently
  authenticated; the same-origin Web proxy cannot mint a native token for it.
- Previously issued administrator tokens from older preview releases are **not
  automatically revoked server-side**. On upgrading an existing preview,
  restart the browser SSO and revoke historical `HA Browser` sessions
  from Jellyfin's Devices UI to invalidate previously exposed admin tokens.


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
