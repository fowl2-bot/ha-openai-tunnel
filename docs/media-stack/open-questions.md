# Open questions / next Codex tasks

**Date:** 2026-11-15. These are research and implementation questions, not established capabilities.

## Decisions / preferences

- **HAOS is the required host**, not a separate NixOS VM/host.
- GitHub + pinned Nix definitions for reproducible images/nonsecret settings; preserve local-first and Supervisor lifecycle.
- **Combine Sonarr/Radarr/Prowlarr initially**, separate hardware-/VPN-bound services when justified.
- Nix dependency sharing already exists; no requirement to re-benchmark a generic all-in-one-vs-separate comparison before progress.
- Explore **systemd first** so NixOS modules can be reused. If secure delegation fails, use Nix-built OCI with s6.
- Preserve working tunnel apps; new experiments must not modify production media or broaden host privileges.

## P0: systemd/security gate

**Q1.** Can Supervisor offer a **default-off writable/delegated cgroup v2 subtree** to one HAOS app without `--privileged`, host cgroup access or sibling escape? Probe on 2026-11-11 reported a read-only mount and failed `mkdir`. Verify Docker API, current Supervisor code, OS Agent interaction, and negative security tests.

**Q2.** If writable cgroups work, can systemd start/stop/restart a real unit, clean up correctly on app restart, and respect resource constraints? Which AppArmor/seccomp/capabilities or NixOS activation functions still fail?

**Q3.** Is there an existing upstream request/PR and what are the maintainers' opinions? Seek a narrow contribution, not “let apps be privileged”.

**Stop/go:** Don't make host modifications until disposable tests establish safety. If unable to achieve safe delegation, document blocker and switch to s6.

## P1: package/module reuse

**Q4.** Which Nixarr/Nixflix/nixpkgs definitions can be reused unchanged, and which assume NixOS boot, systemd, users, tmpfiles or activation?

**Q5.** What is the smallest pinned NixOS-derived OCI image that starts one media service under systemd on an appropriately configured container? Can shared Sonarr/Radarr/Prowlarr .NET dependencies be represented by one closure?

**Q6.** What should the combined app's user/UID/GID, persistent paths, logging, service restart and shutdown semantics be? Is it practical to run each service as a separate non-root user?

## P2: HAOS integration

**Q7.** Storage: how do second disk, SMB/NAS, `/media`, downloads, hardlinks, ACLs, backups and restore interact with Supervisor app mounts? Verify real filesystem boundaries.

**Q8.** VPN/download boundary: app networking/capabilities/kill-switch/DNS leak controls? Avoid accidentally exposing downloader traffic.

**Q9.** Jellyfin: which Intel iGPU devices/FFmpeg drivers and security permissions work on the actual HAOS host?

**Q10.** Multiple UIs: ingress router vs published ports? Cross-app DNS/readiness/`depends_on` equivalent?

**Q11.** Secrets: runtime injection from HAOS or encrypted sources without placing keys in Nix store, OCI images or public Git?

**Q12.** Declarative API sync: reuse Nixflix/Nixarr/Declarr/Buildarr/etc.; idempotence, keys, destructive prune behavior?

**Q13.** Releases/deployment: how to extend `scripts/haos_apps.py` for Nix OCI images and optional grouped app definitions, versus a separate repo? Pinned digests, update approvals and rollback?

**Q14.** GitHub repo rename to **fowl2-bot/haos-apps** (proposed, not done): how to preserve existing HAOS installs when Supervisor identifies repos by URL hash? GitHub redirects old Git paths, but re-registering new URL changes app IDs. See [HAOS repository guide](https://contributors.home-assistant.io/apps/guides/repository/) and [Supervisor issue #7079](https://github.com/home-assistant/supervisor/issues/7079).

## Codex handoff: proposed work order

1. Inspect live HEAD and these docs; check latest issues/prior-art before coding.
2. Get the complete systemd probe log and exact HAOS/Docker/Supervisor versions.
3. Reproduce the cgroup restriction on a **disposable** test host, then investigate minimal scoped delegation and security negative tests.
4. If successful, propose default-off Supervisor change and one-service NixOS OCI PoC; otherwise implement Nix-built OCI + s6 PoC.
5. Compare Nixarr/Nixflix module/config reuse, avoiding new interfaces unless gaps are demonstrated.
6. Only after one service safely works with persistent state, implement the *arr group and separate Jellyfin/downloader boundaries.
7. Prove configuration replay, backup/restore, upgrades and rollback before migrating live data.

For each experiment, record hypothesis, exact source commit and version, code/manifest, redacted output, positive and negative security checks, and clear decision. Avoid broad privileges and changes to the working tunnel apps.
