# Prior art / reuse-first research

**Updated:** 2026-11-15. Links identify existing projects to verify in code and issues before reuse. This is not a promise of maintenance or compatibility.

| Project | Relevant scope | Gap to verify |
| --- | --- | --- |
| [Nixarr](https://nixarr.com/) ([source](https://github.com/nix-media-server/nixarr)) | NixOS media modules, permissions, VPN, state/settings | What can run without a native NixOS boot/systemd? |
| [Nixflix](https://github.com/kiriwalawren/nixflix) | Media service integration and API-driven declarative settings | Are reconcilers separable from NixOS module activation? |
| [nixpkgs](https://github.com/NixOS/nixpkgs) | Media packages, systemd units, buildDotnetModule and Nix OCI tools | Which actual pinned runtime/package versions share dependencies? |
| [alexbelgium HAOS apps](https://github.com/alexbelgium/hassio-addons) | Individual media apps, HAOS mount/ingress/hardware patterns | Existing functionality vs our custom packaging |
| [Home Assistant Community Apps](https://github.com/hassio-addons/repository) | Supervisor-managed app ecosystem | Which individual apps can remain rather than be replaced? |
| [haos-app-converter](https://github.com/axute/haos-app-converter) | Image-to-HAOS app packaging | Actual Compose support, semantics and maintenance |
| [compose2nix](https://github.com/aksiksi/compose2nix) | Compose-to-NixOS translation | Targets NixOS, not HAOS |
| [arr-in-one](https://hub.docker.com/r/thespad/arr-in-one) | Multiple *arr services in one image | Combined container is prior art, not novelty |
| [Declarr](https://github.com/upidapi/declarr), [Buildarr](https://github.com/buildarr), [Recyclarr](https://github.com/recyclarr/recyclarr), [Configarr](https://github.com/raydak-labs/configarr) | Declarative API configuration/sync | Different coverage, secrets, destructive prune defaults |
| [NixOS modular services](https://wiki.nixos.org/wiki/Modular_Services) | Service-manager-independent unit descriptions | Secondary if systemd works |

Before implementing: compare Nixarr/Nixflix service definitions, licensing, history and settings reconciliation; inspect systemd activation requirements; check HAOS Supervisor app constraints and existing feature requests.

Possible upstream contributions (not verified originality): safe cgroup delegation support for Supervisor; Nix/OCI→HAOS app build packaging; a narrow adapter for media module reuse; better cross-app config reconciliation.

**Already solved elsewhere:** generic Jellyfin/*arr stacks, putting several arrs in one container, Nix store dependency reuse, and most basic REST settings synchronization. Do not reimplement just for novelty.
