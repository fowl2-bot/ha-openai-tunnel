# Pinned Jellyfin server plugins / secret contract — 2026-11-19

Owner: `work/media-plugin-runtime`. **Preview-only. Stable HAOS image and running HAOS untouched.**

## Selection and build

- In the SSO preview's Supervisor options, `plugins` is a **list of exact slugs**; default `[]` (nothing installed). The only allowed slugs currently are `playback-reporting`, `open-subtitles`, `tmdb-box-sets`. No dynamic repository URL, arbitrary ZIP, or auto-update option. Invalid/duplicated names reject startup instead of loading untrusted plugins. `auto_configure` is independent of plugin selection.
- The authoritative lock is [`media_stack/plugins/manifest.json`](../../../media_stack/plugins/manifest.json), with publisher, official Jellyfin catalog URL, version, target ABI and SHA256. Nix `fetchurl` verifies SHA256 at image build. The server ABI currently targets Jellyfin **12.4** / .NET 10; a plugin's target ABI must not exceed the locked server version. The default stable image has no plugin archives in its dependency closure.
- Server-side **only**, vetted official Jellyfin catalog binaries. Web-injecting plugins (including Jellyfin Enhanced) are deliberately **blocked** until the admin-token/shared-origin risk is fixed. No assumption that a Tizen or BookPlayer client loads Jellyfin Web plugins.
- The selected archives are packaged into the OCI image; no download or executable ZIP extraction from network at boot. Python installer is `/bin/media-stack-plugins {plan,apply,verify}`, using `MEDIA_STACK_PLUGIN_BUNDLES` to find the immutable manifest. `plan` reads only the Supervisor selection and pinned metadata (not archive bytes or secrets).

## Persistence and rollback

- `apply` runs **before Jellyfin** under root at image startup, stages all selections outside Jellyfin's plugin loader, checks ZIP SHA256, ABI, GUID/version/name, entries, size and path safety, then atomically installs under `/data/jellyfin/plugins/media-stack-<slug>/`. Installed assemblies and integrity marker are root-owned/read-only to Jellyfin, while `meta.json` is Jellyfin-owned because the server writes its own plugin activation status. The overall plugins directory remains Jellyfin-writable for native configuration.
- Only manager-marked directories are removed; user plugins and `/data/jellyfin/plugins/configurations/` are never deleted. Existing user-managed plugins with a matching GUID prevent an auto-install collision. Any installed binary mutation, directory symlink, malformed ZIP, missing archive or wrong ABI **fails closed** before starting Jellyfin.
- Existing plugin directories move into root-private `/data/internal/media-plugin-rollback/<slug>` during pin changes/removal. A journal in `/data/internal/media-plugin-transaction` recovers interrupted changes safely. Reverting to an earlier **immutable image version** restores its previous pinned plugin binary automatically; removal from options disables the selected plugin without dropping its settings. Jellyfin's legitimate `meta.json` status changes are tolerated, while identity, ABI and `autoUpdate: false` must still match; archive metadata is rewritten on install to explicitly disable Jellyfin's default-on plugin updater.
- Plugins are applied only during app restart. They are never hot-updated underneath a running Jellyfin instance. There are no privileged/unrestricted ports added.

## Internal API keys

- `media_stack/plugins/seerr_key.py` uses **Seerr's documented, administrator-authenticated** `POST /api/v1/auth/jellyfin` and `GET /api/v1/settings/main` APIs over loopback after initial six-app provisioning. It stores `apiKey` **only** in root-private `/data/internal/seerr.key` (0600), with strict no-overwrite-on-rotation handling. Missing key, failed admin auth or unexpected format fails provisioning with redacted diagnostics. No private Seerr configuration files are scraped.
- Existing `/data/internal/{sonarr,radarr,prowlarr}.key` already supply the *arr APIs. Consumers such as Bazarr may use these only from a **root-owned integration broker**, not direct browser JS. A future Jellyfin Enhanced/Seerr server-side integration would require security review of per-user permissions and its API contract; **do not render the Seerr global key in Jellyfin Web or HA shared-origin HTML**, even for admins.
- Because a Seerr global key has administrator-level authority, plugins MUST NOT read the entire `/data/internal` directory, share its group, or send this key to a client. The planned integration must have a dedicated least-privilege server interface and negative auth/permission tests.

## CI and validation

- `python3 -m unittest discover -s media_stack -p 'test_*.py' -v`: archive tampering, ABI, ZIP traversal, identity collisions, pinned-upgrade downgrade, transaction recovery, preserved config, secret permissions and rotation.
- `.github/workflows/media-stack.yml` builds both normal and SSO Nix images; SSO Docker smoke now selects Playback Reporting, checks installed ZIP and real Jellyfin 12 `/Plugins` **Active** API status, tests Seerr API key authentication and persistence across full container restart; continues the six-app provisioning, native Quick Connect, ingress negative auth and WebKit tests.
- `.github/workflows/media-sso-preview.yml` runs Python validation before building and **does not publish** unless Docker plus WebKit complete successfully. A new immutable preview version/release still requires separate integration review. No HAOS/TV/device installation is implied by passing CI.

## For other streams

- **experience:** Jellyfin Enhanced and other JS/browser plugins must remain disposable CI experiments pending admin-token isolation/per-user checks. Propose pinned release+SHA256+ABI for a reviewed server-only plugin, and a server-to-server Seerr API contract; do not modify the shared manifest/flake from another worktree.
- **subtitles:** use `open-subtitles` opt-in as the light baseline; provider account remains user-managed. Bazarr requires a separate service and own API-key broker, not an automatic unreviewed addition.
- **profiles:** share native non-admin Quick Connect tokens/permissions, **never** the Seerr global key or Jellyfin admin credentials.
- **books/tizen:** plugin packaging affects server APIs only. Do not assume JavaScript enhancements reach native apps.
