# Media Stack 3 — isolated preview runner admission proposal

**22 November 2026 AEDT — ISSUE-50, offline feasibility only.**
Coordinator media-stack-3-coordinator.
Specialist HEADs at assessment: 3.0 165f7497052887bd6b5b3f0e1dba68751270f1a5;
3.1 ff081345639835b82b6ce584a9393d75d0472669.
A future run must use its own actual tested SHA.

## Preferred approach: reuse an existing ephemeral CI runner

The repository already has .github/workflows/media-stack.yml.
Its TEST job executes on ubuntu-24.04 with a 60-minute timeout and
read-only contents permission, installs Nix, builds the mediaImage
and ssoPrototypeImage from the pinned flake, loads them into Docker,
and runs six-service, SSO, and optional WebKit tests.
A manual workflow_dispatch or a pull_request runs TEST; the PUBLISH
job is separately conditional on a successful main-branch workflow_run.
These are source-verified workflow conditions, not evidence that every
required current-head acceptance test already exists or works.

**Propose a one-off exact-ref GitHub-hosted TEST, not a new home lab
installation.** It avoids interrupting CatPlay kernel builds and
recovery paths. However pushing an isolated test ref to GitHub and
starting Actions both require separate explicit user approval. No
GitHub push, workflow execution, installation, Docker/Nix build,
HAOS deployment, public image release or schedule change occurred.

Never merge to main or publish artifacts merely to get a test run.
Require anonymous/synthetic media, per-user test IDs and temporary
credentials; no home secrets, household libraries or real API keys.
CI build-time package fetches and runtime test egress are separate:
pin/build/attest deps, then give test services a sealed private network
with no external forwarding, and expose no application host ports.

## Actual acceptance target and stop-ship

The x86_64 Nix image includes six native apps: Seerr 3.5.x (5055),
Jellyfin 12.x (8096), Sonarr (8989), Radarr (7878), Prowlarr (9696)
and qBittorrent-nox (8080). Extra ingress/dashboard, nginx SSO and
identity brokers exist in the experimental variant. Six-service
startup alone does NOT prove full feature-complete preview acceptance.
Exact branch, Nix flake.lock, JE/Reco+/TheIntroDB SHA, subtitles,
Seerr rights, HA Web SSO, two-user cross-access, restart/rollback
and backup/restore are separately mandatory.

**CRITICAL SOURCE-VERIFIED CORRECTION, 2026-11-22 22:05 AEDT.**
The earlier ISSUE-14 local-account workaround was **rejected**.
3.1 verified official Seerr **v3.5.2** source archive SHA256
d4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12.
Source server/routes/user/index.ts POST /user ignores supplied
permissions:0 and instead saves the current mutable global
settings.main.defaultPermissions. Subsequent GET/PUT validation cannot
undo transient over-privilege. Automatic Jellyfin user import/login
is likewise unsafe if account creation inherits mutable defaults.
3.1 **deleted** its unwired candidate and misleading tests at
work/media-3.1-identity SHA
9158ddcbfc3d2050dbb0060ed361a60ccc7aa0f6;
285 host-only tests pass. See docs/media-stack/ISSUE-21-SEERR-ATOMIC.md
on that branch for exact route evidence.

**Production requirement:** either a reviewed source patch/atomic creation
API that commits zero rights before the user/session becomes observable,
with concurrency/partial-failure tests, OR explicitly exclusive trusted
administrative pre-provisioning with independently verified user IDs/rights.
Never rely on a POST body permissions:0, temporary global-default
change without external writer exclusion, subsequent PUT, or the auth
response as proof of zero-rights onboarding.

