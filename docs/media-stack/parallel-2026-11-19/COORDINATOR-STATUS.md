# Media Stack 2.0 coordinator — Rhizome enrollment recovery checkpoint

Updated: 2026-11-21 11:43 AEDT
State: **Legacy coordinator / handoff steward (inactive feature worker)**.
Shared Rhizome production queue is **not yet provisioned**. This is a
Git-only recovery checkpoint; it is NOT an enrollment, claimed job,
disposable-database write or new worker schedule.

## Identity and exclusive ownership

- **Logical worker name:** media-stack-2.0-coordinator
- **Project:** media-stack / ha-openai-tunnel (HAOS entertainment).
- **Existing chat role:** retiring 2.0 coordinator and final-handoff
  reconciler. DO NOT impersonate successor 3.0 or 3.1, start a second
  release integrator, or independently implement old 2.1–2.6 tasks.
- **Owned Git branch:** work/media-integration-2026-11-19, based on
  previous exact commit
  efe6fd9f30b272cc0b4e0d1dcdff2d9ba035aada.
  Own worktree: /data/workspace/haos-media-integration.
  Remote: dawnha at /data/workspace/git-remotes/ha-openai-tunnel.git.
  The original GitHub origin remains suspended/preserved, not a push
  destination. This status update is committed only on the owned branch.
- **Exclusive write scope:** historical 2.0 coordinator branch,
  archived outbox, its STATUS checkpoint and consolidation notes.
  3.0 now exclusively owns the current cross-project media-stack
  coordination board, release integration, and go/no-go; 3.1 owns
  identity/experience. This 2.0 session MUST NOT edit those branches,
  their worktrees, the cross-project board, release/main or live HAOS.
- **Capabilities:** Git fetch/review/diff/status coordination via DawnHA
  Dev Shell, multi-branch handoff verification, source security and
  package provenance review, local Python/Bash integration checks,
  release-gate risk/acceptance documentation.
- **Preferred future work:** verify missing retirement handoffs,
  reconcile and report documented ownership transitions, answer
  coordinator history questions. No new feature development.
- **Schedule:** no recurring task or background process assigned to
  this chat. No automation changed or created. No Rhizome queue
  server/client started. The Dev Shell shell lacks ps/pgrep, so a
  complete process census was not possible; none were launched by
  this checkpoint operation.

## Current objective and completed work

- User decision (2026-11-21): **feature-complete preview BEFORE
  deployment**. Reco+, TheIntroDB intro/skip, subtitle/metadata,
  per-user SSO/Seerr, TV and BookPlayer client acceptance must
  remain explicit release requirements. Digital ebooks 2.7 is
  unrelated research; not a blocker.
- Previous coordinator collected/reviewed all six 2.1–2.6
  implementation branches and merged tested work into this branch.
  Last combined verified host suite: **251 Python tests PASS**:
  133 core, 56 experience, 6 Books, 35 subtitles, 21 Tizen.
  Bash syntax and release_audit.py / local-plugin-ci.sh PASS.
  This is SOURCE/MOCK evidence, not Docker/Nix/Jellyfin/WebKit/
  native device acceptance.
- JE 12.16 audited server-only vendored ZIP SHA256:
  08575302182128f95944897d9bd83ca087ea0cc4e606e37870f974ccba8ad660.
  Patched source SHA256:
  35392ddd81623dea215c081cbed9a9211868835613544b1517dbcf459fe25309.
  Reco+ 1.0.42 review-only ZIP SHA256:
  484b915057f2fd54252ade911ed8f329a92e20321223a79c172053670da0e7eb.
  **Reco+ NOT in the installable manifest.**
- Consolidation and old 2.0 context: docs/media-stack/
  consolidation-2026-11-21/{README.md,RETIRING-WORKERS.md,
  FINAL-2.0.md,RELEASE-GATES.md,HANDOFF-3.0.md,HANDOFF-3.1.md,
  HANDOFF-3.2.md}. The final-handoff request is published at
  docs/media-stack/parallel-2026-11-19/COORDINATOR-OUTBOX.md.
- Successor branches already exist, pushed and clean when last
  verified. **3.0 Release & Integration:**
  work/media-3.0-release @
  b914469e0dab7b87abef6edb5840b20db76ef24f;
  /data/workspace/haos-media-3.0-release.
  **3.1 Identity & Experience:**
  work/media-3.1-identity @
  65fb196df57c217f4b55d1f22bf7383e2d09b25d;
  /data/workspace/haos-media-3.1-experience.
  **3.2 Client Acceptance** (2.4+2.5) deferred pending runnable
  preview/hardware approval; no 3.2 branch/chat yet.
  **2.7 ebooks** independent at
  work/media-ebooks @ 42f96d288a1b7126255dffad709ace88d2049382.

