# Stream: automatic subtitles, metadata and intro skipping

**Branch:** `work/media-subtitles` · **Worktree:** `/data/workspace/haos-media-subtitles` · **Owner:** this stream only

## Goal

Correctly managed subtitles, optional intro/credit skipping and reliable metadata with low CPU use. Existing six-app stack has **no Bazarr** or automatic subtitle provider configured, and current Jellyfin 12 already has library metadata and resume capabilities.

## Relevant prior art

- Jellyfin official OpenSubtitles plugin (per-library language control): https://jellyfin.org/docs/general/server/plugins/
- Bazarr integration with Sonarr/Radarr: https://wiki.bazarr.media/Getting-Started/How-Bazarr-Connects-to-Sonarr-and-Radarr/ ; Jellyfin optional refresh integration: https://wiki.bazarr.media/Additional-Configuration/Jellyfin/
- Intro Skipper: https://github.com/intro-skipper/intro-skipper ; Jellyfin 12 native MediaSegments and FFmpeg Chromaprint requirement: https://github.com/intro-skipper/intro-skipper/wiki/Troubleshooting
- TheIntroDB: https://github.com/TheIntroDB/jellyfin-plugin — server-side segment data, online dependency and TVDB/TMDb matching.
- Official TMDb Box Sets, Fanart and TVDB metadata, optionally SmartCovers for books.

## First meaningful deliverables

1. Compare **OpenSubtitles-only** (least packaging) versus **Bazarr optional seventh service**: ability to download missing English/forced subtitles, non-English preferences, timing/quality, library rescans, network/API keys and whether Sonarr/Radarr path mapping survives shared `/media/media-stack`. Avoid adding Bazarr just because other stacks do.
2. Prototype provider with synthetic/rights-cleared video and subtitle fixtures in disposable Docker. Test forced vs full subtitles, language matching, rate-limit failures, cache, restart and idempotence. Original files must not be overwritten unexpectedly. No external provider secret in a frontend.
3. Compare Intro Skipper locally detected segments vs TheIntroDB online segments. Verify Jellyfin 12.4 plugin binaries, licensed source and available Nix FFmpeg/Chromaprint. Measure CPU/storage on representative files; *do not* schedule unrestricted scans on Raspberry Pi / 8-GB CPU-only home lab.
4. Test segment discovery through Jellyfin API, then identify native iPhone/Samsung client behaviour via Tizen stream. Do not confuse "segment exists" with "TV shows Skip Intro".
5. Identify safe default metadata providers (TMDb, TMDb Box Sets, Fanart, TVDB); honour metadata preference and avoid destructive re-fetch for existing libraries. No blanket external API scraping without rates/keys.
6. Deliver test fixtures, a ranked choice and an opt-in configuration interface for plugin-runtime to package. No unconditional changes to six-service startup.

## Ownership and exit criteria

Own `media_stack/experiments/subtitles/`, fixtures/tests, `status/subtitles.md`; do **not** concurrently modify `flake.nix` or preview manifest. API keys must come from credential-map contract; no copying to repo. CI must test negative provider response and unauthorized API/port access. Stable installation remains untouched.
