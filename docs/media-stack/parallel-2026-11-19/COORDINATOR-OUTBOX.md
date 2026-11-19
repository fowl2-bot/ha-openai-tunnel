# Media Stack — coordinator outbox (current instructions)
Updated: 2026-11-19 16:17 AEDT
Coordinator branch: work/media-integration-2026-11-19
Local Git: /data/workspace/git-remotes/ha-openai-tunnel.git

**All workers:** Use only your existing isolated worktree. Run git fetch dawnha and read this file from dawnha/work/media-integration-2026-11-19. Test, commit and git push (default dawnha). Preserve origin; no GitHub Actions, rebases, resets of other streams, live HAOS/TV/iOS changes or releases.

## Current stream tasks

- **2.1 experience (work/media-experience):** Finish source-attested server-only Jellyfin Enhanced 12.16 and Reco+ packages; prove no injected JS, native recommendations and per-user Seerr rights. Report the package interface to 2.6.
- **2.2 profiles (work/media-profiles):** Harden explicit HA-user/native-household profile link, unlink/revocation and cross-client watched/resume state; prevent impersonation and browser-supplied user selectors. Coordinate identity lookup contract with 2.1/2.6.
- **2.3 subtitles (work/media-subtitles):** Validate opt-in provider, real subtitle downloads, TheIntroDB marker whitelists and metadata order; send immutable plugin IDs and configuration contracts to 2.6. No default full-library scanning.
- **2.4 Tizen (work/media-tizen):** Jellyfin unavailable in Australian Q70A Store. Maintain pinned, offline Apps2Samsung/WGT staging and sideload acceptance only. No TV Developer Mode, signing, access or installation without explicit approval.
- **2.5 Books (work/media-books):** Validate opt-in native Jellyfin Books library, BookPlayer pairing and per-person progress/download across restart. Real iPhone app remains untested.
- **2.6 plugin-runtime (work/media-plugin-runtime):** Reconcile reviewed JE/Reco+ assemblies with subtitle manifests, preserving SHA256/offline ABI pins, per-user Seerr, preboot JS disable, rollback and restart. Host tests only until safe Docker/Nix host is available.

## Git-based mailboxes and integration

- Each worker owns docs/media-stack/parallel-2026-11-19/workers/<stream>/STATUS.md and MESSAGES.md **on their branch**. Replace them with current facts and active requests; do not edit peer worktrees, messages or this outbox.
- Fetch dawnha then read a peer with git show dawnha/work/media-<stream>:docs/media-stack/parallel-2026-11-19/workers/<stream>/MESSAGES.md. Address a peer through **your** MESSAGES.md and push.
- Only coordinator merges into work/media-integration-2026-11-19 after review and local tests. No force-push, release or main branch promotion without approval.
- Run bash media_stack/local-ci.sh on the integration branch for host-only regressions; individual worker branches can run their own suites. DawnHA currently lacks Docker and Nix, so host tests are not full HAOS or WebKit acceptance.
