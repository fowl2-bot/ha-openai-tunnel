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

Seerr is still unsafe to enable: ISSUE-14 has offline candidate
zero-rights account creation + owner-Quick Connect linking; exact
pinned Seerr 3.5.2 API behaviour, local login disable, per-person
cookies/CSRF and no default import/grant still require genuine tests.
The Seerr browser route intentionally returns 503 pending acceptance.
Do not promote or un-fail-close it based on synthetic/mock tests.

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
5. First test exact Seerr 3.5.2 two-nonadmin pre-provisioned zero-rights
   linking, duplicate/orphan/retry handling, identity cookie isolation,
   local-login disable and CSRF. Then complete all six-service cold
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
