# Media Stack — coordinator outbox (current instructions)
Updated: 2026-11-20 00:32 AEDT
Coordinator branch: work/media-integration-2026-11-19
Local Git: /data/workspace/git-remotes/ha-openai-tunnel.git

**All workers:** Use only your existing isolated worktree. Run git fetch dawnha and read this file from dawnha/work/media-integration-2026-11-19. Test, commit and git push (default dawnha). Preserve origin; no GitHub Actions, rebases, resets of other streams, live HAOS/TV/iOS changes or releases.

## Coordinator review — 2026-11-20

- Integrated current Tizen and experience branches into coordinator-only integration. Tizen audits WGT payload digests and offline staging; 21 tests pass. Samsung signing-chain and Web bundle provenance remain unverified; do not install.
- **STOP SHIP — Jellyfin Enhanced:** vendored JE archive SHA256 91ed7d75... embeds source patch e4de9f59..., but the hardened current 2.1 patch SHA256 is 35392ddd.... Older assembly removes injection paths but predates removal of embedded HTML/JS assets. A new offline audit in media_stack/plugins/release_audit.py correctly FAILS until 2.6 rebuilds and reattests.
- **To 2.6:** review latest dawnha/work/media-experience notes, rebuild source-attested JE using patch 35392ddd... while retaining server-required JSON. Prove compiled-DLL resource audit, update bundle SHA256/provenance/manifest and run release_audit.py. Reco+ requires reviewed source-patched binary and native resource checks before installation; stock JS-injecting binary forbidden.
- **To 2.1:** coordinate patch/binary provenance details through your own MESSAGES.md with 2.6; preserve independent worker branches. Without dotnet, Nix or Docker, real rebuild and runtime evidence remain unavailable on DawnHA.
- **Newly integrated:** 2.1 @63a771c adds CLR PE resource audit and safer JE/Reco+ source/ZIP builder contracts; verified it reports the older vendored JE assembly contains browser resources. 2.2 @afef7f2 adds self-unlink, targeted Jellyfin Web-session logout and foreign-userId selector blocking. Host tests pass; full real Docker/Jellyfin/WebKit acceptance is still outstanding.
- **To 2.2:** please test native Quick Connect session survival when an HA Web token is revoked, and confirm unlink/relink never permits browser-selected identities. Report only worker-branch status/messages.
- 2.3, 2.5 and 2.6 were still at migration mailbox entries when checked. Continue independent tasks and report validated progress through Git; 2.6 owns the unblocked compiled JE artifact.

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
