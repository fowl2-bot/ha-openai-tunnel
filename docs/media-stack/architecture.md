# Nix-managed media services on HAOS — architecture

**Status:** design discussion, no media deployment committed. See [handoff](README.md), [systemd feasibility](systemd-feasibility.md), [open questions](open-questions.md).

## Goals and constraints

- **Run on Home Assistant OS**, not a second NixOS machine.
- GitHub with pinned Nix inputs as declarative source of truth. No plaintext secrets or live databases in Git or immutable images.
- Supervisor-managed HAOS apps, not unmanaged Compose containers on the host.
- Reuse existing Nixarr/Nixflix/nixpkgs and HAOS media packaging rather than inventing a new media stack.
- Group some services into one app; deploy others separately. Reliability, local-first operation and supported updates matter more than theoretical minimal overhead.
- Preserve working tunnel apps in this repository while experimenting.

## Tentative topology

~~~text
GitHub: pinned Nix flake + service settings + grouping
                  │
                  ▼
       OCI images / HAOS app manifests
                  │
             HAOS Supervisor
                  │
     ┌────────────┼────────────────────┐
     ▼            ▼                    ▼
 Combined *arr   Jellyfin app    Downloader/VPN app
 Sonarr           GPU/FFmpeg      isolated networking
 Radarr           own lifecycle  own lifecycle
 Prowlarr
     └────────────┼────────────────────┘
                  ▼
       persistent config + media/download mounts
                  │
          optional settings reconciler
~~~

Initial grouping preference: **Sonarr/Radarr/Prowlarr together**, separate Jellyfin and downloader/VPN. Group boundaries should remain configurable.

## Combined image and shared dependencies

A Nix-built closure can share *files* for compatible .NET runtime and native libraries across Sonarr, Radarr, Prowlarr. It **does not merge** their managed processes, heaps, GCs, JIT state, caches or application databases. Independently built OCI images can sometimes share identical layers, too. We will start with a combined *arr group per the user preference; further generic deduplication benchmarking is not a prerequisite. Confirm actual .NET runtime compatibility in the pinned nixpkgs commit.

## Process supervision choices

| Mode | Advantage | Barrier | Status |
| --- | --- | --- | --- |
| Full NixOS-derived OCI container, systemd PID 1 | Reuse NixOS modules, service units, activation machinery | Default HAOS app sees cgroup v2 **read-only**; must prove safe delegation and test unit support | Preferred investigation |
| Nix-built OCI + s6/runit | Reproducible, shared dependency closure without systemd cgroups | Need to adapt module launch/activation/systemd semantics | Fallback |
| Several HAOS apps | Independent lifecycles/security/device rights | Cross-app storage, networking, configuration and readiness | Complementary |
| Compose → app generator | Existing stack recipes | Volume/network/secret/dependency mismatch | Research, not primary design |
| Raw Docker Compose on HAOS host | Familiar | Outside Supervisor ownership, maintenance and backup expectations | Not a production goal |

If systemd works safely, a portable service abstraction is largely unnecessary. If it doesn't, prefer a narrow adaptation of existing media modules before developing a new generalized service model.

## Proposed configuration model (not implemented)

Keep *services* separate from *deployment grouping*. Illustrative only:

~~~nix
{
  services.sonarr.enable = true;
  services.radarr.enable = true;
  services.prowlarr.enable = true;
  deployment.groups.arr = [ "sonarr" "radarr" "prowlarr" ];
  deployment.groups.jellyfin = [ "jellyfin" ];
  deployment.groups.downloader = [ "qbittorrent" ];
}
~~~

Do not create this Nix API until existing Nixarr/Nixflix modules have been evaluated.

## HAOS integration design considerations

**Storage:** Use supported persistent `/data` and shared media mounts. Carefully verify filesystem boundaries for hardlinks, UID/GID ownership and permission mapping (second disk/SMB/NAS). Separate app databases/SQLite state must survive image updates, and backups/restores must be consistent.

**Networking:** App-to-app communication via supported Supervisor networking/DNS. Compose `depends_on` is not enough; services and API reconcilers need readiness retries. VPN downloader requires explicit kill-switch/DNS policy and tests. Do not broaden capabilities blindly.

**Ingress/UI:** One combined *arr app has several HTTP interfaces. HAOS ingress doesn't automatically expose multiple independent panels for one app. Compare published ports with a minimal router inside the app.

**Jellyfin:** Hardware accelerated transcoding needs video-device mappings and compatible FFmpeg on the real x86-64 host. Keep it separate if that yields safer permissions and independent upgrades.

**Configuration:** Select existing declarative settings reconciliation (Nixflix/Nixarr or standalone Declarr/Buildarr/Recyclarr/Configarr) after checking scope, secrets and potentially destructive prune behaviour.

**Lifecycle:** Supervisor should own app updates and restarts; internally grouped processes need correct shutdown/restart/logging and a DB migration/rollback plan. CI building an OCI image isn't equivalent to installing/updating it on HAOS.

**Secrets:** No VPN keys, indexer credentials or API tokens in Nix store derivations, public Git, OCI layers or diagnostics. Explore run-time HAOS settings or another supported secret injection approach.

## Repository organization and rename

Currently `fowl2-bot/ha-openai-tunnel` hosts `openai_tunnel/`, `openai_tunnel_oauth/`, `systemd_probe/`, and a generic `scripts/haos_apps.py` release planner. It does **not yet** generate Nix media apps.

Proposed broader repository name: **`fowl2-bot/haos-apps`**. GitHub rename has **not yet happened**; don't assume old links stop working or HAOS app registrations migrate automatically. HAOS assigns repository IDs from the **registered URL hash**. Keep existing registered URL (using GitHub redirect) rather than remove/re-add and accidentally change installed app identities. See [HAOS repository documentation](https://contributors.home-assistant.io/apps/guides/repository/) and [Supervisor rename issue](https://github.com/home-assistant/supervisor/issues/7079).
