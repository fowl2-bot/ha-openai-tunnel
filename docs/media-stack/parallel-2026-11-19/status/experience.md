# Experience stream — 2026-11-19

Branch `work/media-experience`; owned changes: `media_stack/sso/experience/`, this status and a dedicated CI workflow. This work is **not installed** on HAOS.

## Versioned upstream selection (2026-11-19)

| Item | Pinned upstream | Jellyfin 12.4 | iOS Safari / HA ingress | Samsung official Tizen app | Recommendation scope |
| --- | --- | --- | --- | --- | --- |
| Baseline Jellyfin | Nix package pinned by `media_stack/flake.lock` | Existing CI baseline | Existing WebKit onboarding tests; does not validate third-party injection | Native library/playback, no injected JE pages | Library-only built-in suggestions |
| Jellyfin Enhanced (JE) | [`12.16.0.0`](https://github.com/n00bcodr/Jellyfin-Enhanced/releases/tag/12.16.0.0), commit `321701aeb2f27eee5d9514a8ec8ce87b90074247`, official Jellyfin 12 ZIP SHA256 `2598d53fef00aa5c234c602cf0ee99ad216b83058d0d8e1d6531405479b9db2c` | Real official Jellyfin 12.4 and real Seerr 3.5.2 verified with *source-patched server-only build*; Nix six-app build **not yet tested** | Official binary **unsafe on HA shared origin**, even when middleware disabled; server-only source patch tested, injected browser UI not enabled | Native app has no injected JE pages | Seerr out-of-library catalogue, trending/popular, detail recommendations via server API; browser UI gated |
| Reco+ | [`v1.0.42.0`](https://github.com/crocodile13/jellyfin-plugin-recoplus/releases/tag/v1.0.42.0), commit `88570cfa9a2184be4328b2417e4056803849cb1b`, ZIP SHA256 `726484ed8da17ea6a6eae08befcdc9ae53bc89a052c8023f3b975acff6a69029` (agrees with upstream `.sha256`) | Explicitly supports 12.2–12.4; **not installed/tested here** | Home rows need Home Screen Sections; JE needed for enhanced cards | Ranker hooks in Jellyfin native suggestion APIs may improve existing-title recommendations; no JE new-title UI | Per-user *in-library* and optionally Seerr new-title |
| Home Screen Sections | Latest upstream release claims 12.3–12.4 support | Plausible, unverified | Optional for custom Reco+ home rows | Native Tizen layout compatibility **unverified** | Presentation only, not a recommendation engine |
| Jellyfin Helper | v3.x targets Jellyfin 12.4+ | Upstream has disposable-server test coverage; **not tested here** | Extra home tab requires companion plugins | Native experience not established | Broad ML, discovery, cleanup, backup; rejected for initial scope |

Sources: [JE compatibility](https://n00bcodr.github.io/Jellyfin-Enhanced/12.16/getting-started/compatibility/), [JE Seerr requirements](https://n00bcodr.github.io/Jellyfin-Enhanced/12.16/seerr/seerr-settings/), [JE permission audit](https://n00bcodr.github.io/Jellyfin-Enhanced/12.16/seerr/permission-audit/), [Reco+ source](https://github.com/crocodile13/jellyfin-plugin-recoplus), [Helper source](https://github.com/JellyPlugins/jellyfin-helper), [Home Sections releases](https://github.com/IAmParadox27/jellyfin-plugin-home-sections/releases).

### Recommendation selection

**Phase 1:** enable JE's Seerr discovery only after isolation is proven, no second discovery engine. **Phase 2 (optional):** compare Reco+ with baseline on distinct synthetic users, and enable only if it materially improves existing-library recommendations. Reco+ needs HSS for extra home rows, but its built-in suggestion API interception need not. Do **not** install Helper concurrently: substantially more scope (ML, filesystem cleanup and backup) than needed on our CPU-only host. Do not infer performance from README feature lists.

Current shared Quick Connect viewer cannot produce per-person history. Profiles stream must provide distinct viewer IDs and honest login mapping before any personalization claim.

## Implemented for plugin-runtime integration

`media_stack/sso/experience/je_seerr.py` is an isolated integration adapter:

- Discovers the active JE 12.x plugin through Jellyfin's authenticated `GET /Plugins` (Jellyfin 12 `Authorization: MediaBrowser` token, not legacy `X-Emby-Token`), obtains live `GET /Plugins/{id}/Configuration`, and preserves every unrelated field in an idempotent update.
- Configures internal Seerr `http://127.0.0.1:5056` and its global API key **server-side**, via private-file input only. It never prints key values, URL credentials or auth tokens. Jellyfin administrator identity can come from a private token file or, preferably, a transient native token obtained from existing `/data/internal/jellyfin.admin-password`; no new token file is required.
- Defaults to `DisableScriptInjectionMiddleware=true`, `DisableBrandingMiddleware=true`, `JellyseerrAutoImportUsers=false`, `RecommendationsPageEnabled=false`, `JellyseerrShowSearchResults=false`, no advanced options/issues/4K. Server-side JE proxy may work, but there is **no injected browser UI** in this phase.
- `--apply-disposable` requires `MEDIA_EXPERIENCE_DISPOSABLE=1` and loopback URLs. No production apply path; plugin-runtime should adapt only after security review and independent CI. A read-only plan is available without the environment switch.

Sample **inside a throwaway test container**, never on DawnHA's live HAOS:

```sh
python3 media_stack/sso/experience/je_seerr.py \
  --jellyfin-admin-password-file /data/internal/jellyfin.admin-password \
  --seerr-key-file /data/internal/seerr.key
MEDIA_EXPERIENCE_DISPOSABLE=1 python3 media_stack/sso/experience/je_seerr.py \
  --jellyfin-admin-password-file /data/internal/jellyfin.admin-password \
  --seerr-key-file /data/internal/seerr.key --apply-disposable
```

`probe.py` separately exercises real `JellyfinEnhanced/jellyseerr/{user-status,search,discover/trending,request,movie/{tmdb}}` endpoints using **two distinct non-admin** identities. Requires a synthetic absent TMDb movie, linked permitted Seerr user and linked denied user. It verifies denial before posting, successful request, state transition, and continued Jellyfin library access. An `outage` mode checks Seerr failure without breaking Jellyfin library reads. Both modes require `MEDIA_EXPERIENCE_DISPOSABLE=1`. Local mock tests validate the probe contract, while the disposable Docker job now also exercises JE 12.16 running on real Jellyfin 12.4 against a strict synthetic Seerr API with two distinct non-admin users. This proves the integration path, not the real Seerr process or WebKit injection.

## Cross-stream integration requests (do not silently merge)

**plugin-runtime:** Pin the JE **Jellyfin 12** ZIP above with sha256; install as versioned plugin under correct 12.4 data dir with rollback; stage a separate disposable setup. Consume plugin-runtime’s now-implemented app-private `/data/internal/seerr.key` from its supported Seerr administrator settings API, and use existing `/data/internal/jellyfin.admin-password` transiently for Jellyfin admin authentication. Do not introduce a duplicate Seerr-key provider or persisted Jellyfin token. Do not expose either key in browser, config GET from ordinary users, HA dashboard or logs. Call the adapter after plugin loaded and before enabling web injection. Add fresh isolated Docker test for plugin load/API, restart/persistence, failure/rollback. Existing Arrsenal Seerr→Sonarr/Radarr API wiring is separate: do not ask users to copy *arr keys.

**profiles:** Per-Jellyfin-user accounts with independent watch histories; import/link Seerr users by **Jellyfin user ID** (not username). Explicitly grant Seerr `REQUEST_MOVIE`/`REQUEST_TV` only to authorized accounts. JE's user import must stay OFF by default. Confirm every browser session using injected JE has **non-admin** Jellyfin token on an isolated origin; an iframe on HA's origin is not sufficient. Protect admin token in HA localStorage even if no script injection is active. Record the user status (`linked`, `unlinked`, `blocked`, `unreachable`) for diagnostics.

**Tizen:** Official Samsung client does not run JE web injections. Verify whether Reco+ API intercepting `/Items/Suggestions` improves native existing-library suggestions, with no claim of new-title Seerr cards. Sideloading a web wrapper requires a separate threat and UX review.

**release stream:** No JE-injection-enabled preview until admin-origin isolation + external secret controls + actual WebKit tests are green. Do not interpret this stream's mock tests or upstream unit suite as proof of live end-to-end functionality.

## Security-critical update: official JE script flag is insufficient

The upstream JE 12.16 `StartupService.EnsureScriptInjected()` invokes **legacy on-disk JavaScript injection** when `DisableScriptInjectionMiddleware=true`. Preseeded XML alone only disables request-time middleware; the startup task later writes the script into Jellyfin Web, despite that setting. Docker caught the regression **after** authenticating and configuring real Seerr. Official JE 12.16 must remain **excluded** from the 2.6 plugin allowlist.

We built a pinned-source server-only variant from upstream commit `321701a...` using [`patch_je_server_only.py`](../../../../media_stack/sso/experience/patch_je_server_only.py). It disables both injection middleware registrations, legacy on-disk `InjectScript()`, compiled injection defaults and direct JS/bundle serving. The latest patch also removes registered JS-bearing admin/user web pages, intentionally leaving server-side APIs only. CI uses a disposable positive control to prove that the *official* binary injects scripts after startup **even with identically sealed XML**. This is not a distribution-ready artifact: 2.6 owns reproducible build, pin/digest, startup ordering, identity/secret isolation, and rollback.

The full [security/integration contract](../experience-security-contract.md) is coordinated with 2.2 (PR #57), 2.6 (PR #60) and integration (PR #61). Shared HA-origin Jellyfin admin tokens remain an independent blocker to browser injection, and JE's XML contains a second copy of Seerr's powerful global key (must be readable only by the Jellyfin UID, mode 0600).

## Test state and blockers

- 10 local Python unittest tests pass: plan/no writes; secret file mode+symlink; loopback-only; preserved configuration; fail-closed web injection; fixture request and permission checks; outage and distinct identities.
- No native Docker/Node/dotnet tools on DawnHA shell. CI run [`44415135806`](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44415135806) **passed all four jobs** on commit `1d3e752`: local adapter tests, pinned upstream JE .NET 10 Seerr permission/CSRF tests, official Jellyfin 12.4 + JE 12.16 real Docker binary/restart and synthetic Seerr integration tests, and pinned Reco+ 1.0.42 recommendation-engine parity. Reco+ source suite passed **151/151** tests with regenerated deterministic synthetic histories; it remains uninstalled.
- Actual Docker integration **passed**: authenticated native Jellyfin startup, two distinct non-admin Jellyfin accounts, JE plugin configuration, synthetic Seerr search/trending discovery, denied request from one account, permitted request and updated status for the other, native Jellyfin library browsing, non-admin inability to read JE admin config, public-config Seerr key redaction, and a genuine Seerr-sidecar outage causing a 5xx without breaking library reads. This tests the actual JE binary against a strict synthetic Seerr API; it is **not** a complete real Seerr application test.
- **Still untested or blocked:** real Seerr 3.x full service behavior, first-boot safe plugin config staging and installation in the Nix six-app image, injected UI in iOS Safari/WebKit (deliberately disabled), native Tizen plugin-derived rows, Reco+ runtime plugin installation and resource/performance comparison, distinct-profile watch-history ranking under realistic libraries, and image-version rollback. Plugin-runtime/profiles own the shared Nix/credential/session changes.
- **First-boot security warning:** JE 12.16 defaults to `DisableScriptInjectionMiddleware=false`. The adapter switches it off *after* plugin startup, leaving an unsafe first-boot window if installed into the live HA-origin Jellyfin Web. Do not even package JE as server-only in a preview until scripts are disabled **before the first HTTP request** or the browser origin/admin bearer are isolated. Coordinated to plugin-runtime PR #60.
- Security gates: HA shared origin currently exposes Jellyfin admin bearer token to any injected third-party JS; Seerr key provider exists in plugin-runtime PR #60 but is not yet merged; shared viewer prevents per-user personalization. Do not enable JE web injection or Reco+ in production yet.
