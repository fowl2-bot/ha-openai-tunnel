# Subtitle stream status — 2026-11-19

**Owner:** `work/media-subtitles`, worktree `/data/workspace/haos-media-subtitles`.
**Coordination target:** `work/media-plugin-runtime`.

## Delivered in branch

- Pinned, HTTPS SHA256-verified catalog for OpenSubtitles 25, TheIntroDB 1.3.1,
  Intro Skipper 12.0.6, TMDb Box Sets 15, Fanart 15, TVDB 24. Upstream release
  archive checksums independently confirmed. Intro Skipper release is DLL-only.
- Opt-in, non-mutating configuration planner for subtitle languages/variants,
  ranked providers, guarded intros, and nondestructive metadata policy.
- Bazarr option describes service isolation, exact Sonarr/Radarr private key
  references, same shared `/media/media-stack` paths (no remapping), no port
  exposure, and required subsequent runtime integration. Not started/packaged.
- Real Jellyfin 12.4 Docker acceptance script and synthetic movie/subtitle
  fixture, plus standalone API/security mock tests. Workflow at
  `.github/workflows/media-subtitles-experiment.yml`.
- Security: unauthorized API rejection, API token local-only probing,
  provider 429/401/503 contract tests, strict ZIP identity/sha/safe extraction,
  no inline credentials or auto-scan. No HAOS installation touched.

## Integration instructions

Plugin-runtime can take `media_stack/experiments/subtitles/catalog.json` and
`plan.py`'s output as the reviewable input to its declarative installer. **Do
not** enable all plugins by default. Start with opt-in OpenSubtitles + TheIntroDB
+ Box Sets; intro skipper only after Nix FFmpeg Chromaprint preflight + CPU cap.

Before release: actual six-service **Nix** Docker run, provider with temporary
external test credentials (including 429), client playback, metadata update
idempotence, Jellyfin plugin config auth, secret injection and rollback.
Tizen stream owns skip-control validation on Samsung; profiles stream owns
per-user settings. No credentials copied into the browser.

Pinned Nix source audit found Jellyfin FFmpeg 8.1.3-2 via `ffmpeg_8-full`
with Chromaprint enabled by default; actual OCI binary preflight is still required.
Plugin-runtime PR #60 has been notified of the matching OpenSubtitles/Box Sets
SHA256 pins and the optional IntroDB release.

Full research/commands: `media_stack/experiments/subtitles/README.md`.
