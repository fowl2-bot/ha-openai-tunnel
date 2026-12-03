# Subtitle, skip-segment and metadata experiment (Jellyfin 12.4)

This is the **`work/media-subtitles` research and integration contract**, not a
production installer. It never alters live HAOS, starts a seventh process, or
installs a plugin in the shipping six-app image. The separate `work/media-plugin-runtime`
stream owns artifact placement, permissions, rollback, secret injection and
startup sequencing. All enhancements are **opt-in** until those tests pass.

## Ranked choices

| Goal | Choice | Why / risk |
| --- | --- | --- |
| Baseline missing subtitles | **Official Open Subtitles 25** (opt-in) | Lowest operations cost, supports library download settings, no seventh service. Needs an OpenSubtitles.com account and its own quota/rate limits. Test real provider credentials, language matching and 429 handling before enabling downloads. |
| Full subtitle management | **Bazarr, optional seventh service** | Best controls for forced vs full vs SDH, language profiles, scoring, upgrade/sync, manual corrections and Radarr/Sonarr import; unlike a simple Jellyfin plugin, it persists sidecars for multiple clients. Additional service/admin surface; needs *arr API keys from existing `/data/internal`, subtitle provider accounts and writeable media. |
| Lightweight intro/recap/credit segments | **TheIntroDB 1.3.1** (opt-in) | Jellyfin 12 MediaSegments without compute-heavy scans; GPL-3; queries an external service, may have missing or wrong timestamps and shares media identifiers. Never auto-skip for users without confirmed client support. |
| Fully offline detection | **Intro Skipper 12.0.6** (manual trial only) | Can compute segments locally. Requires Jellyfin FFmpeg **with Chromaprint** and enough CPU; image compatibility and Nix FFmpeg not verified. Limit concurrency to 1, manual tiny-library scan, no automatic catch-up, and record CPU/storage before wider use. |
| Movie collections | **Official TMDb Box Sets 15** (opt-in) | Version 15 targets Jellyfin 12.1+; no blanket media re-identification. Preserve existing NFO/posters. |
| Artwork and TV identification | **Official Fanart 15 / TheTVDB 24** (opt-in) | Add only to libraries that need them, with explicit user provider preference. No destructive refresh, automatic overwrites, or unbounded external fetch. |

**Why not turn Bazarr on by default?** Many media libraries already contain
embedded subtitles; OpenSubtitles may cover an occasional missing English subtitle
without a daemon. Bazarr becomes valuable if language profiles, synchronized or
forced subtitles and manual correction are common. User preference should drive
it, not an assumption about every library.

## Implementation contract

- `catalog.json` lists **verified SHA256** for all six plugin archives plus
  current upstream version, license and minimum Jellyfin version. Archives are
  tested by `verify.py`, including metadata identity, ZIP integrity and path
  traversal rejection. Intro Skipper ships as a **single DLL, not a ready-to-
  install meta.json ZIP**; its upstream version-aware repository metadata must
  be verified separately by plugin-runtime before any installation.
- `config.example.json` is the opt-in profile. `plan.py` produces a **read-only
  JSON plan**; it rejects unknown fields, inline passwords, malformed languages,
  accidental full-metadata refresh and automatic CPU-intensive scans. It does
  not contact providers, install any plugin or read any secret file.
- The runtime should expose an actual application setting, preserve user
  changes, and apply **only after explicit opt-in** and successful signature /
  license / ABI / ownership review. It must not copy plugin binaries into the
  Nix store and must not install arbitrary community URLs at startup. Pin a
  verified ZIP and implement reversible per-plugin migrations.
- OpenSubtitles login lives in private server state, proposed ref
  `/data/internal/opensubtitles.json` (root-owned `0600`); do not put credentials
  in a browser-accessible endpoint, app options displayed in logs, or the
  read-only integration plan. Provider account setup and a secure credential
  entry pathway remain **integration gaps**, not automatic features.