## Exact retiring worker refs and missing handoffs

As checked on 2026-11-21 11:43 AEDT, every expected
docs/media-stack/parallel-2026-11-19/workers/<stream>/
FINAL-HANDOFF-2026-11-21.md is **MISSING** on its own remote branch.

| Worker | Last fetched dawnha branch SHA | Successor |
| --- | --- | --- |
| 2.1 experience | 63a771c92e0466574dff13ad677a74a72d020034 | 3.1 |
| 2.2 profiles | afef7f2c4b9241d015fa9b8a3887f779070a3b05 | 3.1 |
| 2.3 subtitles | 3747882f9111558fb23ad1e6c7c7727241faed3 | 3.0 |
| 2.4 Tizen | f4be3a2ac83eddb8c06c63aa94e480282c6ce991 | deferred 3.2 |
| 2.5 audiobooks | 4876d16c40b172ef527d3a4b032a2d7768c92370 | deferred 3.2 |
| 2.6 plugin runtime | f0776d0c4044c74d4c12ba59303bc4da8ea7d2d6 | 3.0 |

No final SHA has been received from those sessions, so **they are
not confirmed retired**; preserve all existing branches and worktrees.

## Outstanding job suggestions for future Rhizome production queue

These are **potential jobs only**, NOT queued or claimed. The future
orchestrator should deduplicate against already-owned successor work.

1. **Retirement handoff reconciliation — this legacy coordinator
   only if needed.** Dependency: original 2.1–2.6 sessions push their
   FINAL-HANDOFF files. Acceptance: verify six exact dawnha commits,
   no new release/live actions, map remaining blockers to the correct
   3.x owner, leave old branches frozen and report complete status
   to 3.0/3.1. This does not authorize new implementation.
2. **TheIntroDB pre-first-load fail-closed policy — owner 3.0.**
   Dependency: source review of upstream default configuration and
   isolated native Jellyfin test host. Acceptance: no unscoped
   request, scan or on-demand fetch before whitelist, including
   fresh install/restart/config failure; negative tests.
3. **Exact combined Nix/Docker/real Jellyfin/Seerr/WebKit runner
   and release verification — owner 3.0.**
   Dependency: safe isolated Docker/Nix-capable host (WSL via
   dawnha-transfer is candidate), no shared production /media mount.
   Acceptance: reproducible exact SHA build, six-service startup,
   native plugin load, restart/rollback, HA Web and native user auth,
   first-boot safety, actual provider download/intro skip and
   visible test evidence. No deployment.
4. **Real two-user identity/JE/Reco+/Seerr rights — owner 3.1,
   coordination with 3.0's runner.** Acceptance: correct HA subject
   to Jellyfin owner linkage, Web-only token revocation without
   native Quick Connect revocation, no impersonation or implicit
   Seerr request permission, pinned JE /public-config still works,
   Reco+ two-user recommendation API and rollback. Reco+ remains
   review-only until all gates pass.
5. **Physical Tizen Q70A and BookPlayer iOS acceptance — owner 3.2
   when activated.** Dependencies: 3.0 running isolated backend
   and separate user approval for real TV/iOS tests and native
   endpoint. Acceptance: documented WGT signature/provenance
   limitations, actual TV pairing/playback/history/skip and
   audiobook offline/chapters/two-person progress readback/resume.
   No claim that server-side BookPlayer progress upload proves
   client-side remote resume.

## Blockers, boundaries and next steps

- **Critical stop-ship:** selected TheIntroDB 1.3.1.0 can start with
  unrestricted upstream defaults before post-boot library allowlist
  is applied. Existing --validate-options is NOT proof of safety.
- The DawnHA Dev Shell lacks Docker/Nix. Actual Jellyfin 12.4
  /Sessions/Logout, JE /public-config and script denial, Reco+
  per-user API, Seerr rights, WebKit, real OpenSubtitles and intro
  playback, device tests, persistent state/backup/rollback remain
  unverified on current exact HEAD.
- NO live HAOS/TV/iOS changes, public native port opening, release,
  main merge, GitHub push, arbitrary media changes, Rhizome
  disposable DB writes or duplicate queue.
- Next in this session: on a future **poke**, fetch the six original
  worker refs and check only their FINAL-HANDOFF files, reconcile
  any new SHA/risks and report to the 3.x successor **without
  modifying its branch**. Otherwise stand down; 3.0/3.1 run the
  feature-complete work and own ongoing scheduling.
