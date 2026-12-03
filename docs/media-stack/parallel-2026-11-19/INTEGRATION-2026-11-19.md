# Coordinated integration pass — 2026-11-19 AEDT

**Integration branch:** `work/media-integration-2026-11-19` (independent worktree `/data/workspace/haos-media-integration`). **Do not use this as a release candidate before full CI, review, plugin security fixes and real device validation.** All six owner branches remain unchanged.

## Latest verified integration status — 2026-11-19 14:46 AEDT

- **Integration PR [#61](https://github.com/fowl2-bot/ha-openai-tunnel/pull/61) remains draft; CI GREEN on commit `c6ecfe5`.** [Actions run 44443568831](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44443568831) passed the real pinned-plugin six-service Nix/Docker startup, first-run provisioning, actual *second* startup/reprovisioning, Quick Connect, Alice/Bob watched-state separation, root-protected plugin DLLs, HA Web non-admin token broker and full iOS WebKit ingress. All independent books/subtitles/Tizen/JE security-contract and repo workflows passed at that commit. **No image release/publish or live HAOS/device change.**
- Regressions resolved in integration: qBittorrent QSettings omits or normalizes persistent preferences; no `grep` binary exists in the minimal Nix image; Jellyfin needs to create runtime plugin-icon PNG files but cannot replace root-owned DLLs. The pinned manager narrowly allows Jellyfin-owned icon PNGs and validates all DLL hashes; plugin root is root:media sticky `01770`. Owner #60 independently achieved green Docker/restart/WebKit CI; its newer safe qBittorrent parser and startup retries are merged here.
- Latest **2.4 Tizen** check-in `18c43f9` now merged (not yet revalidated in *combined* CI): owner confirmed Jellyfin is absent from the actual Australian Q70A Apps Store. [Offline sideload handoff](../../../media_stack/experiments/tizen/SIDELOAD.md) and pinned Apps2Samsung/WGT hashes were added. The Tizen owner workflow [44453273068](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44453273068) passed. No contact with, signing for, or change to the TV.
- Current owner branch tips last checked 14:46 AEDT: #55 `1c6f794`, #57 `4c55d19`, #59 `5308521`, #56 `18c43f9`, #58 `d7408d2`, #60 `d52a361`. The next parallel tasks were requested but streams 2.1, 2.2, 2.3, 2.5 and 2.6 had not yet pushed new implementation since their previous check-ins. Do not duplicate their active ownership.
- **Outstanding real functionality** (not hidden by green CI): (1) opt-in, source-attested server-only Jellyfin Enhanced package integration into SSO image and secure per-user Seerr adapter; (2) explicit, trusted mapping between HA Web identity and native Jellyfin household profiles to unify watch history; (3) Books library provisioning and actual BookPlayer iOS acceptance; (4) subtitles/intro plugin enrollment and real provider/episode checks; (5) reviewed device-approved Samsung WGT sideload/playback. JE browser JS injection remains **off**. Stable/preview share `/media/media-stack/` and must not run simultaneously.

### Historical snapshot below

The remaining sections record the **initial** stream handoff and contain previously unresolved blockers from earlier in the day (now superseded by the status above). Do not treat the historical CI failures, Store availability uncertainty or admin-token exposure notes as the current state.

## Verified check-in and scope

| Stream | Draft PR | Verified owner-stream result / remaining gap |
| --- | --- | --- |
| experience | #55 | JE 12.16 loaded in real Jellyfin 12.4 + synthetic Seerr, denied/permitted user paths and outage tested; real Seerr 3.x and injected WebKit UI deliberately not verified |
| profiles | #57 | CI 44415443261 successful, including native Alice/Bob Quick Connect, separate watched status and WebKit; no device or browser token isolation fix |
| subtitles | #59 | CI 44417792969 successful, OpenSubtitles/TheIntroDB/Box Sets real Jellyfin runtime; actual provider downloads, nonempty intro segment and TV skip UI not tested |
| Tizen | #56 | CI 44412423616 successful for offline model/WGT/client probes; HA model QA75Q70AAWXXY (2021 Q70A, Tizen 6) eligible for store app in principle; installed app and Australian listing unknown |
| BookPlayer | #58 | CI 44414365933 passed real Jellyfin 12.4 book fixture, non-admin QC/chapters/download and persisted server progress; BookPlayer real iOS/CarPlay and client read-back not verified |
| plugin-runtime | #60 | **CI 44417315580 failed** *after* six-app provisioning, Seerr key, Jellyfin Playback Reporting active, native Quick Connect. The test's `docker restart` is followed by a stopped container; previous version waited 120s then issued `docker exec`, obscuring cause. Need inspect Docker exit/OOM/logs before claiming production readiness |

## What was combined

- Merged branches (no rebases or changes to owner worktrees): plugin-runtime, profiles, subtitles, books, Tizen, experience. The only textual conflict was `media_stack/sso/smoke-test.sh`: retained both plugin selection/restart verification and profiles' synthetic movie/individual watch-history checks.
- Combined smoke test now tests both Alice/Bob native profile isolation **and** plugin+profile persistence after container restart. If restart fails, emit container exit status, OOM flag and redacted recent logs immediately, rather than a generic "container not running" after two minutes.
- Local checks: `python3 -m unittest discover -s media_stack -p 'test_*.py' -q` **83 passed**; books **6 passed**; subtitles **20 passed**; Tizen **10 passed**; `bash -n media_stack/sso/smoke-test.sh` passed. Full disposable Docker, Nix and WebKit must be tested on Actions; DawnHA shell itself has no Docker/Nix.

## Immediate coordination and gating

1. **Plugin-runtime owner:** Fix [#60](https://github.com/fowl2-bot/ha-openai-tunnel/pull/60) restart failure independently. Capture `docker inspect` state, plugin-manager boot logs, container exit code/OOM flag, then address the root cause (not simply skip persistence test). Rerun the full CI, including WebKit; preserve root-owned private Seerr key and offline plugin pin tests.
2. **Profiles owner:** [#57](https://github.com/fowl2-bot/ha-openai-tunnel/pull/57) latest CI passed. Review API-level security and prepare that change for merge. **New follow-up task**: remove Jellyfin **admin bearer** from HA shared-origin Web storage; design an isolated origin and per-person non-admin web session before permitting JE injection. A profile dropdown alone does *not* solve web token exposure.
3. **Experience and plugin-runtime owners:** JE `DisableScriptInjectionMiddleware=false` on first startup; the post-start adapter is too late. Keep JE installation disabled (even "server only") until safe **pre-start** injection disable or isolated origin is demonstrated. Reco+ is not yet a production default, and JE requests must use least-privileged per-user Seerr permissions instead of exposing the global key.
4. **Subtitle owner:** Proposal for opt-in OpenSubtitles + TheIntroDB + Box Sets via plugin-runtime's pinned manifest; no unconditional intro scans. Next meaningful acceptance: actual nonempty segment with identified episode, forced language/rate-limits, runtime Jellyfin 12 Nix image.
5. **Books owner:** Simple opt-in Books library path/provisioning, with BookPlayer native Quick Connect using per-person Jellyfin user. Prove server progress read-back in the actual iOS app before claiming multi-device resume. No default Audiobookshelf.
6. **Tizen owner:** Official Samsung store Jellyfin first; device model is Tizen 6. A real TV acceptance checklist needs a user-approved testing stage and LAN-only port 8096. No sideload just to get web-injected requests; native client Web bundle does not inherit server-hosted JS.
7. **Integrator:** Fix integration-specific failures without mutating owner branches. Keep all experimental plugins **opt-in**, default `plugins: []`, no live HAOS, TV or stable media app changes. Only after complete clean Actions: review compatibility, release an **immutable** incremented preview tag and optionally propose explicit device acceptance.

## Known integration security risks

- HA-origin Jellyfin admin localStorage token; no untrusted web injection permitted.
- Seerr global API key should remain root-private, never rendered in browser or passed to a viewer. A server-side bridge is privileged and needs per-user authorization.
- Running stable and preview concurrently can collide via shared `/media/media-stack/`; do not do so.
- Native Jellyfin `8096/tcp` remains disabled by default; enabling it is not permission to expose unencrypted HTTP to the internet.
