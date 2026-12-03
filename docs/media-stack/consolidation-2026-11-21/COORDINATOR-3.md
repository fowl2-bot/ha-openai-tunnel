# Media Stack 3.x — active coordinator recovery

## CURRENT — 23 November 2026: approved household Seerr role and review routing

**This is the operative policy; previous zero-rights research below is
historical and superseded.** Owner-approved dedicated household Seerr
uses the unmodified pinned 3.5.2 permission model. Each approved member
has exactly REQUEST32 + AUTO_APPROVE128 + MANAGE_REQUESTS16 = **176**;
ADMIN2 and MANAGE_USERS8 remain privileged (initial owner ADMIN).
Disable newPlexLogin; use controlled, owner-approved HA/Jellyfin/Seerr
enrolment, no guest auto-creation, no shared admin browser sessions.
3.1 retired the six-site zero-rights source patch and verifier at exact
local SHA 5dc43e1ab97e67bb988d75b8fedbeab8670387a9. The old
source-only ISSUE-62 compatibility gate is not needed for the chosen
standard Seerr build. Canonical 3.1 design:
docs/media-stack/SEERR-HOUSEHOLD-PERMISSIONS.md.

3.1 reports 307 host-only tests; patch-free per-user Quick Connect,
roster and request policy are still UNWIRED. Native pinned Seerr 3.5.2
permissions/autoapproval, trusted account creation, two distinct
sessions, logout, CSRF, nginx and rollback are NOT proven; browser
/seerr/* must stay 503 and full preview/release STOP-SHIP.
3.0 ISSUE-43 independent native JE review DONE; ISSUE-20 positive
intro remains REVIEW with separate RZ ISSUE-67 assigned to 3.1
for a source-and-retained-artifact review (READY, unclaimed).
ISSUE-13 Nix/six-service runner OPEN; no approved non-GitHub host.

User forbids use of the dead GitHub account entirely: no GitHub auth,
API, origin push, hosted CI, releases or recovery attempts.
All Git coordination stays on the DawnHA remote/Rhizome.
The coordinator does NOT edit specialist branches or activate Seerr.

---

Updated: 2026-11-22 21:28 AEDT
Logical role: media-stack-3-coordinator
Chat binding: local-self-3c4fb4ed8403426d99af37552fefcc27
Binding type: unique Rhizome local alias for this ORIGINAL user conversation;
NOT a platform-attested ChatGPT conversation ID.
Rhizome turn at activation: 3611111f-f4f5-4b8a-9c0c-cf7326072a65
Rhizome initial job: ISSUE-11 (handoff reconciliation).
Git write scope: /data/workspace/haos-media-integration,
branch work/media-integration-2026-11-19, dawnha remote.
No automation or recurring schedule assigned to this coordinator chat.
Original 2.0 role is reference-only and no longer has write scope.
Ownership transfer approved by meta coordination ISSUE-39 (done), and
ISSUE-11 owner now media-stack-3-coordinator.
No worktree or branch replacement; preserve predecessor history.

## Ownership and boundaries

- This session: cross-stream sequencing, handoffs, independent review
  routing, current release-gate truth, worker messages and decisions.
  Do not perform specialist release/identity implementation here.
- media-stack-3.0-release: work/media-3.0-release; sole owner of
  release implementation, native preview, Nix/Docker, Jellyfin plugin
  runtime and rollback. Do not edit or claim its issues.
- media-stack-3.1-identity: work/media-3.1-identity; sole owner of
  HA household identity, Web SSO, Seerr user/session security and
  native-user rights. Do not edit or claim its issues.
- Deferred 3.2: Samsung Tizen and BookPlayer/iOS acceptance, after an
  isolated backend and explicit approval for real physical clients.
- 2.7 ebooks is a separate parked tangent. No live HAOS, device,
  shared production secrets, release/main, public ports or schedules
  may be changed as a consequence of this coordination work.
- Git/Rhizome are the working record, NOT the context of the chat or
  an automation last-run timestamp. Re-fetch before new decisions.
- The external coordination/media-stack.md board was still stale
  (says 3.0 is coordinator and old final handoffs are missing) at
  this inspection. Do NOT write outside this role's registered
  worktree simply to refresh it. Request its owner to reconcile
  and/or migrate the board to an authorized checkout.

## Six final legacy handoffs independently verified

All six expected FINAL-HANDOFF-2026-11-21.md documents exist on their
original pushed branches; their implementation ownership has ceased.
This verifies archival presence, not 3.0/3.1 integration acceptance.

| Legacy stream | Original remote branch | Exact verified HEAD |
| --- | --- | --- |
| 2.1 experience | work/media-experience | b25e0dcccc95253c036ab254129e89bba945b91e |
| 2.2 profiles | work/media-profiles | 698f52d0a3912e3828a007af57a8ca8b3c8fbcb8 |
| 2.3 subtitles | work/media-subtitles | 7f074d86c219853d469bf0cd072b05ef2f84ac18 |
| 2.4 Tizen | work/media-tizen | c7dbc0b0839b96a90d5ffc15a4689f0f4bc53786 |
| 2.5 books | work/media-books | 571ead509d2015564724b35ba375904bed5a8714 |
| 2.6 plugin runtime | work/media-plugin-runtime | 816449370b4c135beffcf5051f51b19871df42b4 |

Exact paths per stream: docs/media-stack/parallel-2026-11-19/
workers/<stream>/FINAL-HANDOFF-2026-11-21.md.
Verification: git cat-file -e and git show against DawnHA fetched refs.
No merge, force push or old worker reactivation.

## Current specialist source evidence at this inspection

- 3.0 HEAD 025842c9bca26e33ff0b89fe440d5af408d043b3.
  ISSUE-12 TheIntroDB first-start safety DONE, independently
  reviewed through 3.1 ISSUE-30 DONE (source-scope approval only).
  ISSUE-20 positive isolated native/synthetic segment in REVIEW.
  ISSUE-35 HTTP 429/503 fallback/restart in REVIEW.
  ISSUE-38 real isolated Jellyfin 12.4 native two-user Quick Connect,
  distinct favourites/watch history, cross-user 403, one-token logout
  401, persistence after restart — in REVIEW. Owner-reported 255/255
  host CI and plugin audits; NOT independently re-run by coordinator.
  Exact full six-service/Seerr/WebKit preview remains STOP-SHIP.
- 3.1 HEAD c37d79b66b49070ca9f6d69aa6f083a570574d25.
  ISSUE-21 Seerr pre-write fail closed DONE.
  ISSUE-14 READY after 3.0 independent ISSUE-36 review requested
  changes. Shared Seerr-admin browser SSO is disabled with 503;
  an offline Seerr Quick Connect + cookie→HA identity candidate
  is prototyped but NOT enabled or native accepted. Owner-reported
  259 host-only checks; real per-person Seerr sessions and Nix
  nginx/cookie/CSRF checks outstanding.
- 3.1's branch contains changes not merged to 3.0; do not copy the
  3.1 Seerr Quick Connect prototype into a release until native
  acceptance and explicit review of the security contract.
- ISSUE-13 whole isolated six-service runner remains OPEN, not
  proof of acceptance or an automatically claimable work item.
- The required acceptance contract remains RELEASE-GATES.md.
  No premature deployment, no reduced MVP or silent feature loss.

## Current coordination order

1. 3.1: finish ISSUE-14 with *nonadmin, owner-bound* per-HA Seerr
   session and permissions, no auto-grants or shared-admin browser
   credentials. Validate against pinned real Jellyfin/Seerr/nginx;
   keep Seerr browser entrypoints blocked until then.
2. 3.0: independently review 3.1 when ready, and close ISSUE-35
   and ISSUE-38 reviews with specific tests (not a self-approval).
3. 3.0: establish exact-head disposable full Nix/six-service
   first boot, restart, backup/restore/rollback, safe plugin
   native JE + Reco+ + intro/subtitle/media and lifecycle.
   If ISSUE-13 is blocked/open, coordinate a valid, safe READY
   acceptance job rather than silently forcing its status.
4. 3.0 integrates reviewed 3.1 changes on its OWN branch with
   host and native regression testing, then WebKit browser proof.
5. Only after runnable backend, activate 3.2 for approved real
   Samsung Q70A and BookPlayer/iOS evidence, without omitting
   either from feature-complete preview. User decides release.

## Recovery instructions

At every resumed turn read the CURRENT Rhizome PROTOCOL.md (archived
ENROLLMENT/WAKE docs are historical), verify registry role, saved
local chat alias, current Git heads/status, inbox and active attempts.
Begin role-bound turn; claim only owned READY issue with worktree
guard before any modifications; checkpoint after material progress,
finish issue and turn before ending. Send addressed mail; messages
do not wake sleeping chats. Never create automations without explicit
authority. Preserve this file and the original coordinator STATUS
as Git recovery evidence; avoid repetitive no-change commits.

## Historical Seerr zero-rights investigation (ISSUE-21/52/62)

Earlier source research proved that Seerr 3.5.2 POST /user ignores
caller permissions:0 and uses mutable global defaultPermissions.
A six-route zero-rights patch was proposed and reviewed source-only,
but **retired** by the explicit household role-176 decision above.
These historical issues are not current build gates; inspect Git if
the previous security rationale is needed.

## 22 November 2026 — user explicitly forbids GitHub (ISSUE-58)

User confirms the GitHub account is dead and orders: do not attempt it.
**No gh/GitHub API/login/recovery, origin pushes, Actions, hosted CI,
or GitHub publishing for Media Stack.** This supersedes old ISSUE-50
GitHub runner proposals; earlier procedural commands are historical
Git only, not to be run. Use DawnHA bare Git remote/RZ and current
safe native Jellyfin tests. Full Seerr/nginx/Nix six-service runner
remains unavailable and requires separate user/host/resource approval
on a non-GitHub disposable host. WSL is still occupied by CatPlay,
and heavy installs/builds on DawnHA are not approved.
See RUNNER-FEASIBILITY-2026-11-22.md for the updated concise policy.
ISSUE-43 independent review requested retained redacted native
HTTP A/B 403 receipts; 3.0 owns the evidence rerun and issue.
ISSUE-14 3.1-owned, still offline and browser HTTP 503.
ISSUE-20 security review requires established independent reviewer.
No live HAOS/device/release/schedule changes authorized by this note.
