# Subtitle stream status — 2026-11-19

**Owner:** `work/media-subtitles`, worktree `/data/workspace/haos-media-subtitles`.
**Coordination target:** `work/media-plugin-runtime`.

## Verified CI — 2026-11-19

- **PASS** both jobs of dedicated workflow: [run 44417792969](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44417792969), head `cb55449`.
- 20 Python tests, all 6 release artifact SHA256/ZIP checks, plus real disposable Jellyfin 12.4 container.
- Official Jellyfin Docker runtime loaded Open Subtitles 25, TheIntroDB 1.3.1, TMDb Box Sets 15 and FFmpeg Chromaprint; both full and forced external English subtitles indexed; unauthorized API calls denied; `/MediaSegments/{itemId}` returned 200 (zero segments expected without a known synthetic media identifier); plugin and API state remained healthy after complete container restart; media and sidecar checksums unchanged.
- Real Docker finding: random loopback host port was **reallocated on `docker restart`**. Smoke now re-reads and validates the port; the first iteration's false failure did not indicate broken Jellyfin plugin persistence.
- **Not verified:** TheIntroDB nonempty intro segment detection on an identified real episode, native Tizen/iOS UI skip button, real OpenSubtitles account/API downloads and 429 semantics, or the final six-service Nix image on the preview integration branch.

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

## 2.3 continuation — opt-in onboarding

- Implemented `media_stack/experiments/subtitles/onboarding.py` (real
  Jellyfin 12 APIs), safe `/data/options.json` + admin-password use,
  OpenSubtitles account validation, exact library allowlists, scoped subtitle
  policies, restricted TheIntroDB config and opt-in TMDb movie collections.
- New `test_onboarding.py` exercises plan/apply/idempotence, provider 429,
  zero mutations on preflight failure, secret handling, denied admin access,
  existing-setting preservation and malformed options.
- The disposable Docker fixture now tests actual library and plugin config
  updates, unchanged media, repeat apply, plugin and settings persistence
  after restart. No real provider credentials used.
- Live TheIntroDB API v4 queries resolved TVDB 81189 / TMDb 1396 to nonempty
  intro and credits timestamps; this does not prove a Jellyfin client button.
- 2.6 owns canonical manifest, Supervisor option schema, Nix command packaging
  and `configure.py` hook. Coordination request posted to PR #60. No updates
  to its exclusive files were made by this stream.
