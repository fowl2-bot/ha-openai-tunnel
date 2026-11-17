# Media Stack: one Home Assistant OS app (experimental)

**One versioned Supervisor app / one Nix-built OCI image / six separate supervised processes.**
**Status: experimental. Do not replace existing media apps or libraries.**

The first image contains:

| Component | Port | State | Purpose |
| --- | --- | --- | --- |
| Seerr | 5055 | /data/seerr | Requests |
| Jellyfin | 8096 | /data/jellyfin | Playback |
| Sonarr | 8989 | /data/sonarr | TV |
| Radarr | 7878 | /data/radarr | Movies |
| Prowlarr | 9696 | /data/prowlarr | Indexers |
| qBittorrent-nox | 8080 | /data/qbittorrent | Download client |
| HAOS ingress dashboard | 8099 | stateless | Status |

Process supervisor: **runit** (PID1 tini), not systemd. Each service has a non-root UID and shares group 2100 for media files. Bootstrap creates persistent directories and random per-*arr API keys **only once**. Keys do not appear in Git, the Nix store or image layers. The dashboard is HAOS administrator Ingress only and never displays credentials.

## First-run and security

- **All six native component TCP ports are published by default** on fresh installs, using their standard host ports (5055, 8096, 8989, 7878, 9696, 8080). This makes the dashboard's **Open** links usable on LAN/Tailscale without additional setup. **Published means reachable on any host interface**, including public ones if the host/firewall permits it; Supervisor ingress authentication does not protect the component UIs. Each application's own authentication remains required. Adjust or disable mappings in HAOS Network settings as needed. Existing installations may retain their previous mappings after an update.
- Supervisor's Ingress protects the status dashboard; it does **not** automatically protect published component ports.
- *arr API authentication is supplied from private files under `/data/internal` at startup.
- qBittorrent bootstrap generates a PBKDF2 WebUI password in private state;
  fresh installations disable localhost authentication bypass and require an
  authenticated session for WebUI APIs. Existing user-customized configuration
  remains unchanged, so any pre-existing bypass setting needs a manual review.
- **An administrator password is optional in HAOS Configuration** (`admin_password`, minimum 16 characters). When supplied, it is used once at installation. It initializes Jellyfin, qBittorrent, and Sonarr/Radarr/Prowlarr Forms logins, all with the `admin` username. Seerr uses the Jellyfin login. A masked HAOS `password` option also accepts `!secret` references. For disposable Docker without Supervisor, randomly generated credentials are retained.
- **Jellyfin and Seerr first-run onboarding runs automatically** when the HAOS `auto_configure` option is enabled (default `true`). It waits for six services' APIs before invoking the pinned Arrsenal adapter. Existing configured instances are adopted, not reset; configuration failures are reported in `/data/status/provisioning.json` and app logs. The toggle can disable further runs without disabling playback or the other services.
- For ordinary Docker use without Supervisor options, provisioning defaults to **off** unless `MEDIA_STACK_AUTO_CONFIGURE=true` is explicitly set.
- Each application's `/data/<service>` directory is private to its own
  non-root user (`0700`), even though the services share a media group for
  `/media`. The ingress dashboard cannot traverse other applications' stored
  configuration files; private `/data/internal` remains root-only. The
  dashboard also has its own Unix group rather than the shared media group,
  so it cannot modify downloads or libraries.
  Supervisor's `/data/options.json` is also restricted to root on startup,
  because it may contain the optional initial administrator password.
- Credentials never appear in the ingress page or status file. An optional chosen initial password is stored inside private `/data/internal/*password` files and is **not rotated** when the HAOS option changes; to change an existing account, use that application's own password UI. The option is initial provisioning only.
- The ingress status dashboard includes six **Open** links for direct application UIs.
  It derives the LAN/Tailscale host from Home Assistant's `X-Forwarded-Host`
  ingress header and opens each native HTTP UI in a new tab. Six standard
  host ports are enabled for fresh installs; existing installs can retain their
  prior Network mappings, including disabled ports. External/cloud HA domains
  may not reach the ports and custom host-port mappings require care.
  The links do not grant authentication or expose application credentials.
- The ingress status page accepts **only HAOS Supervisor's documented proxy address** (`172.30.32.2`); tests use an explicit Docker-network override. The six native web UIs have published ports by default but retain their separate logins. Never expose these directly to the public internet.
- Seerr has **no officially supported base URL** and cannot reliably be nested under a single ingress subpath. Providing six fully functional web UIs through one ingress URL is therefore **not implemented**.
- Shared media paths live under `/media/media-stack/{downloads,movies,tv}`. HAOS maps the media folder read/write. Don't migrate any real media without storage/permissions review and backups.
- Startup **fails closed** if `/media` (or `/media/media-stack`) is not actually
  mounted, instead of silently writing downloads into the ephemeral image layer.
  Existing media directories retain their owner and permissions; only freshly
  created media directories receive the shared group permissions. A pre-existing
  inaccessible folder must be fixed deliberately, rather than automatically chowned.
  Startup also checks the downloader/organizer service accounts can write to
  their mapped folders; otherwise it exits with an explicit error. An exact
  legacy 0.1.1 layout (root:root/0750 parent and three root:media/2775 child
  directories) is automatically migrated without touching any media files.
