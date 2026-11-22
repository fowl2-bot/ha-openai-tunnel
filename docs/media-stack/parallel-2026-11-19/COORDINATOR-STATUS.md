**CURRENT SEERR DESIGN (2026-11-23):** User approved standard Seerr household permission 176 (REQUEST32, AUTO_APPROVE128, MANAGE_REQUESTS16), not the old zero-rights source patch. 3.1 owns controlled enrolment/SSO and native testing; browser 503 and release STOP-SHIP. See COORDINATOR-3.md.

**CURRENT NO-GITHUB RULE (2026-11-22):** User confirmed dead GitHub account. No authentication, recovery, API, Actions, GitHub/origin push or hosted CI. Use DawnHA Git/Rhizome only; see current RUNNER-FEASIBILITY-2026-11-22.md and COORDINATOR-3.md. Historical CI proposals are superseded.

# Media Stack 3.x coordinator — current role notice

Updated: 2026-11-22 21:28 AEDT

**Current identity:** media-stack-3-coordinator (approved user-directed
role transfer from historical 2.0). This original conversation owns
work/media-integration-2026-11-19 only. Rhizome local chat alias:
local-self-3c4fb4ed8403426d99af37552fefcc27. No automation.
Active recovery and exact handoff/gate inventory: see
docs/media-stack/consolidation-2026-11-21/COORDINATOR-3.md.
Legacy 2.0 coordinator is now historical/no writable worktree;
3.0 owns release, 3.1 owns identity, 3.x coordination lives here.

---

## Prior 2.0 historical checkpoint (superseded for current ownership)

# Media Stack 2.0 coordinator — Rhizome enrollment recovery checkpoint

Updated: 2026-11-22 19:29 AEDT
State: **Legacy coordinator / handoff steward (inactive feature worker)**.
Shared Rhizome production queue is **operational** at
/data/workspace/meta-orchestrator with separate durable state at
/data/workspace/meta-orchestrator-state. Read ENROLLMENT.md, README.md
and config/workers.json on 2026-11-21. Exact registered worker ID
media-stack-2.0-coordinator matches this chat and owned branch.
This is an owner acknowledgment and Git checkpoint, NOT a claim,
a new queue, a scheduled process or an authorization transfer.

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
  this chat. No automation changed or created. No Rhizome daemon
  or long-running worker client started. The workq.py CLI was invoked
  for read-only registry/queue/context inspection. The Dev Shell shell lacks ps/pgrep, so a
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

## Rhizome production queue check — 2026-11-21 12:03 AEDT

- Identity: media-stack-2.0-coordinator (registry
  state prepared-handoff-only, existing branch/role unchanged).
- Ready-only jobs inspected. **No job with this owner's label is
  ready.** Media ISSUE-12 is exclusively 3.0 release, ISSUE-14 is
  exclusively 3.1 identity; do not take their jobs.
- This owner's matching **ISSUE-11**, "Media Stack: reconcile six
  retiring worker handoffs", is currently **open**, is_claimable
  false; no active lease, context or prior attempt. No claim
  attempted, no status altered. Await issue promotion by queue owner
  after the explicit Git handoff dependency is fulfilled or otherwise
  authorized; do not self-promote.
- Original worker refs still have **no six FINAL-HANDOFF-2026-11-21.md**
  files at their expected own-branch paths (experience, profiles,
  subtitles, tizen, books, plugin-runtime). No independent retirement
  verified; neither successor branch was modified.
- Exact current pre-checkpoint HEAD:
  4c1bc972bdc5d652cde97a5109116ce9682f7e55.
  This addendum will be committed/pushed only on the owned legacy
  coordinator branch, whose new commit SHA is the recovery target.
- Suitable future work when ISSUE-11 is claimable: verify each
  original branch and exact final SHA; read actual handoff contents
  for previously hidden risks; report status to the 3.0/3.1 owners.
  Acceptance: six verified handoffs or an explicit missing list,
  with no Git merge, live HAOS, TV/iOS change or release.
- No new processes, automations or schedules were created; no
  heavy builds or device operations. Git remains technical authority.

## Historical reference-only wake decision — 2026-11-21 12:32 AEDT

- Read /data/workspace/meta-orchestrator/docs/WAKE-REGISTRATION.md
  and docs/REFERENCE-THREADS.md. This **legacy retiring 2.0
  coordinator is historical/reference-only**, not an active
  worker eligible for a wake handle. The source registry already
  marks media-stack-2.0-coordinator as prepared-handoff-only.
- **No tools/wakeq.py request, permit, attach or finish calls; no
  ChatGPT automation, schedule or Rhizome claim.** Do not silently
  transition to 3.0 or 3.1. Historical thread registration in
  config/reference_threads.json is solely the Rhizome coordinator's
  responsibility, not a permission to edit that registry here.
