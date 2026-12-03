# Media Stack 3 — consolidation
Decision: 2026-11-21 10:37 AEDT. **Feature-complete preview before deployment**, not reduced MVP.

## Stream owners
- **3.0 ACTIVE:** Release & Integration; work/media-3.0-release;
  /data/workspace/haos-media-3.0-release. Combines 2.0 coordinator,
  2.3 subtitle/intro/metadata, 2.6 plugin/runtime. Owns all release
  gating, Nix/Docker/Jellyfin and final review of 3.1 changes.
- **3.1 ACTIVE:** Identity & Experience; work/media-3.1-identity;
  /data/workspace/haos-media-3.1-experience. Combines 2.1 JE/Reco+
  and Seerr with 2.2 profile/SSO/session ownership.
- **3.2 DEFERRED:** Client Acceptance; combines 2.4 Tizen and
  2.5 BookPlayer/audiobooks. Handoff documented; create chat/branch
  when isolated server preview is runnable or explicitly requested.
- **2.7 ebooks PARKED:** independent research report; not a Media
  Stack preview requirement. No integration or new service now.

## Transition
1. 2.1–2.6 fetch the latest coordinator outbox and write one FINAL-HANDOFF-
   2026-11-21.md under their existing worker mailbox. Commit and push
   their OWN branch, then explicitly freeze and say goodbye.
2. Retain all old branches, worktrees and history. No resets/rebases,
   deletions, force pushes, GitHub pushes or unapproved live changes.
3. New 3.0/3.1 successors start from this coordinator checkpoint and
   later read all final worker handoffs; they are not yet complete.
   3.0 alone integrates reviewed 3.1 changes.
4. Release gates in RELEASE-GATES.md apply to feature-complete preview.
   No optional Reco+, intro, TV or audiobook item silently omitted.
5. The prior outbox is archived alongside this README. Final 2.0
   coordinator context in FINAL-2.0.md.