- Mount ownership belongs to Supervisor: the OCI image deliberately declares
  **no `VOLUME /media/media-stack`** because a nested automatic volume can
  mask HAOS's shared `map: media:rw` mount. The Docker smoke test binds media
  paths explicitly, matching their intended on-host persistence.
- The prototype has **no VPN or torrent kill switch**; do not assume download traffic is protected.
- No privileged Docker, Docker socket, host PID access or writable host cgroups requested.
- `backup: cold` tells Supervisor to stop the stack before backing up its persistent databases for consistency. Application state under `/data` is included in normal backups; large media files in `/media` are separate and should not be assumed covered.
- Existing accounts, configurations and libraries are never reset by the first-run bootstrap. The automatic reconciler uses additive named operations and declines to overwrite established Forms users.

## Build and release

- The committed `flake.lock` pins nixpkgs. `flake.nix` produces one OCI archive.
- The dedicated [image CI](../.github/workflows/media-stack.yml) checks six services, API authorization, persistence and recreation.
- The shared HAOS release workflow versions the app; after a successful main release, the media workflow builds/tests the image, labels it with the exact app version, and publishes `ghcr.io/fowl2-bot/haos-media-stack-amd64:<version>`.
- **The GHCR package needs public visibility for anonymous HAOS pulls.** Verify visibility after first publication.
- AMD64 only for now. Existing tunnel apps remain unchanged.
- HAOS Ingress displays the status dashboard. It does not yet proxy the six web UIs.

## Reusing Arrsenal's provisioning library (in progress)