- Bazarr, if chosen, must be a **separate non-root service** with private
  `/data/bazarr`, restricted UI/transport, no default published port. Sonarr,
  Radarr and Bazarr all see paths under `/media/media-stack`; **no remote path
  mappings** required. Secrets should reference the existing
  `/data/internal/sonarr.key` and `/data/internal/radarr.key`, never be baked
  into the image or frontend. Verify Bazarr's own API key and authentication
  before exposing even an HA ingress proxy. Its optional Jellyfin refresh API
  needs a narrowly scoped server-to-server token.
- Subtitles: English full `*.en.srt`, foreign-dialogue forced `*.en.forced.srt`
  and SDH are separate **variants**. Don't set forced-only as the only English
  transcript; prefer embedded tracks before downloading. Do not silently
  replace existing subtitles or media files. `429 Retry-After` => backoff;
  failed/missing provider => leave existing files untouched. Only a provider's
  own tested behavior can satisfy this runtime requirement.
- Intro data is at authenticated `GET /MediaSegments/{itemId}`. For TheIntroDB,
  only metadata with TVDB/TMDb identifiers may match. Empty segments ≠ broken
  client; a nonempty segment ≠ a Samsung/iOS Skip Intro button. Tizen stream
  must separately test native client behaviour, as must profiles/experience.
- Metadata: never automatically change preference ordering on adopted
  libraries; skip mass refresh and preserve curated NFO/artwork. New libraries
  can opt into additional metadata providers and collection creation.
- No web-interface injection: current HA-origin admin token threat model is
  unresolved for third-party scripts. These plugins serve backend metadata and
  segment data; any injected JS belongs to plugin-runtime security review.

## Nix FFmpeg source audit

The pinned nixpkgs revision `d5cc6833999746cffdfe0598f7bc801a57b887a9`
defines `pkgs.jellyfin` **12.4** with a wrapper passing
`--ffmpeg=${jellyfin-ffmpeg}/bin/ffmpeg`. Its `jellyfin-ffmpeg` is
**8.1.3-2**, overriding `ffmpeg_8-full`. The pinned FFmpeg
`generic.nix` defines `withChromaprint ? withFullDeps` and enables
`--enable-chromaprint`. This is strong source evidence that the build
supports fingerprinting; **it is not a runtime binary test**.
Plugin-runtime should confirm `ffmpeg -hide_banner -muxers` includes
`chromaprint` **inside the Nix-built OCI image** before allowing any
Intro Skipper install or scan. Avoid assuming a generic system FFmpeg
on the CI host is equivalent.

- https://github.com/NixOS/nixpkgs/blob/d5cc6833999746cffdfe0598f7bc801a57b887a9/pkgs/by-name/je/jellyfin/package.nix
- https://github.com/NixOS/nixpkgs/blob/d5cc6833999746cffdfe0598f7bc801a57b887a9/pkgs/by-name/je/jellyfin-ffmpeg/package.nix
- https://github.com/NixOS/nixpkgs/blob/d5cc6833999746cffdfe0598f7bc801a57b887a9/pkgs/development/libraries/ffmpeg/generic.nix

## Tests

```
python3 -m unittest discover -s media_stack/experiments/subtitles -p 'test_*.py' -v
python3 media_stack/experiments/subtitles/verify.py
python3 media_stack/experiments/subtitles/plan.py --config media_stack/experiments/subtitles/config.example.json
```

`docker-smoke.sh` uses a **disposable official Jellyfin 12.4 Docker container**;
plugins extracted from SHA256-pinned zips; an autogenerated, rights-cleared
MPEG-4 clip and distinct full/forced subtitle sidecars; loopback-only dynamic
port; temporary administrator; authenticated and unauthenticated endpoint
checks; Jellyfin native MediaSegments and plugin discovery; restart; source
file checksum stability. CI runs this script. **It does not contact a real
OpenSubtitles account** or verify TV/iOS clients; no live provider secret is
available. It proves the upstream official image, not the Nix packaged HAOS
variant. Mandatory additional acceptance is the plugin-runtime six-app Nix
Docker build, actual package installation/upgrade/rollback, provider negative
responses and per-client checks. The rate-limit/401/503 tests here exercise
the required contract with a local fixture, not upstream behavior.

## References (reviewed 2026-11-19)

