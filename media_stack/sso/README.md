# Sonarr ingress-only SSO proof (CI-only, 2026-11-17)

**Not exposed in the released HAOS app.** The normal `mediaImage` retains its
existing native login and port configuration. `ssoPrototypeImage` is an
additional disposable Docker image exercised exclusively in CI, not published.

## Authentication flow

Home Assistant browser session -> Supervisor ingress -> nginx on `:8099`
(verify network peer `172.30.32.2` + HA `X-Remote-User-Id` and
`X-Remote-User-Groups: system-admin`) -> Sonarr's native UI on
**loopback-only** `127.0.0.1:8990` (Sonarr `External` authentication).

The existing HA dashboard runs on loopback `:8100` behind the same nginx ingress
proxy. The Sonarr link is relative (`sonarr/`) inside HA ingress, so the browser
remains on Home Assistant's origin, its session stays with HA, and no tickets,
extra passwords, external DNS or cookies scoped across ports are needed.

The native API remains available at host `:8989` but only for paths beginning
`/api/` or `/signalr/` **and** with a supplied API key. Sonarr itself checks the
key; the public proxy never forwards HA identity headers. Other paths return
403. The raw unauthenticated UI at `:8990` binds only to container loopback
and should be unreachable even by another app on the Home Assistant Docker
bridge network.

The proxy rewrites the Sonarr client bootstrap's `urlBase` and `apiRoot`, its
static asset URLs, redirects, and image URLs to the dynamic HA ingress prefix.
The approach is adapted from the MIT-licensed HA ingress implementation in
[halali/ha-apps](https://github.com/halali/ha-apps/tree/main/sonarr), modified
to enforce administrator identity at ingress and prevent native UI bypass.

## Validation requirements and limitations

- CI must verify actual Sonarr's HTML, `/initialize.json` and API, plus both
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
