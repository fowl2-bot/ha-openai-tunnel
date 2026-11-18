# Stream: Samsung Tizen Jellyfin client — native first, sideload only if needed

**Branch:** `work/media-tizen` · **Worktree:** `/data/workspace/haos-media-tizen` · **Owner:** this stream only

## Key correction

Jellyfin reported **official Samsung Tizen Store availability for Tizen 6+** on 2026-05-24: https://jellyfin.org/posts/state-of-the-fin-2026-05-24/ . Tizen 5 and earlier can still sideload Jellyfin's `.wgt`: https://github.com/jellyfin/jellyfin-tizen . Do **not** presume sideloading is required or magically adds Jellyfin Enhanced's server-web scripts to the packaged TV client.

The current actual Samsung TV model, Tizen version and installed app have **not** been established. HA search for `Samsung`/`TV` returned no identifiable TV at handover time. Prior work also considered Tizen native client vs custom alternative. First get model/version via HA attributes or passive LAN/device inventory, with no disruptive commands.

## Goal

A great **remote-control** Jellyfin playback experience on the existing TV: discovery where possible, continue watching, users/profiles, Quick Connect, correct subtitles, direct play/transcode, media segments/skip intro. Minimum setup and no passwords typed on TV. Sideload only to address a specific proven deficiency.

## Research and implementation steps

1. Establish TV model, firmware, Tizen API version, whether official store Jellyfin is available and its version. Test official app first; capture evidence/quirks, not just store listing.
2. Make client feature table: Quick Connect, native auth against Jellyfin 12.4, separate profiles, library browsing, in-library recommendations, **new-title Seerr request UI**, subtitle/audio controls, intro/credit skip button vs MediaSegments API, HTTPS/LAN reachability, playback resume/tracking, codec support.
3. Distinguish plugin categories: server-side metadata/API/recommendation data can help TV clients; injected web JavaScript (Jellyfin Enhanced, Seerr request pages) usually does not flow into the WGT bundle. Verify against actual client source.
4. Compare: official Samsung store app; official `jellyfin-tizen` built via Tizen Studio (requires device IP/cert and signed WGT); third-party TizenBrew web-client route only as researched fallback. Inspect licensing, security, API version, developer-mode steps and rollback. Do not sideload any app onto the real TV without a clear user deployment go-ahead.
5. Prefer upstream PRs/feature flags to a permanent fork. If custom client implementation is truly necessary, create reproducible build/CI artifact + host-side UI/logic tests in branch; **no device deployment yet**. Avoid extending Home Assistant privileged ports.
6. Coordinate Tizen compatibility evidence with experience, subtitles and profiles streams.

## Ownership

Own `media_stack/experiments/tizen/` and `status/tizen.md`, independent client build pipeline only if justified. Do not edit Jellyfin server plugin runtime or auth broker; no TV reboot, app deletion, developer-mode toggle or sideload without explicit testing phase. Publish a compatibility matrix and recommended deployment path.
