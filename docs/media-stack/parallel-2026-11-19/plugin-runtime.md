# Stream: production-grade plugin packaging and internal credentials

**Branch:** `work/media-plugin-runtime` · **Worktree:** `/data/workspace/haos-media-plugin-runtime` · **Owner:** this stream only

## Baseline

The all-in-one single Nix-produced OCI image runs Jellyfin 12.4, Seerr, Sonarr, Radarr, Prowlarr, qBittorrent under runit. Jellyfin has persistent `/data/jellyfin` and a configured `--configdir /data/jellyfin/config`. HA preview is `media_stack_sso/`; stable app untouched. Installed plugins have not been version-pinned/tested as part of this packaging. HAOS preview release is separate and test-gated.

## Objective

Provide a small, trustworthy, reproducible mechanism to install or enable **selected Jellyfin 12-compatible plugins** and optional service integrations in the preview, with idempotence, rollback and no human API-key copying. Build shared interfaces used by the other five streams; avoid a broad plugin management platform.

## First deliverables

1. Determine actual Jellyfin 12 plugin directory/config semantics from pinned Nix package and disposable container, including plugin binary ABI (.NET 10 for current Jellyfin 12.4), ownership, persistence and restart behaviour. Jellyfin 10.11 plugins **will not load on 12**. Inspect official Jellyfin catalog vs external plugin repositories, upstream versions, license, SHA256, server version constraints.
2. Implement an **opt-in, pinned, declarative plugin list** with read-only plan, version/digest verification, safe migration and rollback: no blind plugin auto-update or download at arbitrary boot. Preserve existing plugin configs. Fail closed for incompatible/untrusted binaries and path/symlink traversal.
3. Support app-private secret wiring and safe service discovery for Jellyfin Enhanced <-> Seerr (global Seerr API key, URL, request user permissions); Bazarr <-> Sonarr/Radarr/Jellyfin; other plugins as needed. Existing `/data/internal/*.key` already covers *arr; Seerr global API key acquisition is a **gap**. Research Seerr's supported API/administrator mechanism; don't scrape arbitrary private app state or give global keys to browser clients.
4. Build real disposable six-app Docker integration tests: plugin installed/loaded under 12.4, functionality via API, reboot/persistence, invalid signature/version/digest, missing secret and restart rollback, no open ports or leaked key. Gate release publisher and WebKit where needed.
   **Critical:** injected plugin JS runs on HA's shared origin, where existing Jellyfin Web stores an admin token. Production packaging must not automatically enable third-party script injection until identity/origin/token isolation or equivalent controls are proven and threat-modelled.
5. Coordinate proposals from experience/profiles/subtitles/books; own shared edits to `media_stack/flake.nix`, new plugin manifest scripts, `.github/workflows/media-sso-preview.yml` and `media_stack_sso/config.yaml`. Do not merge independently-developed file edits without CI; document integration contract.
6. Avoid unconditional costly functionality, especially intro detection/ML/WhisperSubs on no-GPU hardware. Select small defaults and opt-in heavier modules.

## Security/release boundaries

No live HAOS state changes or stable Media Stack service restarts. Never push secrets, real Jellyfin admin tokens, Seerr global keys, raw browser test credentials, or untrusted third-party binary blobs. Source URLs and pinned hashes must be checked. CI Nix + Docker + native Quick Connect + iOS WebKit mandatory; actual Tizen/BookPlayer testing only when user approves device access. Release is immutable new `0.0.x` tag, GHCR manifest checked after publish, and not claimed installed until HAOS installation verified.

Write `status/plugin-runtime.md`; commit/push coherent changes and provide a draft PR / cherry-pick instructions.