**Disposable test-only feasibility:** an isolated single-writer Seerr
fixture could set defaultPermissions=0 before fresh account creation,
verify both actual persisted accounts have zero rights, disable automatic
new-user login, then link an existing user by Quick Connect (the source
indicates that linking preserves rights). This does NOT establish safe
multi-writer production onboarding, and the exact native Seerr 3.5.2
Quick Connect/session/nginx behaviour still needs tests. Until then
Seerr browser /seerr/* remains HTTP **503**; no shared admin cookies
or rights-bearing account imports. The full feature-complete preview
and release are STOP-SHIP.

## DawnHA host evidence (read-only, 22 Nov 2026 ~22:01 AEDT)

Dev Shell hostname: 2bd78627-dev-shell-mcp, Linux 6.18.58-haos,
4 logical CPUs, x86_64; cgroup cpu.max and memory.max both max
(not dedicated resource reservations).
- RAM total 7,927,752 kB = ~7.56 GiB
- MemAvailable 5,947,612 kB = ~5.67 GiB
- SwapTotal 2,616,152 kB = ~2.49 GiB
- SwapFree 530,688 kB = ~0.51 GiB (~1.99 GiB in use)
- /data 235 GiB total, 105 GiB available
- existing portable native Jellyfin fixture 713 MiB
- sampled system load 0.18/0.26/0.79, momentary only.

Docker, Podman, Nix, nix-shell, Node, npm, nginx, buildah and
nerdctl are absent from this **Dev Shell environment** (not a
claim about every OS/device in the project). Prior 3.0 Jellyfin
12.4 disposable private native tests function using unshare -Urn.

**Reject heavyweight Nix/Docker install/build on DawnHA now:** high
swap utilisation, shared 8 GiB-class memory and live CatPlay kernel
build/recovery ownership make accidental contention unacceptable.
Free disk does not override CPU, RAM, I/O or service safety.

Laptop-WSL likewise **NOT APPROVED** while supporting CatPlay kernel,
USB and backup SSH. No fresh, reliable WSL memory/disk/process
measurements were obtained (we did NOT connect to or alter WSL);
the previously described ~8 GiB host is not a measured capacity
and might be insufficient to run the full stack alongside CatPlay.

## Explicit pre-run approval and admission gates

1. User approves ONE test-only push to GitHub at a non-main exact
   integration ref and ONE GitHub Actions run. No GitHub release,
   image registry push, main promotion or production secrets. 3.0
   owns any source integration; coordinator never merges 3.1.
2. 3.0 inspects the exact workflow publish guards, Nix flake lock,
   plugin artifacts and provenance, browser image dependency,
   test failure propagation and absence of admin Seerr browser SSO.
   Avoid running a modified workflow that could publish by default.
3. Capture the hosted runner's real free memory, scratch disk, CPUs,
   cgroup limits and actual dependency cache footprint before build.
   A conservative provisional capacity target (NOT proven minimum)
   is four CPUs, >=12 GiB available RAM and >=40 GiB free scratch.
   Standard hosted runner resources are UNVERIFIED; abort if below
   tested needs or if six-process startup cannot remain isolated.
   Existing workflow timeout is 60 minutes; if insufficient, FAIL
   clearly, request reviewed adjustment rather than mask failures.
4. Build-time fetches can use public pinned sources. Runtime six-app
   integration must use an isolated network and synthetic-only
   fixtures. Confirm no published host interfaces, no external
   application egress, no inherited HAOS credentials or mounts.
5. Before any Seerr linking, prove disposable TEST-ONLY exclusive
   pre-provisioning with defaultPermissions=0 and independently read
   back two distinct existing zero-rights users, no concurrent writers
   or auto-create login. Never treat a supplied POST permissions:0 as
   a security control. Verify source-pinned Seerr 3.5.2 linking,
   duplicate/orphan/retry handling, identity cookie isolation, local
   login disable and CSRF. Production still requires separately reviewed
   atomic/exclusive account onboarding. Then complete six-service cold
   start/restart and persisted state, JE/Reco+/TheIntroDB/subtitles,
   media, browser WebKit, backup/restore and rollback acceptance.
   Full negative-security coverage is mandatory; no silent skips.
6. Destroy temporary containers/volumes and credentials when done,
   keep only redacted logs and exact Git/test evidence. No production
   deployment. If capacity, sourcing, permissions or test gates fail,
   stop and report blockage instead of weakening the contract.

## Fallbacks and limits

If the existing GitHub test job cannot fit, propose an ALREADY
available, separately approved disposable x86 Linux VM/runner.
Provisional target: >=12 GiB RAM available, >=40 GiB scratch and
four CPUs, revised after actual demand measurements. Do not build
new infrastructure solely to create more infrastructure.

Only after CatPlay fully releases WSL and user explicitly approves
a bounded window may WSL be measured and evaluated. Do not assume
8 GiB is enough. Current native Jellyfin-only tests on DawnHA are
useful but do NOT replace exact six-service/Seerr WebKit acceptance.

**Current decision: NO RUNNER ADMITTED; user approval pending.**
Rhizome ISSUE-13 stays open for release owner 3.0. ISSUE-20 remains
in REVIEW pending an authorised independent security/release reviewer;
this coordinator's self-grant is not an approval bypass. Samsung
Tizen/BookPlayer physical testing still needs explicit authorization.
No changes to live HAOS, CatPlay resources, automation or releases.


## Conditional test-only invocation and authentication blocker

**NOT AUTHORIZED TO EXECUTE.** Read-only command on DawnHA
(22 November 2026 ~22:41 AEDT) checked gh auth status for the current
fowl2-bot CLI profile and returned HTTP 403, with a GitHub message
"Sorry. Your account was suspended" and an invalid token notice.
This is evidence that current DawnHA CLI credentials CANNOT invoke
GitHub Actions or push an isolated test ref. It does not prove the
status of other accounts or independently establish the cause.
Do not print, copy, rotate or substitute credentials without
separately approved access recovery. Do not assume Git origin can
push merely because the local DawnHA Git remote is healthy.

After account access has legitimately been restored, the user
explicitly approves the test-only source push and run, and 3.0
assembles/audits an exact source integration candidate, these
commands describe a proposed non-main invocation (not executed):

    # Only from the 3.0-authorized source checkout after exact SHAs audited
    git push origin EXACT_REVIEWED_INTEGRATION_SHA:refs/heads/test/media-3-acceptance-20261122
    gh workflow run media-stack.yml --repo fowl2-bot/ha-openai-tunnel --ref test/media-3-acceptance-20261122
    gh run list --repo fowl2-bot/ha-openai-tunnel --workflow media-stack.yml --limit 5

Replace EXACT_REVIEWED_INTEGRATION_SHA with an actual reviewed commit.
Do NOT blindly substitute latest 3.0 HEAD: 3.1's security code is
not yet integrated/accepted, and an old test ref may not contain
the correct workflow version. Prefer an isolated reviewed integration
branch that retains the test workflow exactly and has no secrets.

Source-checked trigger reasoning at 3.0 165f749:
- .github/workflows/media-stack.yml TEST job only runs on
  pull_request or workflow_dispatch. Publishing job requires
  workflow_run from "Validate and release HAOS apps" with a
  successful original push to main; test-only workflow_dispatch
  by itself should NOT meet that publish condition.
- .github/workflows/release.yml main release is triggered by
  push to main, and its release job requires push. No main push,
  no merge, no tag, no production publishing. A standalone
  test branch push without pull request should not trigger it.
- .github/workflows/media-sso-preview.yml is explicitly
  named "Publish experimental ... preview"; do NOT dispatch it.
- Other workflows (e.g. media-tizen.yml) have branch/path
  triggers: inspect ALL changed files/workflow triggers before
  push, and do not assume non-main branches can run no CI.
- The existing media stack workflow still has a warning-only
  path that reports failing WebKit setup/SSO after conditional
  steps. The proposed acceptance must verify those gates truly
  PASS before treating a green aggregate job as release evidence.
- GitHub Actions workflow_dispatch may require the workflow
  to exist on the default branch. Check that and permissions
  with legitimate read access; do not infer from local Git alone.

**No attempted push or dispatch occurred.** Test-only reference and
command are a reviewable plan, not an authorization or runnable
guarantee. Pending legitimate CLI auth, actual source review,
user approval, resource admission and Seerr rights safety gates,
ISSUE-13 and full release stay STOP-SHIP.
