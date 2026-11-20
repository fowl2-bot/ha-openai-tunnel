# Pinned Jellyfin server plugins / secret contract — 2026-11-19

Owner: `work/media-plugin-runtime`. **Preview-only. Stable HAOS image and running HAOS untouched.**

## Selection and build

- In the SSO preview's Supervisor options, `plugins` is a **list of exact slugs**; default `[]` (nothing installed). The reviewed catalog includes `playback-reporting`, `open-subtitles`, `tmdb-box-sets`, `theintrodb`, `fanart`, `thetvdb` and a **source-patched server-only** `jellyfin-enhanced`. Reco+ is **not** a selectable slug: its two compiled DLLs and reviewed source/
SHA256/zip contract are now staged under `plugins/candidates/`, but real Jellyfin
12.4 startup/Quick Connect/restart/Seerr and Nix runtime acceptance is missing. No dynamic repository URL, arbitrary ZIP, or auto-update option. Invalid/duplicated names reject startup instead of loading untrusted plugins. `auto_configure` is independent of plugin selection.
- The authoritative lock is [`media_stack/plugins/manifest.json`](../../../media_stack/plugins/manifest.json), with publisher, official Jellyfin catalog URL, version, target ABI and SHA256. Nix `fetchurl` verifies SHA256 at image build. The server ABI currently targets Jellyfin **12.4** / .NET 10; a plugin's target ABI must not exceed the locked server version. The default stable image has no plugin archives in its dependency closure.
- Server-side **only**: official Jellyfin catalog plugins plus the separately source-attested, SHA256-locked JE server-only variant. **JE browser scripts remain blocked** because the HA shared-origin admin-token threat is unresolved. Official upstream JE and Reco+ binaries inject JS and are never added to the allowlist. No assumption that a Tizen or BookPlayer client loads Jellyfin Web plugins.
- The selected archives are packaged into the OCI image; no download or executable ZIP extraction from network at boot. Python installer is `/bin/media-stack-plugins {plan,apply,verify}`, using `MEDIA_STACK_PLUGIN_BUNDLES` to find the immutable manifest. `plan` reads only the Supervisor selection and pinned metadata (not archive bytes or secrets).

## Persistence and rollback

- `apply` runs **before Jellyfin** under root at image startup, stages all selections outside Jellyfin's plugin loader, checks ZIP SHA256, ABI, GUID/version/name, entries, size and path safety, then atomically installs under `/data/jellyfin/plugins/media-stack-<slug>/`. Installed assemblies and integrity marker are root-owned/read-only to Jellyfin, while `meta.json` is Jellyfin-owned because the server writes its own plugin activation status. The overall plugins directory remains Jellyfin-writable for native configuration.
- Only manager-marked directories are removed; user plugins and `/data/jellyfin/plugins/configurations/` are never deleted. Existing user-managed plugins with a matching GUID prevent an auto-install collision. Any installed binary mutation, directory symlink, malformed ZIP, missing archive or wrong ABI **fails closed** before starting Jellyfin.
- Existing plugin directories move into root-private `/data/internal/media-plugin-rollback/<slug>` during pin changes/removal. A journal in `/data/internal/media-plugin-transaction` recovers interrupted changes safely. Reverting to an earlier **immutable image version** restores its previous pinned plugin binary automatically; removal from options disables the selected plugin without dropping its settings. Jellyfin's legitimate `meta.json` status changes are tolerated, while identity, ABI and `autoUpdate: false` must still match; archive metadata is rewritten on install to explicitly disable Jellyfin's default-on plugin updater.
- Plugins are applied only during app restart. They are never hot-updated underneath a running Jellyfin instance. There are no privileged/unrestricted ports added.

## Internal API keys

