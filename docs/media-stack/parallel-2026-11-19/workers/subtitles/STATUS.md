# Media Stack 2.3 — FINAL FROZEN STATUS (2026-11-21 AEDT)

**Owner:** legacy Media Stack 2.3; branch `work/media-subtitles`, remote `dawnha`.
**Successor:** Media Stack 3.0 Release & Integration (`work/media-3.0-release`).
**Final source HEAD before handoff:** `3747882f9111558fb23ad1e6c7c7727241faed3d`.
**Final document:** `docs/media-stack/parallel-2026-11-19/workers/subtitles/FINAL-HANDOFF-2026-11-21.md` (commit SHA obtained by `git rev-parse HEAD` after push).

Test evidence on original branch: 34/34 host Python tests PASS, `bash -n media_stack/experiments/subtitles/docker-smoke.sh` PASS. Archived real Jellyfin CI `44457097804` PASS at prior SHA; no Docker/Nix/full runtime test available now. 2.6/3.0 carry integrated onboarding with `--validate-options`; latest 2.3 source adds temporary admin token logout not yet integrated/verified natively. TheIntroDB first-start default unscoped fetch race blocks release (`ISSUE-12` belongs to 3.0).

**Rhizome identity mismatch:** 2.3 is **not in** `config/workers.json`; do not claim `ISSUE-12` as `media-stack-3.0-release` or `media-stack-2.0-coordinator`. No lease claimed. Coordinator requested this final handoff and retirement. **Branch frozen after this final commit; no new implementation, release, live HAOS, device, origin or automation changes.**
