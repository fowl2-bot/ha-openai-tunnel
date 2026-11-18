# Stream: audiobooks with BookPlayer on iOS (player retained)

**Branch:** `work/media-books` · **Worktree:** `/data/workspace/haos-media-books` · **Owner:** this stream only

## Correction to earlier proposal

The user already uses **BookPlayer** and prefers keeping it. BookPlayer currently supports direct **Jellyfin and Audiobookshelf** integration, streaming/downloading books, multi-server support, CarPlay, chapters and playback controls. Release notes show **Jellyfin Quick Connect** added Oct 6 2026 and Jellyfin 12 book-download/Quick Connect fixes later in Oct–Nov 2026. Source: https://apps.apple.com/app/bookplayer/id1138219998

Do NOT introduce Audiobookshelf just to replace the audiobook player. It is an *optional server* if Jellyfin's book library and BookPlayer connection prove insufficient.

## Goal / first test

1. Start with **Jellyfin 12 audiobook library** mapped to a separate `/media/media-stack/audiobooks` directory, with no interference to movies/TV and no surprise user content writes. Verify metadata defaults and file types M4B/MP3/chapters on 12.4.
2. In a **disposable** Jellyfin image with sample DRM-free audiobooks, inspect BookPlayer's Jellyfin integration and Quick Connect native session protocol (actual iOS test is later; host-side API fixtures now). Confirm managed non-admin book permission, separate music/movie libraries, download and streaming URL permissions.
3. Evaluate where listening progress lives and how it syncs: BookPlayer local library/Cloud Sync vs Jellyfin `/Sessions/Playing` reporting. Test objectively; do not claim cross-client sync without evidence. Also verify chapter titles, author/narrator, offline download, CarPlay and playing across iPhone/Apple Watch.
4. Test BookPlayer with existing Jellyfin Quick Connect flow using non-admin identity. Coordinate separate profiles mapping with `work/media-profiles`.
5. Compare Audiobookshelf only for a **specific gap**: better metadata, collections/series, progress/bookmarks, OPDS or provider fetching, multi-user profiles; if justified, evaluate 7th service cost, auth, API, HA ingress and iOS BookPlayer compatibility first. No auto-deploy.
6. Research optional Jellyfin SmartCovers and built-in book improvements before inventing metadata pipeline: https://jellyfin.org/posts/jellyfin-release-12.0/

## Boundaries

Own `media_stack/experiments/books/`, sample book fixture generation, tests and `status/books.md`. Ask plugin-runtime for new optional library/service wire-up; do not edit shared `flake.nix` or preview manifest. No scraping/download feeds or touching existing audiobooks on live HA. Produce recommendation and working disposable integration tests, then draft PR.
