# Media Stack 3 — isolated preview runner feasibility (current policy)

Updated 22 November 2026 AEDT; coordinator media-stack-3-coordinator.
ISSUE-50 original feasibility and ISSUE-52 corrective Git history are
historical only; this file supersedes the earlier hosted-CI proposal.

## Non-negotiable user restriction

The user confirmed: **GitHub account is dead; do not attempt it.**

GitHub is **NOT a Media Stack runner or source/publishing option**.
Do not use any GitHub account, GitHub Actions, gh CLI auth or refresh,
GitHub API, origin push, GitHub-hosted CI, image publication, or attempt
to recover the dead account. Earlier GitHub Actions test-ref plans,
commands and account-recovery suggestions have been retired and
removed from this operational document. Do not raise them again unless
the user independently changes this restriction. Continue working
locally on the DawnHA bare Git remote, Rhizome and authorized
offline native tests.

No build, hosted test, CI invocation, deployment, media migration,
credential change or automation was authorized by this note.

## Honest current runner status

- Source projects: 3.0 release owner work/media-3.0-release and 3.1
  identity owner work/media-3.1-identity. Coordinator owns ONLY
  work/media-integration-2026-11-19.
- DawnHA Dev Shell has a functioning **portable Jellyfin 12.4**
  no-egress isolated runner (unshare -Urn) and pinned plugins. It
  proves selected Jellyfin native API paths but **NOT** Seerr/nginx,
  six-service Nix/OCI startup, WebKit, physical clients or rollback.
- Last measured DawnHA Dev Shell at ~22:01 AEDT: 4 CPUs,
  MemTotal 7,927,752 kB (~7.56 GiB), MemAvailable 5,947,612 kB
  (~5.67 GiB), SwapTotal 2,616,152 kB (~2.49 GiB), SwapFree
  530,688 kB (~0.51 GiB), ~105 GiB disk free on /data. These
  are snapshots, not a reservation or guaranteed headroom.
- Docker, Podman, Nix, nginx and Node/npm were absent **inside
  that Dev Shell**. No install or heavyweight build on DawnHA is
  approved. Shared HAOS + CatPlay build/USB work and swap headroom
  make concurrent heavy tests unsafe without a new capacity grant.
- Laptop-WSL remains assigned to CatPlay build/recovery, and the
  coordinator has not measured current available RAM/disk/CPU.
  Do not connect/install/build on it for Media Stack without
  separate host/resource-owner and user authorization.

## Candidate NON-GitHub full-runner path (not yet approved)

1. Keep developing/reviewing source and light isolated native Jellyfin
   tests on DawnHA within each worker's existing specific authority.
2. Before seeking real Seerr 3.5.2, nginx and exact-head Nix/OCI
   integration, identify **an already available** disposable x86_64
   Linux test host, or negotiate a future bounded WSL window only
   **after CatPlay releases it**. This requires fresh capacity
   measurements, exclusive resource consent and a reversible rollback
   plan. Do not invent a new server, buy hardware or install tools
   pre-emptively. A provisional *planning* budget is four CPUs,
   >=12 GiB RAM available and >=40 GiB scratch; validate real demand
   before relying on these numbers.
3. Separately request user authorization for the specific non-GitHub
   host, time window, workload, dependencies and network policy.
   Grant must specify test-only, not release/live HAOS.
4. On approval, 3.0 (not coordinator) controls the exact integration
   source SHA and test-runner modifications. Confirm pinned
   Nix/plugin/Seerr sources, no home secrets, synthetic media, private
   network and zero exposed host ports. Test first boot, failure,
   restart, identity/SSO, six service APIs, JE/Reco+/TheIntroDB,
   subtitles, backup/restore and rollback. WebKit and actual
   Samsung/iOS clients remain separately gated.
5. Never convert failed or skipped tests to green release evidence.
   Release remains STOP-SHIP until complete feature acceptance.

## Current Seerr 3.5.2 household policy (approved design, 2026-11-23)

The owner chose **unmodified Seerr 3.5.2** for one dedicated trusted
HA-household instance. Each approved household member has exactly
REQUEST 32 | AUTO_APPROVE 128 | MANAGE_REQUESTS 16 = **176**.
ADMIN 2 and MANAGE_USERS 8 remain privileged roles and are NOT
included in the member mask. The initial owner retains ADMIN.
This permits household members to approve/manage one another's
requests and can trigger downloads; test resource implications.

The earlier custom six-creation-path zero-rights patch was **RETIRED**
by 3.1 at exact local DawnHA Git
5dc43e1ab97e67bb988d75b8fedbeab8670387a9.
The source-only ISSUE-62 review is historical, not an outstanding
custom-image compatibility/build requirement. The earlier v3.5.2
finding (POST /user ignores caller-supplied permissions:0) remains
historically true but does not require a new patch under the approved
trusted household policy.

**Safety conditions still apply:**
- newPlexLogin=false; no automatic new Jellyfin/Seerr account
  enrolment or permissions for guests and unidentified users.
- defaultPermissions=176 only for this trusted dedicated instance,
  not arbitrary existing/general Seerr installations.
- Owner-approved exact HA -> managed non-admin Jellyfin GUID ->
  Seerr principal mapping before browser access, with pre-existing
  roster strictly validated. Unknown, duplicate, elevated or foreign
  users must fail closed; no silent migration or rights repair.
- Distinct user-level Quick Connect/session/cookie, no shared
  administrator credentials, no client-selected user headers.
- Real pinned Seerr 3.5.2 must prove exact bit semantics, actual
  auto-approval/request management, no ADMIN/MANAGE_USERS leakage,
  request-triggered download scope, concurrent enrolment, revocation,
  logout, CSRF, nginx route normalization and browser session rules.
- All current 3.1 auth and roster adaptations are **UNWIRED** and
  host/offline tested only (307 reported tests at 5dc43e1).

Canonical source: 3.1
docs/media-stack/SEERR-HOUSEHOLD-PERMISSIONS.md.
Browser /seerr/* remains 503, ISSUE-14 remains 3.1 owned.
ISSUE-13 full stack runner OPEN; no non-GitHub native runner approved.
ISSUE-67 independently reviews the separate 3.0 ISSUE-20
intro/observing-proxy evidence; do not duplicate or self-approve.
No GitHub access, live HAOS, occupied CatPlay WSL, heavy host
installs, public ports, release or real media changes.
