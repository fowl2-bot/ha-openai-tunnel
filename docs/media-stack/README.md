# HAOS media stack — design handoff for Codex

> **Current implementation:** This November 15 design document is historical; the SSO preview is now working. For live architecture and the open Jellyfin native-device onboarding PR, read [the 2026-11-19 session handover](handover-2026-11-19.md) first.

**Status:** design discussion, not a deployed media stack. **Updated:** 2026-11-15.

This repository already contains several HAOS apps and a systemd/cgroup diagnostic app. This proposal is for **Jellyfin + Sonarr/Radarr/Prowlarr + downloader/VPN on the existing Home Assistant OS host**, with configuration defined in GitHub and built reproducibly using Nix. It is *not* a request to move media services to a separate NixOS host.

Read:
- [Architecture and decisions](architecture.md)
- [Systemd feasibility and test plan](systemd-feasibility.md)
- [Prior art and reuse opportunities](prior-art.md)
- [Open questions and next work](open-questions.md)
- [API key provisioning and HAOS integration security](provisioning.md) — verified env-based bootstrapping, remaining secure-enrollment gap

## Working design

1. Keep **HAOS Supervisor** responsible for app installation, lifecycle, updates, permissions and supported mounts.
2. Use a **pinned Nix source** (flake / nixpkgs revision) to package applications, common libraries and nonsecret configuration into OCI images, then produce HAOS app manifests.
3. Start with **Sonarr + Radarr + Prowlarr grouped** in one image. Separate Jellyfin where GPU/updates warrant it, and put the downloader/VPN on its own network/security boundary. Grouping must remain configurable.
4. **Investigate systemd inside an HAOS app first**, because if safe/working, existing NixOS service and unit machinery may be reusable. If not, fall back to a Nix-built image with s6 or another minimal supervisor. Do not build a generic portable-services abstraction as a prerequisite.
5. Keep application state/media on persistent volumes; don't confuse Git configuration with a database or secret backup. App-specific API settings may need a reconciler.
6. Local-first and reliable; don't request privileged Docker mode or unrestricted host cgroup access as the production solution.

## Existing repository (checked 2026-11-15)

- `openai_tunnel/`: working/experimental MCP tunnel.
- `openai_tunnel_oauth/`: separate OAuth experiment.
- `systemd_probe/`: diagnostic app; this is **not** a production systemd-on-HAOS implementation.
- `scripts/haos_apps.py` and `.github/workflows/release.yml`: discover HAOS apps, build declared architectures, per-app versions/changelogs. They do **not** yet build Nix media images or deploy Compose-style groups.

**Avoid changing the working tunnel apps while investigating media deployment.** Whether media apps belong in this repository or in a new dedicated one remains open.

## Verified vs unknown

**Observed in prior HAOS probe (2026-11-11):** the app saw cgroup v2 mounted read-only; its `mkdir` child-cgroup attempt returned "Read-only file system". The available notes do not establish a successful systemd-managed unit. See the detailed test plan.

**Not established:** that HAOS Supervisor exposes writable *delegated* cgroups; that NixOS modules work in a Docker image on HAOS; that Nixarr/Nixflix modules can be imported unchanged; that a fully declarative stack can be installed/updated through GitHub without manual HAOS interactions.

## Suggested starting task for Codex

Inspect the systemd probe and current Supervisor app/container creation code, reproduce the cgroup limitation in a disposable test environment, then seek the **smallest safely delegated cgroup subtree** solution. Record evidence and negative security tests. If not safely possible, move to the combined Nix OCI + s6 approach.

Document decisions and actual test results in `open-questions.md`. First confirm existing upstream issues/implementations rather than recreating their work.
