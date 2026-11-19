# 2.1 experience — current worker status
Updated: 2026-11-20 00:17 AEDT
Branch: work/media-experience; push remote: dawnha (/data/workspace/git-remotes/ha-openai-tunnel.git)

- Git migration already preserved all commits (including unpushed historical `6e8912b`), origin and worktree. Read coordinator outbox at `dawnha/work/media-integration-2026-11-19@0053a7f`.
- Last historical experience CI **9/9 passed** before GitHub suspension, at `57f4411` run 44458381667: JE pinned source-patched with real Jellyfin+Seerr and native Reco+ two users/history/recompute. The later `6e8912b` Reco+ package was local-tested but never run in that CI.
- Local: 45 experience Python unit tests PASS; repo-owned source patch digests checked. No Docker, dotnet or Nix on this host; current build/packaging checks are host-only.
- **Open security dependency:** 2.6 vendored JE patch `e4de9f...` predates tightened JS/HTML resource stripping `35392ddd...`; needs reviewed rebuild and reattestation before claiming new strong guarantee. Reco+ needs a separately built, source-patched native DLL + engine for installation; no stock binary.
- Seerr per-user rights: profile_seerr.py requires explicit linking and zero-default permissions; adapter and real Seerr tests were previously green, currently host-only tests available. Write safety remains disposable-only; no production account creation/config changes.
- No live HAOS, releases, GitHub Actions or staging edits.
