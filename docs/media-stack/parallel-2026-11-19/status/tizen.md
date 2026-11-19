# Tizen stream progress — 2026-11-19

Branch: `work/media-tizen`. Do not deploy to any TV or live HAOS.

## Store observation and staging update (2026-11-19 afternoon AEDT)

- **Owner checked the actual Australian Samsung Q70A: Jellyfin does NOT appear in Samsung Apps.**
  This resolves the previously unknown Store availability; do not ask them to
  repeat the search. Sideloading is now the preferred path, pending explicit
  permission to touch Developer Mode/TV.
- Inspected Apps2Samsung v3.3.1 source and CLI. Its catalog contains standard
  Jellyfin 12.z WGT, plus older/experimental variants. Pinned matching
  Linux CLI SHA-256 `385cffe090e76ae956160fc20bef339608e7564dd404e793b4f95616ae448375`
  and community-built `2026-11-19-0320/Jellyfin-12.z.wgt` SHA-256
  `9ea4960ca90b525e346c502b8cf4ee434d13cef29188249baefef08a36572386`.
  WGT passes read-only inspection, not TV playback or signature validation.
- New `media_stack/experiments/tizen/{SIDELOAD.md,prepare-offline.sh}` allows
  repeatable artifact staging **without connecting to the TV**; approved
  installation is a separate activity.

## Findings

- Real HA evidence (2026-11-19): `samsungtv:c343`, loaded `ViewWho
  (QA75Q70AAWXXY)`; model QA75Q70A / Samsung 2021 Q70A, mapped by Samsung
  to Tizen 6.0. HA does not expose firmware, installed app/version or AU store
  listing. No network probe, sideload, Developer Mode or TV change performed.
- Jellyfin officially launched Tizen 6+ Store client in May 2026; model group
  qualifies, but AU store listing is **confirmed absent** on this TV; Apps2Samsung
  with audited WGT as optional fallback.
- Examined upstream `jellyfin-tizen` at immutable SHA
  `31408c121e34e73c9f50c4e201c05e95140675df` and Jellyfin Web
  `release-12.z` Quick Connect + media segment sources. Adapter has `getPlugins`
  returning `[]`: Jellyfin Enhanced browser injection/Seerr request UI will
  not automatically run in official packaged client.
- **Blocking live pairing:** `media_stack_sso/config.yaml` explicitly disables
  Jellyfin native `8096/tcp` by default. Needs owner-approved LAN network
  setup; HA ingress URL is not usable as TV server URL.
- Prior native Quick Connect Docker test is useful but *not* a Samsung TV test.
  2026-11-19 acceptance matrix and device test plan in
  `media_stack/experiments/tizen/{compatibility.md,README.md}`.

## Implementation/testing

- Offline upstream native-shell mock contract (`verify-shell.cjs`) passes with
  pinned upstream source; covers remote events, UHD screen, flags, plugin list,
  identity and device metadata (no physical device claim).
- Read-only WGT inspector (`inspect_wgt.py`) with SHA-256, Tizen minimum API,
  manifest privileges/origins, archive path and zip-bomb guard. Ten synthetic
  unit tests pass. Also inspected a **community-built**
  12.z WGT (10.8 MB, 1,252 files, SHA-256
  `1006eca0be0560668a66d26d16c853135fcac22eed770a79c204d36858842c55`)
  from release `2026-11-18-2123`. Not an official Store WGT and not deployed.
- Isolated `.github/workflows/media-tizen.yml` pins upstream commit and tests
  both independently on GH Actions. **Verified success:**
  [run 44412423616](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44412423616),
  all steps `success`, 2026-11-19. Main implementation commit `90fa69f`.

## Stream interfaces and requests

- `profiles`: Keep TV QC on **least-privileged per-person user**. Please expose
  which user paired, revocation/switch and ensure user choice cannot be
  spoofed. Ready for deferred TV-side acceptance tests.
- `subtitles`: Include standardized short SRT/ASS/PGS samples and media segment
  fixtures; differentiate stock native media-segment actions from injected
  Intro Skipper DOM.
- `experience`: Official Tizen WGT contains bundled web assets, not HA's
  injected Enhanced JS. Server-side recommendation order can propagate;
  native Seerr new-title request UI not established.
- `plugin-runtime`: Keep port 8096 optional/LAN-only; expose native endpoint
  onboarding + first-run eligibility diagnostics without privileged bypass.

## Remaining/blocked

- Store absence confirmed on actual TV. Installed app/firmware remain unverified.
- Real remote navigation, codec, subtitle accuracy, intro seek, history,
  multi-user and certificate/HTTPS tests require explicit TV testing consent.
- This stream has not changed preview Jellyfin runtime, authentication broker,
  TV settings or actual HA installation; no upstream fork or WGT build needed.
