# API-key and session contract (existing vs proposed) — 2026-11-19

**Short answer:** yes, these services use API keys internally. The current all-in-one stack already generates and wires most credentials, so users should **not have to copy them manually**. New plugins may require new credentials, managed without exposing them to the browser.

## Current code paths (verified from repo)

| System | Credential source/use | Code / user action |
| --- | --- | --- |
| Sonarr | unique `/data/internal/sonarr.key`; runtime `SONARR__AUTH__APIKEY` | `media_stack/flake.nix`; passed to Prowlarr and Seerr by `media_stack/arrsenal-adapter/main.go` |
| Radarr | `/data/internal/radarr.key`, `RADARR__AUTH__APIKEY` | Same; Prowlarr and Seerr need it |
| Prowlarr | `/data/internal/prowlarr.key`, `PROWLARR__AUTH__APIKEY` | Arrsenal uses `X-Api-Key` to configure indexer/application links |
| qBittorrent | internal `qbittorrent.password` and its existing cookie/session | Arrsenal uses native login, not a reusable API key; HA SSO app's bypass-enabled UI is loopback-only |
| Jellyfin | root-owned `jellyfin.admin-password`; local admin session for bootstrap; internal Jellyfin API key for integration | NEVER send admin password to browser/native device; native client gets non-admin Quick Connect session |
| Seerr | Jellyfin-authenticated bootstrap via Arrsenal; HA-only session broker for web | Seerr's own **global application API key** is **not yet automatically wired to Jellyfin Enhanced** |
| Native iPhone / Samsung | own Jellyfin access token from Quick Connect | No *arr or Seerr API keys on TV |
| BookPlayer | its own Jellyfin Quick Connect identity/session | No Seerr/*arr key |

Current isolated Docker smoke tests reject invalid `X-Api-Key` for Sonarr/Radarr/Prowlarr even through HA ingress, reject non-admin HA access, verify native client redeems as managed Viewer.

## Proposed additions and security rules

- **Jellyfin Enhanced → Seerr** requires Seerr's server URL and API key (and a linked non-blocked user with request permissions); inspect whether the plugin's server-side proxy keeps this key off the web origin. Do **not** expose global Seerr API key to user browsers for convenience. Reference: https://n00bcodr.github.io/Jellyfin-Enhanced/12.16/seerr/seerr-settings/
- **Bazarr → Sonarr/Radarr** needs each existing key, plus optional Jellyfin API key to refresh library. Bazarr's own API key may be needed for external clients. References: https://wiki.bazarr.media/Getting-Started/How-Bazarr-Connects-to-Sonarr-and-Radarr/ and https://wiki.bazarr.media/Additional-Configuration/Jellyfin/
- **Jellyfin Helper / Reco+ → Seerr** similarly requires API credentials/permission checks. Compare server-side storage and native vs browser routes. Do not install both engines without comparing side effects.
- Avoid token leakage via query strings, error logs, browser storage, GitHub artifacts or HA ingress's common origin. Keep runtime credentials `0600` in protected `/data/internal`; no guessed path to Seerr's key, no unsafe automated extraction.
- Privilege boundaries: the current HA dashboard is **admin-only**; a regular Jellyfin viewer must not gain the administrator or a global Seerr API token merely to request media. Authenticate by Jellyfin/Seerr user where possible and test per-user permissions.
- Configuration should use idempotent additive API calls with retries, explicit non-destructive modes and rollback. Missing/incompatible credentials fail closed with a *useful* diagnostics message, no secret.
- No need to individually acquire provider API keys for Seerr/Sonarr/Radarr/Prowlarr if running our packaged stack. **External metadata/subtitle services** (e.g. OpenSubtitles accounts, paid/limited providers) are separate and may need opt-in credentials.
