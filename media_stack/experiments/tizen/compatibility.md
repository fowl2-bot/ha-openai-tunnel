# Tizen client compatibility evidence — 2026-11-19

**Evidence rules:** `source` = documented/in upstream source; `bench` = offline
mock/unit test; `device` = verified on physical TV; `unknown` = cannot conclude.
No `device` evidence yet. **TV:** Samsung QA75Q70AAWXXY / Q70A, Samsung 2021
Tizen 6.0 *model group* (the *installed* firmware not known). HA `ViewWho`
`samsungtv` integration loaded; HA does not expose the software build.

**Source pins:** `jellyfin/jellyfin-tizen@31408c121e34e73c9f50c4e201c05e95140675df`
(`tizen.js`, `config.xml`, MPL-2.0); Jellyfin Web `release-12.z` observed at
`8bc18bab760b8d849567edeac17f533e4c7aa1cb` on 2026-11-19. The Samsung
store WGT and what `jellyfin-web` revision it bundles **cannot be inferred**
from these branches. Different installers and older app releases may differ.

| Feature | Evidence | Official store Tizen expectation / limits |
| --- | --- | --- |
| Model eligibility | source | Samsung [QAQ70 model group](https://developer.samsung.com/smarttv/develop/specifications/tv-model-groups.html) is 2021 Tizen 6.0; [Jellyfin Store launch](https://jellyfin.org/posts/state-of-the-fin-2026-05-24/) targets Tizen 6+; AU store listing **confirmed absent by owner on 2026-11-19** |
| TV install/build revision | unknown | Must check TV Apps UI; upstream `config.xml` `version=0.1.0` is not a reliable actual Store app version |
| Remote navigation | bench | Tizen adapter registers play/pause/stop/seek/track keys and selects `tv` layout; physical remote and focus behaviour still untested |
| Quick Connect | source, unknown | Jellyfin Web 12 `src/hooks/useQuickConnect.ts` and `src/apps/legacy/routes/quickConnect/index.tsx` contain QC handling; whether Store WGT includes matching built web files and triggers QC UX is untested; native app must use 8096 reachable API |
| Separate profiles | source, unknown | Separate **Jellyfin** accounts can isolate viewing; no proof native store client provides one-click household profile picker; pairing work owned by profiles stream; [Bonfire variant](https://github.com/Apps2Samsung/tizen-community-packages) changes client and warrants review |
| Library browse + continue watching | source, unknown | Packaged Jellyfin Web frontend normally supplies library/home/play-state; playback/session on this TV untested |
| Per-user in-library recommendations | source, unknown | Server-generated library items/rankings may surface to authenticated users; plugin-specific layouts/actions must be checked |
| Seerr new-title discovery / request UI | unknown | **Not established** in Store WGT; installed HA Jellyfin Enhanced scripts or embedded Seerr pages do not automatically inject into a packaged TV client; use Seerr web/phone unless verified |
| Jellyfin Enhanced UI | bench | Official `window.NativeShell.getPlugins()` returns `[]`; native client does **not** load HA-hosted Jellyfin Web injection by default; a custom WGT would require explicit code/bundle modification, not simply enabling a server plugin |
| Subtitles | bench, unknown | Adapter advertises `subtitleappearancesettings`, `subtitleburnsettings`, `enableSsaRender`; real subtitle formats, selection, sync and burn-in vary by stream, subtitle type, Jellyfin Web version and Samsung player; [upstream issue #423](https://github.com/jellyfin/jellyfin-tizen/issues/423) |
| Audio stream selection | source, unknown | Player controls in Jellyfin Web; exact codec and track switching require device tests |
| Intro/credit skip | source, unknown | Jellyfin Web `release-12.z` `mediaSegmentManager.ts` calls `/MediaSegments` via SDK and offers seek/skip actions if server `HasSegments` and user settings enabled; Store bundle and real seeking not verified; [issue #425](https://github.com/jellyfin/jellyfin-tizen/issues/425) reports keyframe seeking inaccuracies |
| H.264/AAC video | unknown | Sensible initial smoke sample, not an empirically verified combination on this TV/client |
| HEVC 10-bit/HDR/Dolby audio | unknown | Hardware and media source dependent; verify direct play vs remux/transcode with actual test files and logs; do not assert blanket format support |
| MKV/SSA device flags | bench | Adapter passes `enableMkvProgressive:false` and `enableSsaRender:true`; these are client hints, not proof that all MKV and ASS formats direct-play |
| HTTPS and local API | source, unknown | SSO preview exposes 8096 **disabled by default**; no native device can use HA admin ingress directly; need separately approved LAN endpoint or trusted reverse proxy with native Jellyfin auth |
| History/resume | source, unknown | Standard Jellyfin per-user session/reporting API is available; test on TV, not just server Docker native token smoke |
| Exact TV firmware, installed Jellyfin version | unknown | Store search confirmed negative, HA exposes model but no software version; do not probe/change TV without explicit device test authorization |

## Why native Tizen web differs from HA browser

Official [`jellyfin-tizen/tizen.js`](https://github.com/jellyfin/jellyfin-tizen/blob/31408c121e34e73c9f50c4e201c05e95140675df/tizen.js)
sets `window.NativeShell`, whose `getPlugins()` **returns an empty array**.
[`gulpfile.babel.js`](https://github.com/jellyfin/jellyfin-tizen/blob/31408c121e34e73c9f50c4e201c05e95140675df/gulpfile.babel.js)
bundles Jellyfin Web files into the WGT; it doesn't request server-hosted JS
assets via HA ingress. Server-side metadata and APIs are shared, browser DOM
customisation is not. A packaged Jellyfin Web revision must be compared to the
server's actual Jellyfin 12.4 API; upstream recommends matching versions.

The official Tizen source manifest's `required_version=2.3` is the minimum
Tizen API requested by that source, **not** the minimum Store support year or
a declaration that the Store binary works on Tizen 2.3.

## Risks and decision

Store client unavailable on actual Australian TV (owner observation, 2026-11-19), no permanent fork. Apps2Samsung is attractive if **AU
listing really absent**; third-party installers necessarily handle package
signing and local TV developer access. Source audit, pinned binary hash,
controlled certificate storage, on-device approval and rollback are required.
Moonfin/JellyLean and TizenBrew are experiment paths, not prerequisites. Even
a perfectly audited web asset cannot prove hardware decoding, certificate
trust or a remote UX without on-device testing.

**Follow-up requests to other streams:**
- `profiles`: per-person HA-selected QC flow, a non-admin device user, revoke,
  no admin token, switching acceptance tests.
- `subtitles`: intro/credit segment provider/flags and SRT/ASS/PGS fixtures;
  do not assume an injected Intro Skipper button appears in stock Tizen.
- `experience`: surface only server-side recommendation data on Tizen;
  new-title Seerr actions remain phone/browser until native UI verified.
- `plugin-runtime`: keep native API 8096 opt-in; document no HA ingress
  substitution, no extra privileged or public ports.