- Reference checkpoint source: ha-openai-tunnel Git branch
  work/media-integration-2026-11-19 at pre-update HEAD
  facc65a4fdc0f8dcd55dd0f6ae30093dda246fa3.
  The final pushed commit containing this addendum is the exact
  current recovery ref; verify with git rev-parse HEAD.
- Preserved prior context: 2.1–2.6 branch integration complete;
  251 prior host tests PASS and audited JE/Reco+ offline artifacts;
  feature-complete preview is required before deployment;
  TheIntroDB first-load safety and full real-service/device tests
  remain outstanding for successors. Six final worker handoff
  files were absent at last verification; ISSUE-11 remains OPEN
  but **must not be claimed from this historical thread**.
- Future idea only: verify frozen 2.x handoff SHA/content and
  report surprises to 3.0/3.1 **only when explicitly resumed**.
  No new implementation, worker heartbeat, budget, follow-up task,
  or schedule. Preserve branches, worktrees and Git authority.
- Running processes: none launched or maintained by this session.
  No live HAOS, TV, iOS, root ports, external origin or release
  changes. Reply in this original chat when manually invoked.

## Final handoff discovery and next-move plan — 2026-11-21 15:38 AEDT

- This historical 2.0 coordinator performed a read-only Git/Rhizome
  review when asked to PLAN next steps. The six previously missing
  original worker FINAL-HANDOFF-2026-11-21.md files **ARE NOW ALL
  PRESENT** in their own pushed branch refs. Exact observed final
  branch heads:
  - 2.1 experience b25e0dc (work/media-experience);
  - 2.2 profiles e72d543 (work/media-profiles);
  - 2.3 subtitles 7f074d8 (work/media-subtitles);
  - 2.4 Tizen c7dbc0b (work/media-tizen);
  - 2.5 audiobooks 571ead5 (work/media-books);
  - 2.6 plugin runtime 8164493 (work/media-plugin-runtime).
  Presence verified by git cat-file -e and final handoff content
  sampled via git show; this is NOT successor acceptance/merge.
- Successor 3.0 work/media-3.0-release remains b914469
  and 3.1 work/media-3.1-identity remains 65fb196,
  with their older STATUS files still saying final handoffs are
  missing. Their owners must now fetch/acknowledge/reconcile handoffs
  and update own STATUS. No edits to successor branches here.
- Rhizome ISSUE-11 remains open, not claimable. ISSUE-12
  (TheIntroDB fail-closed boot) ready and owned exclusively by 3.0;
  ISSUE-14 (identity/Seerr) ready and owned exclusively by 3.1;
  ISSUE-13 isolated runtime runner open, not claimable.
  No attempts/leases taken from this historical chat.
- Proposed execution order: (1) 3.0+3.1 integrate handoff
  knowledge; (2) 3.0 fix pre-first-load TheIntroDB policy and
  validate negative tests while safely establishing isolated
  Docker/Nix-capable runner (e.g., inspect Laptop WSL without
  altering live HAOS); (3) 3.1 validate per-user Jellyfin Web
  session/link/unlink/native token survival and Seerr zero-default
  rights; (4) 3.0 test six-service exact-head build, genuine
  plugins/intro/subtitles, startup/restart/rollback/backup;
  (5) activate 3.2 client acceptance only with working preview,
  explicit user approval for Q70A TV and iOS testing;
  (6) release decision only when all required gates pass.
- User decision remains feature-complete preview before any live
  deployment. Ebooks 2.7 stays parked and unrelated. No device
  changes, schedules, builds, release, branch merges or new queue
  jobs were undertaken by this reference-only session.
- This is a recovery checkpoint, not ownership transfer or
  activation. The future historical entry belongs to the
  meta-orchestrator coordinator.

## Chat-session visibility correction — 2026-11-22 08:46 AEDT

- User reports no visible ChatGPT 3.0 or 3.1 conversations. Earlier
  legacy coordinator advice incorrectly equated prepared Git
  worktrees/branches with created ChatGPT conversations.
  **Git branches cannot themselves open a user-visible chat**;
  this historic 2.0 session has no chat-creation action.
- 3.0 work/media-3.0-release remote HEAD remains
  b914469e0dab7b87abef6edb5840b20db76ef24f;
  STATUS 10:39 AEDT 2026-11-21, initial 251 host tests and
  offline plugin audit only. No observed 3.0 follow-up.
