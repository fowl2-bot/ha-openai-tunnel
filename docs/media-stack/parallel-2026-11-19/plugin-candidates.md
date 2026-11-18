# Jellyfin 12.4 plugin and integration shortlist (prior art, 2026-11-19)

**Not an installation plan or verification of binary compatibility.** This is an investigation shortlist based on official Jellyfin documentation, upstream repositories, recent release notes and the specific Media Stack architecture. Exact published plugin version, hash, server API target, licensing, hardware demands, security and Tizen client behaviour must be confirmed in disposable Docker images before use. Jellyfin **12 is not ABI-compatible with 10.11 plugins**: https://jellyfin.org/posts/jellyfin-release-12.0/

Priority levels: **P0** deliver compelling experience; **P1** strong additions; **P2** conditional/niche; **Defer** not appropriate for default packaging.

## Experience and requests

| Candidate | Priority | Why / decision test | Caveats |
| --- | --- | --- | --- |
| [Jellyfin Enhanced](https://github.com/n00bcodr/Jellyfin-Enhanced) | P0 | Existing server plugin integrates **Seerr searches/requests/issues/recommendations**, calendar and *arr progress; investigate current 12.x build in disposable SSO image | Seerr URL + API key, user mapping/permission check; web enhancements do **not automatically carry to packaged Tizen client**; compare 12 Modern Layout |
| [Home Screen Sections](https://github.com/IAmParadox27/jellyfin-plugin-home-sections) | P1 | Custom home rows for library and recommendation providers; current upstream lists Jellyfin 12 fixes | Extra complexity; verify embedded HA web and client behaviour |
| [Reco+](https://github.com/crocodile13/jellyfin-plugin-recoplus) | P1 trial | Per-user recommendations replace native suggestions; optional Seerr cards, native TV gets **in-library recommendations only** | Young project, author's small-household calibration, 12.2–12.4 tested, license GPL-3.0; evaluate against Helper and baseline; don't deploy both blindly |
| [Jellyfin Helper](https://github.com/JellyPlugins/jellyfin-helper) | P1 alternative | Jellyfin 12.4+ per-user Discovery, Seerr/Trakt integration, watch analytics; some dry-run management tools | Broad privileges/feature surface incl cleanup; keep destructive tasks off, evaluate resource load & permissions; not a default duplicate of Reco+ |
| [Jellyfin Plugin Pages / Custom Tabs](https://github.com/n00bcodr/Jellyfin-Enhanced) | P2 enabling dependencies | Provide pages/tabs for JE where needed (per its compatibility docs) | Only add if selected JE features require them; more injected web UI may affect CSP/HA origin |
| [File Transformation](https://github.com/IAmParadox27/jellyfin-plugin-file-transformation) | P2 dependency | Supports optional web customisations/skip-button timing, not necessarily required by JE itself | Injected JS/CSS; version pin, CSP and upgrade compatibility |
| [Media Bar Enhanced](https://github.com/IAmParadox27/jellyfin-plugin-mediabar) | P2 | Netflix-like hero/recommendations; assess overlap with existing native Jellyfin layout and Home Sections | Competes for home layout and client compatibility; avoid plugin pile-up |
| [Clean Jellyfin](https://github.com/TitoPrausee/clean-jellyfin) | Defer | Netflix-style custom web layout | Another unverified middleware injection layer; overlap and fragility |

## Playback quality and history

| Candidate | Priority | Why / decision test | Caveats |
| --- | --- | --- | --- |
| [Playback Reporting](https://github.com/jellyfin/jellyfin-plugin-playbackreporting) | P0 optional | Official history/analytics of actual playback events, distinct from built-in Continue Watching/resume state | History retention/privacy, performance; separate viewer profiles first to avoid shared history |
| [OpenSubtitles](https://jellyfin.org/docs/general/server/plugins/) | P1 | Official per-library automatic subtitle download; simplest first pass | Account/provider credentials/rate limits; language prefs and writable media path |
| [Bazarr](https://www.bazarr.media/) | P1 alternative/complement | Full subtitle automation integrated with Sonarr/Radarr, optional Jellyfin refresh | Another service, separate state, needs Sonarr/Radarr keys and file access, provider setup; benchmark against plugin-only approach |
| [Intro Skipper](https://github.com/intro-skipper/intro-skipper) | P1 selective | Server-side detection yields native Jellyfin MediaSegments for supported clients; no web modification required | Fingerprinting/FFmpeg chromaprint CPU load; Tizen button varies; verify version-specific ffmpeg |
| [TheIntroDB](https://github.com/TheIntroDB/jellyfin-plugin) | P1 alternative | Reuses online shared timestamps for intros/recaps/credits; light local CPU | Network/source dependency, metadata identification/coverage, privacy, segment correctness; compare with Intro Skipper before choosing |
| [Trakt](https://jellyfin.org/docs/general/server/plugins/) | P2 opt-in | Watch sync and recommendations, useful for multi-device outside Jellyfin | External account, privacy, conflicts with internal history; do not force cloud sync |
| [Webhooks](https://jellyfin.org/docs/general/server/plugins/) | P2 | Events to Home Assistant/notifications, possible activity automation | No public URL/credential leakage; redundant with native HA integrations if already working |

## Metadata and housekeeping

| Candidate | Priority | Why / decision test | Caveats |
| --- | --- | --- | --- |
| [TMDb Box Sets](https://jellyfin.org/docs/general/server/plugins/) | P1 | Groups movie collections automatically | Library scans can be expensive; test idempotence |
| [Fanart](https://jellyfin.org/docs/general/server/plugins/) | P1 | More artwork and backdrops | External requests and provider key/quota; ensure no overwrites of curated artwork |
| [TheTVDB / TMDb metadata](https://jellyfin.org/docs/general/server/metadata/) | P1 for TV identification | Some segment plugins rely on TVDB IDs or TMDb matching | Keys, source licensing, provider preference; don't blindly replace current metadata |
| [SmartCovers](https://github.com/GeiserX/smart-covers) | P2 books | Fallback embedded and external artwork for books/audio | Test Jellyfin 12 book model and BookPlayer before adding |
| [WhisperSubs](https://github.com/GeiserX/whisper-subs) | Defer | Local subtitle generation when none exist | Expensive CPU/no GPU; privacy of cloud alternatives; prefer text/provider subs first |
| [Merge Versions](https://github.com/danieladov/jellyfin-plugin-merge-versions) | P2 | Detect/group duplicate editions | Automated grouping can misidentify distinct cuts; no automatic mutation by default |
| [Themes / skin manager / Themerr](https://jellyfin.org/docs/general/server/plugins/) | Defer | Personalization | Not central to easy onboarding; may conflict with JE and Tizen |
| AniDB, AniList, Shoko/Shokofin | P2 only if anime collection | Better anime identity/metadata | Complexity and duplicate metadata providers; no reason to install by default |
| [AudioMuse-AI](https://jellyfin.org/docs/general/server/plugins/) | Defer | Music similarity | Outside current movies/TV/books priority and CPU budget |

## Critical conclusions

- **Installing more plugins is not necessarily better**: prefer a minimal, reliable default set and opt-in optional integrations. Record first-run times, memory footprint, restart behaviour, plugin security/per-user permissions and upgrade rollback.
- **Server plugin != client plugin**. Changes to Jellyfin's API, segment data and library metadata often benefit native clients; JS injected into the server-hosted Web UI may **not** show in the Samsung store app or sideloaded WGT, which bundles Jellyfin Web. Verify rather than infer.
- **No separate recommendations engine until profiles**: a single `Media Stack Viewer` currently combines everybody's history.
- With the configured **CPU-only home lab**, enable any fingerprint/transcode/ML workload conservatively.
- Current JE docs: https://n00bcodr.github.io/Jellyfin-Enhanced/12.16/getting-started/compatibility/ ; https://n00bcodr.github.io/Jellyfin-Enhanced/12.16/seerr/seerr-settings/
- Jellyfin's authoritative plugin catalog: https://jellyfin.org/docs/general/server/plugins/
- Jellyfin Helper notes 12.4+ and .NET 10: https://github.com/JellyPlugins/jellyfin-helper
- Reco+ notes 12.2–12.4 and in-library-only TV ranking: https://github.com/crocodile13/jellyfin-plugin-recoplus
- Intro Skipper Tizen/FFmpeg caveats: https://github.com/intro-skipper/intro-skipper/wiki/Troubleshooting
- BookPlayer version history (Quick Connect and Jellyfin 12 fixes in Oct–Nov 2026): https://apps.apple.com/app/bookplayer/id1138219998
- Tizen store availability for 6+: https://jellyfin.org/posts/state-of-the-fin-2026-05-24/
