# Media Stack — Home Assistant sign-in preview

**Experimental alternative to Media Stack**, with genuine Home Assistant
administrator sign-in for the six embedded browser UIs. No user-created
password, independent login prompts or external identity provider are needed.

For testing, install from the same Home Assistant app repository and open its
**Media Stack SSO** panel. This is a separate app, with separate configuration
state and credentials from the regular Media Stack. It uses a separate **0.0.x preview tag** in the existing public GHCR image
repository, so there are no package-visibility setup steps. It uses the shared
`/media/media-stack/` media folder; stop the other Media Stack while testing to
avoid two sets of download/organizer services working against the same files.

The dashboard remains the navigation shell while browsing native apps. Click
**Media Stack SSO** in the Home Assistant sidebar again to return to the
six-service dashboard, or use the **Dashboard** button above the active app.
This uses Home Assistant's same-path navigation event rather than depending on
its private sidebar DOM structure; the Dashboard button also works in other
embedded-browser environments.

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
