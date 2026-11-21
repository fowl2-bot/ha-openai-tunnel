# Media Stack 3.0 — Release & Integration status
Updated: 2026-11-21 10:39 AEDT
Branch: work/media-3.0-release; remote dawnha.
Worktree: /data/workspace/haos-media-3.0-release.
State: Successor checkout created at 3ce5e5e from 2.0 handoff
efe6fd9. Fresh successor host tests verified:
- bash media_stack/local-ci.sh — 251 Python tests PASS
  (133 core, 56 experience, 6 Books, 35 subtitles, 21 Tizen);
  shell syntax/whitespace PASS.
- bash media_stack/local-plugin-ci.sh — PASS (host-only).
- python3 media_stack/plugins/release_audit.py — PASS for
  JE source/CLR and review-only non-selectable Reco+.
No Nix/Docker/native Jellyfin/Seerr/WebKit/iOS/TV acceptance yet.
Legacy 2.1–2.6 FINAL-HANDOFF-2026-11-21.md files requested via
coordinator outbox, NOT YET RECEIVED; do not claim retirement done.
First implementation priority: TheIntroDB first-boot unrestricted
upstream default policy. Then establish isolated runner and complete
all gates in RELEASE-GATES.md. Feature-complete preview first;
no live HAOS/device/release changes authorized.

2026-11-22 release-worker checkpoint (ISSUE-12): Added a conservative
pre-load deny gate in plugins/runtime.py: TheIntroDB is rejected for plan,
apply and verify before any data-directory mutation. This blocks unsafe
upstream 1.3.1.0 first-load defaults on fresh installs and restarts, including
invalid selections. It intentionally means TheIntroDB remains unavailable;
this is a containment measure, NOT full feature acceptance. Dedicated host
negative test (9 combinations) PASS; bash media_stack/local-ci.sh PASS;
git diff --check PASS. No Docker/Nix/native acceptance or live changes.
Next: source-level reviewed safe pre-load configuration or plugin patch,
then actual isolated Jellyfin first boot/restart and invalid-whitelist
network-negative tests; adapt existing Docker smoke's currently unsafe
TheIntroDB success expectation only after safe activation is proven.