- `media_stack/plugins/seerr_key.py` uses **Seerr's documented, administrator-authenticated** `POST /api/v1/auth/jellyfin` and `GET /api/v1/settings/main` APIs over loopback after initial six-app provisioning. It stores `apiKey` **only** in root-private `/data/internal/seerr.key` (0600), with strict no-overwrite-on-rotation handling. Missing key, failed admin auth or unexpected format fails provisioning with redacted diagnostics. No private Seerr configuration files are scraped.
- Existing `/data/internal/{sonarr,radarr,prowlarr}.key` already supply the *arr APIs. Consumers such as Bazarr may use these only from a **root-owned integration broker**, not direct browser JS. The existing JE server-only Seerr adapter uses a transient root-only admin token, stores its copied key in Jellyfin-private `0600` XML, disables automatic user import and grants no default requester permission; separate profile-link approval is still required. Reco+ remains only a reviewed source/package candidate; **do not render the Seerr global key in Jellyfin Web or HA shared-origin HTML**, even for admins.
- Because a Seerr global key has administrator-level authority, plugins MUST NOT read the entire `/data/internal` directory, share its group, or send this key to a client. The planned integration must have a dedicated least-privilege server interface and negative auth/permission tests.

## CI and validation

- `python3 -m unittest discover -s media_stack -p 'test_*.py' -v`: archive tampering, ABI, ZIP traversal, identity collisions, pinned-upgrade downgrade, transaction recovery, preserved config, secret permissions and rotation.
- `.github/workflows/media-stack.yml` builds both normal and SSO Nix images; SSO Docker smoke now selects Playback Reporting, checks installed ZIP and real Jellyfin 12 `/Plugins` **Active** API status, tests Seerr API key authentication and persistence across full container restart; continues the six-app provisioning, native Quick Connect, ingress negative auth and WebKit tests.
- `.github/workflows/media-sso-preview.yml` runs Python validation before building and **does not publish** unless Docker plus WebKit complete successfully. A new immutable preview version/release still requires separate integration review. No HAOS/TV/device installation is implied by passing CI.

## For other streams

- **experience:** The previous JE 12.16 ZIP has been superseded by the hardened 2.1 patch SHA256 `35392ddd…`. Two .NET 10 builds on DawnHA produced byte-identical server-only DLL SHA256 `2ebf8acd…` and immutable ZIP SHA256 `08575302…`; managed CLR and .NET resource inspectors found no compiled browser JS/HTML, retaining required server-side JSON. The new source/ZIP/provenance passes `plugins/release_audit.py`. This is **offline attestation**, not proof of real Jellyfin/WebKit behavior. Reco+ 1.0.42 also built twice to identical plugin+engine DLLs, passed CLR resource checks and native-binary offline installer rollback/tamper/config tests. The review ZIP SHA256 `484b9150…` is staged under `plugins/candidates/`, deliberately **not in the Nix runtime selection** until native Jellyfin 12.4 restart/Seerr and resource tests pass. Never use upstream Web-injecting binaries.
- **subtitles:** the 2.3 `onboarding.py` helper is packaged in the SSO preview as `/bin/media-stack-subtitle-onboarding`. Its `--validate-options` runs immediately after root-only Supervisor bootstrap and **before** installing plugins/starting Jellyfin, rejecting missing TheIntroDB library allowlists, unscoped policies, malformed languages and exposed provider options. After authenticated Jellyfin and six-app configuration, `--apply` runs only for explicitly requested subtitle/intro/collection libraries. It guards provider credentials (Supervisor password field and root-only options.json), preserves existing library ordering, disables TheIntroDB on-demand fetch/reporting and never runs a full-library refresh. Initial startup security/real source compatibility still require the final Nix/Docker gate. Bazarr remains absent.
- **profiles:** share native non-admin Quick Connect tokens/permissions, **never** the Seerr global key or Jellyfin admin credentials.
- **books/tizen:** plugin packaging affects server APIs only. Do not assume JavaScript enhancements reach native apps.

## 2.6 local Git continuation, 2026-11-20

Use `bash media_stack/local-plugin-ci.sh` for reproducible DawnHA host-only
Python/mock/provenance/security checks. The bridge preserves 2.1's pinned,
review-only Reco+ package recipes and 2.3's complete onboarding test suite.
The local bare `dawnha` Git remote is the coordination authority. A private
`.NET 10.0.404` SDK is installed in `/data/workspace/.media-26-build/sdk` solely
for pinned-source repeat builds (single-worker, invariant globalization); this
is **not** a live HAOS app or system installation. The actual Jellyfin 12.4
Docker, Nix image, native WebKit and live-provider tests are still unavailable
on this host. Passing host tests must not be called live or release
acceptance. Worker STATUS/MESSAGES are under
`docs/media-stack/parallel-2026-11-19/workers/plugin-runtime/`.
