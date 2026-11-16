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

- **Component TCP ports are UNPUBLISHED by default** in the HAOS manifest. Enable only a needed port in HAOS Network settings after checking authentication and LAN exposure.
- Supervisor's Ingress protects the status dashboard; it does **not** automatically protect published component ports.
- *arr API authentication is supplied from private files under `/data/internal` at startup.
- qBittorrent bootstrap generates a PBKDF2 WebUI password in private state, but a real WebUI login test is still required.
- **One administrator password is required in HAOS Configuration** (`admin_password`, minimum 16 characters), entered once at installation. It initializes Jellyfin, qBittorrent, and Sonarr/Radarr/Prowlarr Forms logins, all with the `admin` username. Seerr uses the Jellyfin login. A masked HAOS `password` option also accepts `!secret` references. For disposable Docker without Supervisor, randomly generated credentials are retained.
- **Jellyfin and Seerr first-run onboarding runs automatically** when the HAOS `auto_configure` option is enabled (default `true`). It waits for six services' APIs before invoking the pinned Arrsenal adapter. Existing configured instances are adopted, not reset; configuration failures are reported in `/data/status/provisioning.json` and app logs. The toggle can disable further runs without disabling playback or the other services.
- For ordinary Docker use without Supervisor options, provisioning defaults to **off** unless `MEDIA_STACK_AUTO_CONFIGURE=true` is explicitly set.
- Credentials never appear in the ingress page or status file. The chosen initial password is also stored inside private `/data/internal/*password` files and is **not rotated** when the HAOS option changes; to change an existing account, use that application's own password UI. The option is initial provisioning only.
- The ingress status page accepts **only HAOS Supervisor's documented proxy address** (`172.30.32.2`); tests use an explicit Docker-network override. The web UIs remain opt-in *published* ports, requiring their own login. Never expose these directly to the public internet.
- Seerr has **no officially supported base URL** and cannot reliably be nested under a single ingress subpath. Providing six fully functional web UIs through one ingress URL is therefore **not implemented**.
- Shared media paths live under `/media/media-stack/{downloads,movies,tv}`. HAOS maps the media folder read/write. Don't migrate any real media without storage/permissions review and backups.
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
4. For the PoC, expose required UI ports only on a trusted LAN/Tailscale network. Per-app auth is provisioned from the one masked HAOS password option. A complete ingress-only, multi-app UI remains blocked by Seerr's unsupported base-path deployment.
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

**The useful gap is a single, pinned, tested and preconnected HAOS app — not a new media API framework.** The first image is a packaging/bootstrapping PoC, not yet the final preconnected experience.

See [media-stack design](../docs/media-stack/README.md) and [credential provisioning research](../docs/media-stack/provisioning.md).
