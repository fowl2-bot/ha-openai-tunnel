# BookPlayer iOS + Jellyfin 12: isolated contract checks

BookPlayer is retained as the player. No Audiobookshelf deployment is required to download/stream from Jellyfin, use Jellyfin Quick Connect, or push listening progress. This experiment is **not** a live HAOS plugin or provisioning change. The optional future library would be `/media/media-stack/audiobooks`, type `books`, separate from Jellyfin Movies/TV and Sonarr/Radarr. Place original/owned M4B or MP3 content there; never point automated downloads at this folder.

## Tests

```sh
python3 -m unittest discover -s media_stack/experiments/books -v
bash media_stack/experiments/books/run-disposable.sh # Docker only; pinned static FFmpeg/FFprobe extracted into temporary directory
```

Verified in GitHub Actions [run 44414365933](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/44414365933) (2026-11-19 AEDT): non-admin native Quick Connect; MP3 + M4B; 3 chapters; 206 authenticated / 401 unauthenticated download; 25,000,000-tick progress round trip; no fixture media changes. Actual iOS client remains untested.

The Docker check uses **Jellyfin 12.4** fixed packaging build `12.4.20261026-211555`, pinned to the published multi-architecture manifest digest `sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771`. Pinned static FFmpeg/FFprobe image: `mwader/static-ffmpeg:9.0.2-1@sha256:f5d100184884eb3e82b0eb14bb5ebf98da99826ac824989720297fb9ef21c822`. It creates unique original-tone M4B (three chapters) and three tagged MP3s; bootstraps only a disposable Jellyfin; creates a Books library and non-admin account; simulates BookPlayer's native Quick Connect; verifies that a self-approval request is rejected, no-admin native session, download requires authorization (the `Authorization: MediaBrowser ... Token=...` header, not a URL query token), M4B chapters, MP3 listing, persistence of `/UserItems/{id}/UserData`, and SHA-256 immutability of media during the test. Container media is **read-only**. No published credentials, no HAOS host ports/settings changed.

Read-only probe against a **test** Jellyfin non-admin account:

```sh
JELLYFIN_URL=https://jellyfin.example JELLYFIN_USER_ID=<non-admin-id> \
JELLYFIN_TOKEN=<private-client-access-token> \
  python3 media_stack/experiments/books/contract.py
```

Use environment variables rather than arguments to keep bearer tokens out of process command lines; never paste credentials into CI logs. For LAN-only, trusted plain HTTP use `--allow-http`, remembering the token is exposed to network listeners. This probe performs no writes, and refuses an administrator token. It will fail if no book exists; the Docker integration creates its own sample media instead.

## BookPlayer interoperability evidence (2026-11-19)

- BookPlayer `TortugaPower/BookPlayer` `ef291a71670cd6cb8b68e4715acb6b4f36659538` (2026-11-13) uses `getPublicSystemInfo`, `getQuickConnectEnabled`, `QuickConnect` initiate/connect + `signIn(quickConnectSecret:)`, `/Users/{userId}/Views`, `/Items` with `AudioBook`, `MediaSources` and `Chapters`, `/Items/{id}/Download` with **MediaBrowser Authorization** header, and `updateItemUserData` for progress. Source: `Shared/Jellyfin/Network/JellyfinConnectionService.swift`, `Shared/Jellyfin/JellyfinLibraryItem.swift`, `Shared/Services/SyncQueue/ExternalUpdateProgressOperation.swift`, `BookPlayerTests/MediaServerIntegration/JellyfinQuickConnectTests.swift` in upstream.
- Swift virtual streaming is gated by BookPlayer `accountService.hasStreamingEnabled()`; **check entitlement** before promising streaming without a download. Download/import is distinct from streamed playback.
- BookPlayer posts position to Jellyfin using `PlaybackPositionTicks` and `PlayedPercentage`, asynchronously queued/debounced. This is **one-way evidence**; no BookPlayer pull of Jellyfin playback position or two-way cross-client resume was demonstrated. BookPlayer's own Cloud Sync and Hardcover reading-progress integration are separate features; never equate them with Jellyfin position sync.
- Jellyfin 12 handles native audiobook chapter extraction (the chapter metadata is available in API) and book metadata via embedded audio tags and new OPF/ComicInfo handling; no legacy archived Bookshelf plugin is needed. BookPlayer's own chapter parser and offline playback should be tested on iOS; synthetic API tests do **not** prove Apple Watch offline, CarPlay UI, or a physical iPhone client.
- **Audiobookshelf stays optional**. It has more audiobook-first server metadata, collections, multifile grouping and position semantics, but would be a seventh persistent service with an independent auth, storage and backup boundary. No measurable Jellyfin-only gap in baseline BookPlayer integration justifies deploying it now. Revisit only after on-device tests find a user-visible gap (e.g. multi-MP3 grouping or cross-client resume).

## Integration request to plugin-runtime/profiles owners

1. `work/media-plugin-runtime`: add an **opt-in** `/media/media-stack/audiobooks` directory and idempotent Jellyfin **Books** library provisioning, without touching other existing libraries/folders or overriding permissions. Reconcile with `/media/media-stack` existing group mode and never recursively chown/chmod user media; no creation in live HAOS without release approval. Prefer built-in metadata, no archived Bookshelf plugin. Seerr and *arr do not need this library or audiobook API keys.
2. `work/media-profiles`: pair BookPlayer to the user's **individual non-admin Jellyfin profile**, not the shared viewer, once supported. Books visible to that account via `EnableAllFolders` or a scoped `EnabledFolders` policy. Do not require HA admin token in the phone app, and do not leak Jellyfin access tokens into HA dashboard shared-origin scripts.
3. Client acceptance (requires a real iOS device): discover server over LAN/Tailscale with explicit 8096/HTTPS; BookPlayer Settings → Media Servers → Jellyfin → Quick Connect; approve code through HA admin pairing UI; browse Audiobooks, download synthetic/owned M4B and MP3, lock-screen, offline mode, CarPlay, Apple Watch, narrator/author, progress reconnect and independent profiles. Record whether BookPlayer imports/downloads are copied locally and whether switching clients **pulls** latest Jellyfin position.

See [`docs/media-stack/parallel-2026-11-19/status/books.md`](../../../../docs/media-stack/parallel-2026-11-19/status/books.md) for ongoing test evidence.

## Opt-in preview library and onboarding (2.5)

`media_stack_sso/config.yaml` now exposes `audiobooks: false` by default. When an administrator opts in and starts the preview, its private startup provisioner creates `/media/media-stack/audiobooks` **only if missing**, registers precisely one Jellyfin `Audiobooks` library of type `books`, requests an initial scan, and otherwise preserves an existing exact match. It refuses to overwrite conflicting libraries or change permissions on existing content. No fetching, external metadata credentials or Audiobookshelf service is installed. The normal six-service Media Stack installation is unchanged; only the experimental SSO image includes this wrapper.

On iOS: install/up-to-date BookPlayer → Media Servers → Jellyfin → enter reachable `http://HA-LAN-IP:8096` (or private HTTPS endpoint) → Quick Connect. In Home Assistant's Media Stack SSO dashboard, choose **Pair a phone or TV**, select the appropriate individual non-admin Jellyfin profile (if available), and approve the code. BookPlayer should then browse the Audiobooks library and download its MP3 or M4B files. Streaming without downloading may require BookPlayer's entitlement. Keep TCP 8096 limited to LAN/Tailscale; do not expose HTTP publicly. BookPlayer's uploaded playback progress is verified in Jellyfin per user; BookPlayer **pulling** cross-device resume remains to be confirmed on an actual iPhone/Watch/CarPlay.
