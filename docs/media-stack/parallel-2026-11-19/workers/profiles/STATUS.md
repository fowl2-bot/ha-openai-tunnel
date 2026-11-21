# 2.2 Household profiles — FINAL, frozen legacy worker
Updated: 2026-11-21 12:06 AEDT
Role: Media Stack 2.2 profiles, owned worktree `/data/workspace/haos-media-profiles`, branch `work/media-profiles`, remote `dawnha`.
Last implementation HEAD: `afef7f2c4b9241d015fa9b8a3887f779070a3b05`. Final documentation commit will follow and becomes the final branch HEAD.
State: Legacy worker retired per coordinator 2026-11-21 10:37 outbox. Full context, identity/security interfaces, actual tests and unresolved risks in `FINAL-HANDOFF-2026-11-21.md`. Successor: **3.1 Identity & Experience** on separate owned `work/media-3.1-identity` branch; only 3.0 integrates/reviews.
Verification: 2026-11-21 host Python suite **80 passed**, broker py_compile PASS, Bash smoke-test syntax PASS. Current revocation changes **not** tested with actual Jellyfin 12/Docker/WebKit (unavailable on DawnHA). Real Jellyfin/iOS evidence is from older `ecc2b5a` only, not this HEAD. No live HAOS, device, release or merge.
Rhizome: Read production README, ENROLLMENT, workers registry, ready queue and ISSUE-14. NO matching legacy 2.2 worker ID exists; `media-stack-3.1-identity` owns ISSUE-14 and is a different successor. Therefore NO CLAIM, no new registry identity, no automation/schedule or process changes. Coordinator should reconcile if enrollment of legacy handoff roles is desired; this one is frozen.
Next: 3.1 reads final handoff, performs genuine session/logout and rights validation; 3.0 reviews/integrates. No further 2.2 feature work.
