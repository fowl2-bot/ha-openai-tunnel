# Experience stream — 2026-11-19

Branch `work/media-experience`; owned changes: `media_stack/sso/experience/`, this status and a dedicated CI workflow. This work is **not installed** on HAOS.

## Versioned upstream selection (2026-11-19)

| Item | Pinned upstream | Jellyfin 12.4 | iOS Safari / HA ingress | Samsung official Tizen app | Recommendation scope |
| --- | --- | --- | --- | --- | --- |
| Baseline Jellyfin | Nix package pinned by `media_stack/flake.lock` | Existing CI baseline | Existing WebKit onboarding tests; does not validate third-party injection | Native library/playback, no injected JE pages | Library-only built-in suggestions |
| Jellyfin Enhanced (JE) | [`12.16.0.0`](https://github.com/n00bcodr/Jellyfin-Enhanced/releases/tag/12.16.0.0), commit `321701aeb2f27eee5d9514a8ec8ce87b90074247`, official Jellyfin 12 ZIP SHA256 `2598d53fef00aa5c234c602cf0ee99ad216b83058d0d8e1d6531405479b9db2c` | Real official Jellyfin 12.4 and real Seerr 3.5.2 verified with *source-patched server-only build*; Nix six-app build **not yet tested** | Official binary **unsafe on HA shared origin**, even when middleware disabled; server-only source patch tested, injected browser UI not enabled | Native app has no injected JE pages | Seerr out-of-library catalogue, trending/popular, detail recommendations via server API; browser UI gated |
| Reco+ | [`v1.0.42.0`](https://github.com/crocodile13/jellyfin-plugin-recoplus/releases/tag/v1.0.42.0), commit `88570cfa9a2184be4328b2417e4056803849cb1b`, ZIP SHA256 `726484ed8da17ea6a6eae08befcdc9ae53bc89a052c8023f3b975acff6a69029` (agrees with upstream `.sha256`) | Explicitly supports 12.2–12.4; **151/151 algorithm tests passed**, plugin not installed | Home rows need Home Screen Sections; JE needed for enhanced cards | Ranker hooks in Jellyfin native suggestion APIs may improve existing-title recommendations; no JE new-title UI | Per-user *in-library* and optionally Seerr new-title |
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

`probe.py` separately exercises real `JellyfinEnhanced/jellyseerr/{user-status,search,discover/trending,request,movie/{tmdb}}` endpoints using **two distinct non-admin** identities. Requires a synthetic absent TMDb movie, linked permitted Seerr user and linked denied user. It verifies denial before posting, successful request, state transition, and continued Jellyfin library access. An `outage` mode checks Seerr failure without breaking Jellyfin library reads. Both modes require `MEDIA_EXPERIENCE_DISPOSABLE=1`. Local mock tests validate the probe contract, while the disposable Docker job now also exercises JE 12.16 running on real Jellyfin 12.4 against a strict synthetic Seerr API with two distinct non-admin users. Real Seerr 3.5.2 integration is also tested separately in `real_seerr.py`; no JE browser injection or WebKit test is claimed.

## Cross-stream integration requests (do not silently merge)

**plugin-runtime:** **Never install the official JE ZIP as a secure server-only plugin:** middleware-disable switches on the official build trigger legacy on-disk injection. Use only the reviewed pinned-source `patch_je_server_only.py` variant once an immutable, reproducible archive and digest are built/tested. Stage a secure XML config **before starting Jellyfin**, preserve already-enabled server-side Seerr settings across restarts, fail closed for corrupt/untrusted config, and keep JE XML owner Jellyfin/mode `0600` (it contains a second copy of Seerr's global administrative key). Integrate the existing secure `/data/internal/seerr.key` provider and transient admin password exchange; don't persist a new Jellyfin admin token or leak keys to the browser. Nix image/plugin installation, restart, rollback, allowlist, and release gates belong to 2.6.

**profiles:** Per-Jellyfin-user accounts with independent watch histories; import/link Seerr users by **Jellyfin user ID** (not username). Explicitly grant Seerr `REQUEST_MOVIE`/`REQUEST_TV` only to authorized accounts. JE's user import must stay OFF by default. Confirm every browser session using injected JE has **non-admin** Jellyfin token on an isolated origin; an iframe on HA's origin is not sufficient. Protect admin token in HA localStorage even if no script injection is active. Record the user status (`linked`, `unlinked`, `blocked`, `unreachable`) for diagnostics.

**Tizen:** Official Samsung client does not run JE web injections. Verify whether Reco+ API intercepting `/Items/Suggestions` improves native existing-library suggestions, with no claim of new-title Seerr cards. Sideloading a web wrapper requires a separate threat and UX review.

**release stream:** No JE-injection-enabled preview until admin-origin isolation + external secret controls + actual WebKit tests are green. Do not interpret this stream's mock tests or upstream unit suite as proof of live end-to-end functionality.

## Security-critical update: official JE script flag is insufficient

The upstream JE 12.16 `StartupService.EnsureScriptInjected()` invokes **legacy on-disk JavaScript injection** when `DisableScriptInjectionMiddleware=true`. Preseeded XML alone only disables request-time middleware; the startup task later writes the script into Jellyfin Web, despite that setting. Docker caught the regression **after** authenticating and configuring real Seerr. Official JE 12.16 must remain **excluded** from the 2.6 plugin allowlist.

We built a pinned-source server-only variant from upstream commit `321701a...` using [`patch_je_server_only.py`](../../../../media_stack/sso/experience/patch_je_server_only.py). It disables both injection middleware registrations, legacy on-disk `InjectScript()`, compiled injection defaults and direct JS/bundle serving. The latest patch also removes registered JS-bearing admin/user web pages, intentionally leaving server-side APIs only. CI uses a disposable positive control to prove that the *official* binary injects scripts after startup **even with identically sealed XML**. This is not a distribution-ready artifact: 2.6 owns reproducible build, pin/digest, startup ordering, identity/secret isolation, and rollback.

The full [security/integration contract](../experience-security-contract.md) is coordinated with 2.2 (PR #57), 2.6 (PR #60) and integration (PR #61). Shared HA-origin Jellyfin admin tokens remain an independent blocker to browser injection, and JE's XML contains a second copy of Seerr's powerful global key (must be readable only by the Jellyfin UID, mode 0600).

## Test state and blockers

- **21 local Python tests passed** for private-file handling, pin-locked source patch, pre-first-boot config, malformed XML/symlink/duplicate safeguards, permission-denial probes, outage and idempotence.
- CI [`44431531104`](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44431531104) **passed all five jobs**, including compiling the pinned source-patched JE 12.16 DLL against .NET 10, upstream Seerr authorization tests, real Jellyfin 12.4 load/restart, real Seerr 3.5.2 first-run/admin key/user linking, allowed/denied requests, trending discovery and persisted request state, negative secret checks, synthetic+real Seerr outage fallback, and unmodified upstream binary **positive-control injection despite sealed config**. Reco+ source algorithm suite passed **151/151**; it is not deployed.
- Follow-on CI [`44432258228`](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44432258228) passed both server-only compilation and Docker checks with direct JE script/bundle/admin JS endpoints returning 404. Latest CI additionally disables embedded admin/user HTML pages; refer to the latest branch check for that added gate.
- The *server-only* build intentionally exposes **no Jellyfin Enhanced browser discovery/request UI**. Its authenticated JE server APIs work; Seerr's separate UI remains the discovery/request surface until 2.2 provides a separate origin and non-admin Jellyfin Web identity.
- The new guarded `profile_seerr.py` matches 2.2's exact private `jellyfin.profiles.json` v1 format. It revalidates actual non-admin/non-disabled Jellyfin identities, links missing Seerr accounts only when `defaultPermissions==0` (Seerr's real default is REQUEST=32), requires root-private file state, refuses non-loopback APIs, leaves existing user grants untouched, and checks new accounts have **zero** permissions. **Real Seerr 3.5.2 CI run [`44436779129`](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44436779129) passed** import, idempotence, per-user request approval, immediate revocation via JE, and logout-independent outage. The helper is explicitly disposable-only for writes; a production invocation and trigger on profile creation require separate 2.2/2.6 integration review.
- Preboot plugin configuration now supports explicit Jellyfin UID/GID ownership (`--owner-uid 2105 --owner-gid 2100`), rejects unsafe symlinked parents and hardlinked XML, and seals the containing directory `0700` with XML mode `0600`. Docker CI independently checks UID `2105` can read the XML and UID `2106` in the *same* media group cannot. This is not yet wired into the managed Nix service startup; 2.6 owns that service ordering and restrictive umask.
- CI builds a distinct server-only DLL and records source patch provenance and SHA256. An added reproducibility gate rebuilds the same pinned source with `--no-incremental` and compares compiled DLL bytes; binary attestation is carried with the artifact to the disposable runtime job, before it can be loaded. This establishes within-run repeatability, **not** reproducibility on another machine or a signed production package.
- **Still blocked:** 2.6's installation of a reproducibly version-pinned/audited server-only artifact into the six-app Nix SSO image, native supervision/rollback with pre-start fail-closed config, browser token/origin isolation from 2.2, Android/iOS WebKit for any eventual browser-enabled JE, Tizen native rows, Reco+ runtime rankings/performance on distinct watch histories and actual end-user session flows. Do not release or install JE into live HAOS yet.
