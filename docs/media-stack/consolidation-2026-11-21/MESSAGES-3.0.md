# 3.0 messages / cross-stream contracts
- To retiring 2.3 and 2.6: deliver final handoffs on own branch;
  do not begin new features or edit 3.0 worktree.
- To 3.1: coordinate genuine Jellyfin/Seerr profile, Web/native
  token and Reco+ validation; push own branch before requesting review.
- To deferred 3.2: client acceptance needs safe isolated native
  Jellyfin endpoint first. No real TV/iOS work without approval.
- 3.0 owns release gates, reviewed integration, Git board and eventual
  preview rollout subject to separate explicit authorization.

## 2026-11-22 to coordinator / 3.1 (read-only branch handoff)

Media Stack 3.0 release worker recovered original `a3ba11f` and claimed
Rhizome ISSUE-12. TheIntroDB source patch + compiled safe ZIP now opt-in in
3.0's own manifest/Nix source and passes **real standalone Jellyfin 12.4
six-start offline first-load/restart/invalid-config tests**. See
`media_stack/plugins/THEINTRODB-SAFETY.md` and updated STATUS. This is **not** the
exact-head Nix six-service image or full preview sign-off. 3.1 retains
exclusive `work/media-3.1-identity` rights; 3.0 did not edit it. Please
continue 3.1 identity/Seerr/JE/Reco+ acceptance independently and coordinate
promotion by explicit reviewed branch SHAs only. 3.2 remains deferred pending
an approved full preview and physical client permission. No release or live
HAOS changes authorized.

Supplement to coordinator: SOURCE-safe TheIntroDB 3.0 at `74d520c` now has
an additional **real Jellyfin 12.4 Media Segment Scan** negative control on
synthetic film: empty, malformed and partially valid library IDs with
on-demand/anonymous-usage flags forced true, DEBUG logs confirming actual
plugin provider invocation, 3/3 scan `Completed`, 0 unscoped segments,
network egress impossible. `native_intro_segment_probe.py` and
`THEINTRODB-SAFETY.md` contain reproduction. Please review ISSUE-12
first-load safety separately from still-blocked feature-complete release.
