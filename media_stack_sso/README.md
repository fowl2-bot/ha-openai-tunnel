# Media Stack — Home Assistant sign-in preview

**Experimental alternative to Media Stack**, with genuine Home Assistant
administrator sign-in for the media services. Five native browser UIs stay
inside the dashboard; qBittorrent opens in its own HA-authenticated tab to
preserve upstream WebUI compatibility. No user-created password, independent
login prompts or external identity provider are needed.

For testing, install from the same Home Assistant app repository and open its
**Media Stack SSO** panel. This is a separate app, with separate configuration
state and credentials from the regular Media Stack. It uses a separate **0.0.x preview tag** in the existing public GHCR image
repository, so there are no package-visibility setup steps. It uses the shared
`/media/media-stack/` media folder; stop the other Media Stack while testing to
avoid two sets of download/organizer services working against the same files.

The dashboard remains the navigation shell for Jellyfin, Seerr and the
Servarr UIs. qBittorrent launches in a separate browser tab because its
upstream scripts assume the main page is not inside an iframe; it still
requires the verified Home Assistant administrator session. Click
**Media Stack SSO** in the Home Assistant sidebar again to return to the
onboarding dashboard, or use **Dashboard** above an embedded app.
This uses Home Assistant's same-path navigation event rather than depending on
its private sidebar DOM structure; the Dashboard button also works in other
embedded-browser environments.

## Jellyfin-first onboarding

The dashboard is for **setup, device pairing, diagnostics, and recovery**.
Jellyfin is the everyday library and player; other services work in the
background. Seerr remains available for requests/discovery when needed.

To sign in on a phone, TV or native Jellyfin app:

1. Under **Settings → Apps → Media Stack SSO → Network**, enable TCP **8096**
   (unless already mapped). This is the *native Jellyfin server*, with its own
   authentication, not an unauthenticated proxy. Use it only on trusted LAN or
   Tailscale; don't expose plain HTTP to the public internet.
2. In the Jellyfin app, add the server address shown in the Media Stack
   onboarding panel, typically `http://homeassistant.local:8096` or your
   reachable LAN/Tailscale IP with `:8096`.
3. Choose **Quick Connect** on that device, and note its six-digit code.
4. In Home Assistant, open **Media Stack SSO → Pair a phone or TV** and enter
   the code. It will authorize the device as **Media Stack Viewer**, a managed,
   non-administrator playback account. The HA/Jellyfin administrator password
   never goes to the device or the pairing page.

Quick Connect is enabled on the running Jellyfin 12.4.0 instance. Code lifetime
is controlled by Jellyfin (normally 10 minutes); once approved, the device
retains its usual independent Jellyfin login session. Re-pair if a session is
revoked. **This first iteration uses one shared Viewer account**, so all
paired devices share watch history and playback preferences. Future per-person
HA-to-Jellyfin mapping should replace it where separate household profiles
are needed.

Every browser UI is reached *through HA ingress*; direct ports are disabled by
default. Jellyfin's own player APIs remain separately authenticated and can be
published manually on 8096 if needed. Native Sonarr/Radarr/Prowlarr API keys
also remain required for their direct ports. No automatic publishing of a
passwordless LAN/Tailscale UI is provided.

## Current limitations

- Home Assistant **administrators only**, mapped to shared application admin
  identities. Per-HA-user account isolation is not implemented yet.
- The web UIs use dynamic ingress path rewriting; Safari/WebKit compatibility
  is still subject to automated and live checks.
- Jellyfin Web uses an ordinary native browser token stored at the Home
  Assistant origin. This is **not** suitable for a multi-user/untrusted HA
  environment without further origin isolation and token-lifetime work.
- qBittorrent's external API is disabled rather than bypassing authentication.
- Logout from Home Assistant blocks new ingress requests but does not revoke
  previously issued Jellyfin tokens or Seerr sessions on separate origins.

Implementation and security test details: [SSO design](../media_stack/sso/README.md).
This preview may be reset or replaced; don't use it as a production media server.