- Official Jellyfin plugin catalog: https://repo.jellyfin.org/files/plugin/manifest.json
- Jellyfin plugin guides: https://jellyfin.org/docs/general/server/plugins/
- Jellyfin media segment semantics: https://jellyfin.org/docs/general/server/metadata/media-segments/
- OpenSubtitles server integration: https://github.com/jellyfin/jellyfin-plugin-opensubtitles
- Bazarr Sonarr/Radarr connection: https://wiki.bazarr.media/Getting-Started/How-Bazarr-Connects-to-Sonarr-and-Radarr/
- Bazarr language, forced and SDH profiles: https://wiki.bazarr.media/Additional-Configuration/Settings/Languages/
- Intro Skipper prerequisite/compatibility: https://github.com/intro-skipper/intro-skipper/wiki/Troubleshooting
- Intro Skipper (GPL-3) source: https://github.com/intro-skipper/intro-skipper
- TheIntroDB (GPL-3): https://github.com/TheIntroDB/jellyfin-plugin
- OpenSubtitles, TheTVDB GPL-3; official Fanart, TMDb Box Sets MIT from GitHub API license declarations. `catalog.json` records their source URLs.

## Working opt-in onboarding (2.3 continuation)

`onboarding.py` is **actual Jellyfin 12 backend API integration**: it reads
root-owned `0600` `/data/options.json` and the private existing
`/data/internal/jellyfin.admin-password`, obtains an administrator session over
loopback (`MediaBrowser` Authorization header), validates opted plugins and
library names, then conditionally applies only explicitly requested changes.
`--plan` is read-only (default); `--apply` mutates only after full preflight.
It never sends secrets to Jellyfin Web, an HA ingress endpoint or its own
status output. Normal third-party plugin installation is left to 2.6's
SHA256-locked rollback-capable packaging path; no extra sidecar downloads.

Suggested **preview Supervisor options** for 2.6 to add to its existing list:

```yaml
options:
  subtitle_libraries: []
  subtitle_languages: [eng]
  subtitle_skip_if_audio_matches: true
  subtitle_skip_embedded: true
  intro_libraries: []
  metadata_collections_libraries: []
schema:
  subtitle_libraries: list(str)
  subtitle_languages: list(str)
  subtitle_skip_if_audio_matches: bool
  subtitle_skip_embedded: bool
  intro_libraries: list(str)
  metadata_collections_libraries: list(str)
  opensubtitles_username: str?
  opensubtitles_password: password?
```

The two optional OpenSubtitles credentials must be masked/owner-only in
Supervisor's `/data/options.json`; the installer must keep the app's `0600`
permission after Supervisor rewrites the file. Credentials do not need to be
present when the administrator already configured the plugin manually. The
onboarding helper refuses changing existing credentials to a different value;
rotation is done explicitly in Jellyfin's protected Dashboard. **The official
plugin's server-side `ValidateLoginInfo` is called before first persistence**.
It may contact OpenSubtitles externally and consume a login request, so only
pass real credentials with user consent. Provider 401/429/5xx leaves library
options untouched and does not disclose the provider's response body.

To opt into subtitle downloads, include `open-subtitles` in the `plugins` list,
choose an exact existing Jellyfin library name under `subtitle_libraries`, and
set `subtitle_languages: [eng]` (or other supported ISO-639 language code).
Selected libraries preserve their existing metadata provider ordering,
embedded and NFO metadata, artwork and paths; options change only the chosen
subtitle language and missing-media predicates, with perfect-match filtering.
**Full vs forced subtitles are not a dedicated automatic Jellyfin language
preference**; the plugin exposes `Forced` and `HearingImpaired` flags for
individual candidates, but there is no guarantee an automatic English download
will be forced-only. Bazarr remains optional for advanced profiles.

To opt into lightweight online segments, include `theintrodb` in the plugin
list and specify **at least one existing** `intro_libraries` entry. Without a
whitelist it deliberately rejects setup (upstream defaults can otherwise fetch
across the library). The helper updates `SelectedLibraryIds`, turns off
on-play fetch and anonymous reporting, preserves existing segment toggles and
`RefreshAfterDays`, and does **not** trigger unbounded Media Segment Scan. To
populate existing episodes, run Jellyfin Dashboard → Scheduled Tasks → Media
Segment Scan only after verifying the selected libraries and ID metadata.
A supported TVDB/TMDb/IMDb identifier is necessary for an API match. Actual
client Skip buttons depend on the client and the scan; scan success is not a
promise about Samsung/Tizen playback.