We inspected both candidate controllers. [Arrsenal](https://github.com/Haroutio/arrsenal) provides a Go `internal/wire` package largely independent of Docker. Its functions already know the live API schemas for Prowlarr connections, qBittorrent download clients, Sonarr/Radarr root folders, Jellyfin first-run setup and Seerr onboarding. Its code is MIT licensed. [Media Stack](https://github.com/mploschiavo/mediaserver) has broader service contracts and verification, but its controller also carries more Compose/Kubernetes and platform orchestration assumptions; its source is AGPL-3.0.

**Decision for this PoC:** reuse Arrsenal's existing API code, not its installer and not a wholesale fork. We pin upstream source to commit `76651e4078f8c9b6117fdc7337b4df644ae1ba15`. Because Go's `internal` import rules prevent a foreign module importing `internal/wire`, CI places [our adapter](arrsenal-adapter/main.go) under the pinned upstream checkout's `cmd/haos-wire` directory before compiling. It cannot launch Docker or change Supervisor settings.

The adapter maps Prowlarr→Sonarr/Radarr, Sonarr/Radarr→qBittorrent, movie/TV roots, qBittorrent download categories, Jellyfin first-run admin/libraries, and Seerr connections to our single-container loopback ports. The existing Arrsenal operations are **additive by name**, so the adapter does not delete other app connections. The adapter's `--plan` mode is read-only; applying changes requires both `--apply` and `MEDIA_WIRING_APPLY=true`. Our one-shot `configure.py` runner supplies those only after the Supervisor auto-configuration opt-in and API readiness checks. [CI proved the full onboarding and restart adoption](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/43847818251); a subsequent CI run will confirm the new unattended startup path.

The adapter is now packaged inside the Nix OCI closure, and tested against disposable, real service APIs. Compatibility patches for Jellyfin 12's authentication headers and Seerr 3.5's library APIs are kept narrow and fail closed against pinned upstream source. **Outstanding:** authenticated access to the six component web UIs, secure admin-credential retrieval, HAOS installation testing, and VPN isolation. Retain upstream MIT attribution in any distributed image.

**Possible upstream improvement:** extract the Go wiring package into a reusable public module with configurable service URLs and paths, removing the need for an adapter to live inside the upstream module. A downstream whole-repository fork would be justified only if upstream rejects a required change.

## Required before claiming a fully configured distribution

1. CI validates all six processes on cold and recreated containers, then a disposable HAOS installation confirms startup.
2. Wire Prowlarr to Sonarr/Radarr and the *arrs to qBittorrent, libraries/downloads and sensible profiles. Reuse Nixflix or Arrsenal's existing API patterns.
3. Initialize Jellyfin admin/library and Seerr Jellyfin/*arr connections securely, retaining existing state.
4. Prefer the Home Assistant-authenticated ingress panel for status and launch links. Native UIs are published on standard host ports by default (check the Network mappings on updates); disable ports you don't need and avoid public exposure. Supply the optional masked password to initialize separate Forms accounts. A complete ingress-only, multi-app UI remains blocked by Seerr's unsupported base-path deployment.
5. Verify qBittorrent WebUI login; later design VPN isolation carefully.
6. Test app/image upgrades, database migration, consistent backup, restore and rollback.

## Prior art reviewed (2026-11-16)

| Project | Reuse | Main distinction |
| --- | --- | --- |
| [Arrsenal](https://github.com/Haroutio/arrsenal) (MIT, Go) | Automatic wiring of Jellyfin, *arrs, Seerr and download clients; TRaSH profiles | Installs separate Docker Compose services, not one Supervisor app; excellent wiring reference |
| [Media Stack](https://github.com/mploschiavo/mediaserver) (AGPL-3.0) | Declarative controller with tested integration and SSO | Targets Compose/Kubernetes; check license before copying code |
| [arr-in-one](https://github.com/thespad/docker-arr-in-one) | Multi-process *arr packaging precedent | Doesn't bundle the complete request/player/downloader stack |
| [Nixflix](https://github.com/kiriwalawren/nixflix) | Nix modules and declarative API configuration | NixOS/systemd assumptions; [our extraction experiment](../experiments/nixflix-config/README.md) works without systemd |
| [Nixarr](https://github.com/nix-media-server/nixarr) | Media modules and declarative Nix integration | A NixOS stack |
| [alexbelgium HAOS apps](https://github.com/alexbelgium/hassio-addons) | Existing individual HAOS packaging and ingress precedent | Several separate Supervisor apps requiring inter-app configuration |

The pinned Arrsenal API wiring is MIT licensed (Copyright © 2026 Haroutio).
The full required MIT notice is shipped in the image at
`/usr/share/licenses/media-stack/Arrsenal-MIT.txt`, and in
[licenses/Arrsenal-MIT.txt](licenses/Arrsenal-MIT.txt). The small Jellyfin 12
and Seerr 3.5 compatibility patches are maintained here against the pinned
source. Other packaged programs remain upstream projects with their own
licensing; their source/version derivations are pinned in Nixpkgs.

**The useful gap is a single, pinned, tested and preconnected HAOS app — not a new media API framework.** The first image is a packaging/bootstrapping PoC, not yet the final preconnected experience.

See [media-stack design](../docs/media-stack/README.md) and [credential provisioning research](../docs/media-stack/provisioning.md).

## Home Assistant ingress: read-only activity

The ingress dashboard now displays service health, provisioning status, and
Sonarr/Radarr current download queues (title, state, progress and total count).
A root-owned collector queries only the fixed loopback *arr queue APIs every
30 seconds; it writes a strictly whitelisted JSON snapshot to
`/data/status/overview.json`. The non-root ingress server reads only that
snapshot and cannot access `/data/internal` credentials. CI checks the live
queue APIs, HTML rendering, file modes and that the dashboard UID cannot read
the secrets.

This is deliberately **read-only**. The original service API cannot yet be
mutated through HA ingress, and there is no HA-user-to-Seerr identity mapping.
Adding request creation requires identity-bound authorization, CSRF checks
and an explicit review of per-user permissions. We do not submit every request
as the Jellyfin/Seerr administrator by default.

## Home Assistant authentication (primary UX)

The built-in ingress dashboard is protected by Home Assistant and requires no
additional login; the server only accepts the Supervisor ingress proxy as its
client. Where available it displays the logged-in HA user name from the
Supervisor-verified `X-Remote-User-Display-Name` header, not from an untrusted
browser-provided identity. Future state-changing controls must additionally
require a nonempty `X-Remote-User-Id` and enforce explicit permissions. No application password is required to install or start the stack.
Internal service-to-service tokens are generated and stored privately.

**Do not confuse this with automatic SSO into Jellyfin, Seerr or the *arr
applications.** HAOS offers one ingress endpoint per app and forwards paths;
Seerr currently does not support a configurable subpath. Ingress therefore
protects the stack control panel, *not* each original application interface.
App-specific interfaces use published host ports with their own authentication,
with the optional `admin_password` only used for first-run initialization.
The Jellyfin TV/mobile clients continue to require Jellyfin-specific credentials
or a supported client authentication mechanism.

Home Assistant also supports `auth_api`, but that validates a fresh username
and password and is not a seamless browser SSO mechanism. We deliberately do
not enable the privileged HA Core API or Supervisor manager role.

Further work: investigate a HA-authenticated API dashboard for routine actions
(requesting media, tracking downloads and playback) without trying to rewrite
Seerr's unsupported URL paths. A full multi-app SSO proxy must pass explicit
identity mapping, cookie isolation, CSRF, websocket and path tests before use.
