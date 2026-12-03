# Books stream — 2026-11-19 (AEDT)

**Owner:** `work/media-books` (worktree `/data/workspace/haos-media-books`)
**Scope:** `media_stack/experiments/books/**`, `.github/workflows/media-books.yml`, this status file. Never modify `flake.nix`, preview release manifest, Jellyfin profile broker, or live HAOS.

## Evidence

- BookPlayer has **native Jellyfin** support with Quick Connect, downloaded books, streaming, chapters, multi-server and CarPlay; recent Jellyfin 12 download/Quick Connect fixes. See App Store release notes (2026 Oct-Nov): <https://apps.apple.com/app/bookplayer/id1138219998>.
- Inspected actual upstream `TortugaPower/BookPlayer` at `ef291a71670cd6cb8b68e4715acb6b4f36659538` (2026-11-13). It reads Jellyfin `AudioBook`, `MediaSources`, `Chapters`, derives M4B chapter spans from ticks; authenticates downloads via `Authorization: MediaBrowser Token="..."`, posts playback position via `updateItemUserData` (5s debounced queue). Streaming requires the app's streaming entitlement. **No verified read-back from Jellyfin position into BookPlayer** (Cloud Sync is distinct); do not advertise bidirectional sync.
- Jellyfin 12.0 built-in book upgrades: chapter extraction, OPF/ComicInfo metadata, external audiobook cover, OPDS plugin (not a reason for Audiobookshelf). <https://jellyfin.org/posts/jellyfin-release-12.0/> and <https://jellyfin.org/docs/general/server/media/books/>. Legacy `jellyfin-archive/jellyfin-plugin-bookshelf` is archived; don't package it.
- The pre-existing profile Quick Connect flow in `work/media-profiles` is the correct identity entry point; non-admin media clients must not use admin browser SSO tokens.

## Work / validation

- Added `contract.py` (read-only Jellyfin native request probe with non-admin enforcement and bounded download request) and local `test_contract.py` HTTP fixture tests including auth denial and progress opt-in guard.
- Added original-tone `fixture.py`: chaptered 9s M4B and three 3s MP3s, `ffprobe` asserts chapter names; refuses existing/symlink output. The disposable runner extracts pinned FFmpeg/FFprobe static binaries from Docker; absent from DawnHA shell itself.
- Added disposable Jellyfin CI integration: pinned official Jellyfin 12.4 image + pinned FFmpeg fixture image, read-only media mount, wizard setup, separate Books library, non-admin native Quick Connect approval/redeem, HTTP download auth/stream, chapter extraction, MP3 listing, progress persistence and SHA-256 no-content-write. **GitHub Actions [run 44414365933](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44414365933) passed** (2026-11-19 AEDT): MP3 + M4B recognized; all 3 M4B chapter names preserved; non-admin download 206, unauthenticated 401; progress `25,000,000` ticks read back; fixture hashes unchanged. A second pull-request-triggered run [44414357919](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44414357919) also passed. The GitHub runner supplies Docker; DawnHA shell itself does not.
- Local unit test: `python3 -m unittest discover -s media_stack/experiments/books -v` — **6 passed**.

## Recommendations / coordination

1. **Jellyfin-first, BookPlayer retained.** No seventh service until real evidence shows a gap (especially multifile grouping, metadata, or progress pull). No API keys for *arr or Seerr audiobook integration.
2. **plugin-runtime owner:** propose opt-in persistent `audiobooks/` folder (no changing user files), separate `books` Jellyfin library mapping, limited viewer access, no automatic ABS. Follow mutually exclusive shared-file ownership contract.
3. **profiles owner:** use personal non-admin Jellyfin profile for native BookPlayer Quick Connect, not the current shared viewer. Test library-scoped permissions if implemented.
4. **User/iPhone:** needs physical iPhone acceptance of BookPlayer Quick Connect + offline downloads + CarPlay + Watch; cannot be proven in a headless Linux runner. Confirm whether Jellyfin progress uploaded by BookPlayer is pulled when resuming from another client, and whether Watch playback later syncs over BookPlayer Cloud Sync.

**Draft [PR #58](https://github.com/fowl2-bot/ha-openai-tunnel/pull/58)** includes verified isolated test harness and no deployment changes. Integration request posted to [plugin-runtime PR #60](https://github.com/fowl2-bot/ha-openai-tunnel/pull/60) and identity requirement to [profiles PR #57](https://github.com/fowl2-bot/ha-openai-tunnel/pull/57). Remaining: optional Books library wiring by plugin-runtime, physical iOS/CarPlay/Watch test, and cross-client progress pull validation. No live installation changes.

## Continuation 2.5 — automatic preview Books provisioning

- On the books branch, `media_stack/books/provision.py` now implements strict opt-in and additive Jellyfin Books provisioning. Preview option: `audiobooks: bool`, default **false**. After normal six-app provisioning and non-admin Viewer creation, `configure.py` calls the packaged root-only `/bin/media-stack-jellyfin-books` wrapper if enabled. Runs only in SSO preview, on loopback. No Seventh service or Audiobookshelf install.
- Provisions exactly `/media/media-stack/audiobooks`, checks symlink and existing state first, creates only a missing directory under an already verified mounted root, preserves existing media contents/modes, refuses conflicting library names, types, and paths. Creates `Audiobooks` Jellyfin virtual folder of type `books` via authenticated local API; verifies returned collection and requests a single scan. Restarts preserve exact existing mapping without doing a new scan.
- Dashboard preview onboarding explains BookPlayer → Media Servers → Jellyfin → Quick Connect and household profile selection; notes port 8096 must be enabled and that upstream BookPlayer server progress *pull* remains unverified. Native BookPlayer credential never enters the shared-origin HA dashboard. This UI is documentation only; phone/Watch/CarPlay still need physical acceptance.
- `media_stack/experiments/books/integration.py` invokes the **actual new provisioner** against digest-pinned disposable Jellyfin 12.4, tests idempotence, two separate non-admin BookPlayer-style Quick Connect identities (Alice and Bob), M4B chapter metadata, MP3 discovery, authenticated/unauthenticated downloads, independent per-user progress and persistence across fresh native session tokens. All media is mounted read-only and SHA-256 checked.
- Integration coordinator must reconcile changes in `configure.py`, `flake.nix`, and preview manifest with concurrent `work/media-plugin-runtime` / `work/media-integration-2026-11-19` (both have changed these files). Keep live HAOS untouched, do not merge/release independently; cherry-pick/rebase consciously.

**Further persistence and packaging gates:** disposable Books CI now restarts the real Jellyfin container and signs both listeners in again using fresh Quick Connect codes, checking their distinct positions persist in the database. Main SSO six-app Docker smoke enables `audiobooks` in its disposable options and re-runs the *packaged* `/bin/media-stack-jellyfin-books` wrapper to prove the actual Nix image's provisioning wiring, not merely a host-side Python contract. Separate physical BookPlayer client testing remains unavailable.