- 3.1 work/media-3.1-identity remote HEAD now
  44992ea05a1517a1895d645ca55b59cbba19c63a.
  Its STATUS records a one-off bootstrap task
  6b00dc568dec81918f472b67e4cfc305,
  acknowledged ISSUE-14 and reviewed final 2.1/2.2 handoffs;
  56 offline/mock experience tests PASS. It states
  **chat ID not observable**; this does not confirm the user
  has an accessible persistent ChatGPT conversation.
- All six old worker FINAL-HANDOFF files exist on original
  branch refs as of 2026-11-21. 3.0 still needs to review
  2.3/2.6 handoffs, fix the TheIntroDB first-load safety
  issue (ISSUE-12 ready, owned by 3.0), and arrange isolated
  native runtime verification. 3.1 needs real two-user
  identity/Seerr work without overlapping 3.0 ownership.
- Next: user opens a normal new ChatGPT conversation for 3.0
  and optionally 3.1, then supplies the existing branch and
  HANDOFF-3.x.md instructions. Do not create new automation,
  infer a chat ID, or impersonate 3.0/3.1 from historical 2.0.
- No active Rhizome issue/attempt held by this session; ISSUE-11
  remains open. No new schedules, builds, deployment, hardware
  effects or shared board edits. This Git commit is the
  reference-only recovery checkpoint for the current turn.

## Verified 3.0 ChatGPT automation conversation binding — 2026-11-22 09:07 AEDT

- The user found 3.1 but could not find the 3.0 chat, so the
  historical coordinator rechecked the ChatGPT automation inventory.
- **Existing Media Stack 3.0 — Release** task ID
  6b00de0fcb048191810d9f2abc540a5a is enabled; recorded
  ChatGPT conversation_id
  6b00fa68-4918-83ec-ab9c-c0a50eeeaf90.
  This is a real task-to-conversation record, not an inferred
  conversation. Direct ChatGPT /c/ link not verified in UI.
- Schedule hourly :05 Melbourne; next_run_time at inspection
  2026-11-22T09:05:00+11:00. Latest run_details last run
  34c005b2-9748-8332-8548-411c133a8979 recorded FAILED;
  its saved report was an incomplete 3.0 bootstrap, HEAD
  b914469e0dab7b87abef6edb5840b20db76ef24f,
  ISSUE-12 still unclaimed, TheIntroDB initial-load race unresolved.
  Chat run ref null, delivery unknown: do not equate
  automation association with a user-visible chat.
- 3.1 also has an enabled task/conversation, and the user
  successfully located that session. No need to revive 2.x
  worker conversations, which are frozen handoffs.
- No automation/schedule change, no Rhizome claim, no successor
  branch edit, no live HAOS changes. This historical reference
  received a Git-only checkpoint for the new finding.

## ChatGPT task-to-chat deep-link note — 2026-11-22 09:14 AEDT

- User confirmed the direct ChatGPT /c/ URL based on an actual
  task conversation_id opens the 3.0 associated chat, although
  it is not present in normal chat history/search and contains
  little narrative context. Task ID != conversation ID.
- Detailed method and limits are in docs/media-stack/
  consolidation-2026-11-21/CHATGPT-TASK-CONVERSATION-LINKS.md.
- 3.0 task is currently paused; latest execution was recorded
  failed but Git confirms new 3.0 source commit
  a3ba11f4b543afe7960d33f9e04cdf37c8f617bf.
- 3.0 contains a fail-closed first-start TheIntroDB activation
  gate; safe functioning intro skipping is not yet accepted.
- This historical 2.0 session has not changed schedules,
  Rhizome claims, successors or deployed services.

## Reference-only progress check — 2026-11-22 19:29 AEDT

- This historical 2.0 thread checked latest DawnHA Git and RZ
  and did not claim jobs, create/modify schedules, or write to
  any successor branch or coordination board.
- Active 3.0 branch work/media-3.0-release at 7d6f85824441dcfdb10f36178b247288f25d4962.
  ISSUE-12 review; genuine native isolated Jellyfin 12.4 portable
  startup and 3 negative scoped scanner runs accepted (no actual
  positive nonempty intro segment yet). ISSUE-20 ready after an
  interrupted, clean, pushed valid-GUID scope fixture preparation;
  next: valid synthetic native scan and controlled observing proxy.
- Active 3.1 branch work/media-3.1-identity at 77641a2
  (Fail closed before non-atomic Seerr user imports). ISSUE-14
  review; ISSUE-21 done, pre-write Seerr import refusal
  committed and offline tested. Production cross-user/native
  Jellyfin/Seerr/WebKit acceptance still not done.
- Full six-service Nix release, positive intro and real client
  acceptance remain stop-ship gates; user requires
  feature-complete preview before deployment.
- ISSUE-11 remains open and unclaimed by this historical thread.
  Retiring 2.x final handoffs remain preserved in their own
  historical Git branches. No live HAOS, phones, TV, or release.