To enable optional collection suggestions for *newly indexed* movies, include
`tmdb-box-sets` and explicitly name existing movies libraries in
`metadata_collections_libraries`; this sets Jellyfin's existing
`AutomaticallyAddToCollection` option, without metadata bulk refresh, provider
priority overrides, user image replacements or touching other libraries.

**Integration for 2.6:** package `onboarding.py` in the preview image as a
root-only, **after-Jellyfin-admin-initialization** helper invoked with
`--apply`. Require `auto_configure=true`; if no opt-in selections, it exits
without making an HTTP request. Pin TheIntroDB `1.3.1.0`, server ABI 12.0,
SHA256 `db9d6b4e9ccfe8fb5a3fcc9c0ad29648366d9ab7e4e5c4f94cab7623674f78cb`
under canonical `media_stack/plugins/manifest.json` (2.6 owns the manifest);
use the slug `theintrodb` exactly. Ensure the plugin gets loaded *before* the
helper runs. Do not install anything by default. Require a full CI rerun of the
six-service SSO preview before releasing. A started plugin without its scoped
options must fail closed rather than silently scan everything.

The disposable Docker test calls the **real** Jellyfin 12 `GET/POST
/Plugins/{guid}/Configuration` and `GET/POST /Library/VirtualFolders` APIs,
validating idempotence and post-restart persistence without an OpenSubtitles
account. `test_onboarding.py` uses a local-only fake provider to cover
successful and failed validations without leaking/consuming a real account.
Real provider credentials weren't supplied, so no authenticated OpenSubtitles
download can be claimed.

### External intro source validation (2026-11-19)

A read-only HTTPS lookup of TheIntroDB's *real* API v4 returned HTTP 200 with
non-empty intro and credits timestamps for the public TVDB reference
`81189`, season 1 episode 1; an equivalent TMDb query (`1396`, S1E1) resolved
to the same episode. This checks the service's identifier fallback and live
segment data, **not** Jellyfin's media-segment scan nor a native skip button.
No copyrighted video was downloaded. Live API responses are subject to change
and should not be hard-coded as expected timestamps in repeatable CI.

**Latest verified execution:** [CI 44456401296](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44456401296)
passed the full 2.3 mock/contracts suite and disposable Jellyfin 12.4 load,
configuration, sidecar checks and restart tests. The packaging workstream
still needs to add an allowlisted TheIntroDB artifact and invoke this script
from the preview's root-only provisioner; this branch deliberately does not
claim the six-app install path is already integrated.

### Temporary Jellyfin administrator session lifecycle (2026-11-20)

The provisioning helper creates a transient Jellyfin administrator token through
`/Users/AuthenticateByName` because these backend endpoints require elevation.
It now revokes that token using Jellyfin 12's authenticated
`POST /Sessions/Logout` **even if** provider login validation, plugin state or
library updates fail. Jellyfin 12's SessionController passes the caller's token
to `SessionManager.Logout()`. A rejected logout fails the helper rather than
claiming an administrator token was revoked; the token is still cleared in
process memory. The endpoint and mock contract are covered by the four new
regression tests, including the actual `main()` success and HTTP 429 paths.

**2.6 adoption:** the preview branch has its own `--validate-options`
preflight additions to `onboarding.py`; retain those when backporting the
`Jellyfin.logout()` method and `main()` `try/finally` session cleanup. Rerun
real disposable Jellyfin and full preview CI when Docker/Nix are available.
Host-only mocks do not prove real Jellyfin token revocation. Also validate
whether TheIntroDB can act on a fresh plugin install *before* the post-start
whitelist is applied: its upstream default config has empty library filters
and enables on-demand fetching. The preboot option check by itself may not
close that interval. Do not assume the runtime startup is fail-closed without
an exact-head test or explicit pre-start policy enforcement.
