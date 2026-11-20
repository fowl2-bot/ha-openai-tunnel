# Final handoff checklist for 2.1–2.6
THIS IS THE FINAL HANDOFF PASS, not a new development sprint.

Fetch dawnha and read this file and the coordinator outbox at
dawnha/work/media-integration-2026-11-19. Before saying goodbye:

1. Inspect your own worktree, branch, commits, private build artifacts,
   STATUS, MESSAGES and any unfinished investigations.
2. Write docs/media-stack/parallel-2026-11-19/workers/<stream>/
   FINAL-HANDOFF-2026-11-21.md on YOUR BRANCH. Include exact HEAD;
   what is implemented versus merely proposed; exact commands/results
   and limits (host/mock versus native/physical); source pins, files,
   interfaces and safety contracts; useful prior art; unmerged work,
   blockers, uncertain facts, unfinished tests and next concrete tasks.
   Avoid private credentials or sensitive data in Git.
3. Update your STATUS.md and MESSAGES.md with final status and a named
   3.x successor. Commit, push to dawnha, verify remote SHA. Say goodbye.
4. Freeze branch: no further implementation or routine pokes; retain
   worktrees, commits, original GitHub origin and history. Do not touch
   another owner's files or live HAOS, TV or phones.

Mapping: 2.1/2.2 -> 3.1; 2.3/2.6 -> 3.0;
2.4/2.5 -> deferred 3.2; 2.7 ebooks independent/parked.

Specific traps to record:
2.1 JE/Reco+ native build provenance, source patches, Seerr API permissions.
2.2 HA Web versus native Jellyfin token lifecycle, session revocation.
2.3 TheIntroDB defaults before allowlist config, admin token logout,
    real subtitle/segment/metadata evidence.
2.4 Samsung Q70A WGT payload versus certificate/signature trust,
    offline Apps2Samsung and hardware authorization.
2.5 BookPlayer progress POST versus no proven remote-read resume.
2.6 hardened JE/Reco+ hashes, Nix closure, first boot, rollback,
    test runners, actual Jellyfin/Seerr/HAOS gaps.
