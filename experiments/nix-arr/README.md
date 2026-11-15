# Nix-built combined Servarr image (systemd-free PoC)

**Experimental, not a HAOS app yet.** This directory evaluates a single OCI image containing Sonarr, Radarr and Prowlarr from one Nix dependency closure, with [runit](https://smarden.org/runit/) managing three independent processes. It does **not** use systemd, cgroup delegation, privileged containers, a Docker socket or host-side Compose.

The [isolated GitHub Actions workflow](../../.github/workflows/nix-arr-experiment.yml) should build the OCI archive, start it with ordinary Docker, and check three HTTP ports plus persistent state directories. It deliberately does **not** create a top-level `config.yaml` or publish an installable HAOS app until the runtime smoke test is reliable.

## Prototype service layout

| Service | HTTP port | Host volume location | Container identity |
| --- | --- | --- | --- |
| Sonarr | 8989 | `/data/sonarr` | UID 2101, shared group 2100 |
| Radarr | 7878 | `/data/radarr` | UID 2102, shared group 2100 |
| Prowlarr | 9696 | `/data/prowlarr` | UID 2103, shared group 2100 |

All launch with external application update mechanisms and explicit persistent paths. PID 1 uses tini to reap orphans/forward signals; runsvdir manages each process. OCI output is produced with `dockerTools.buildLayeredImage`, which permits sharing common runtime closure files. It does **not** combine managed heaps, .NET runtimes *as processes*, or SQLite databases.

**Compatibility uncertainty:** The exact process arguments, update policy env vars, Nix wrapper paths and HAOS constraints need runtime confirmation by CI before this is installable. The initial flake uses the nixos-unstable input; commit its generated `flake.lock` before treating builds as reproducible.

## Build locally (Linux x86-64, Nix + Docker required)

~~~sh
cd experiments/nix-arr
nix flake lock
nix build -L .#arrImage
docker load -i result
docker run --rm -p 127.0.0.1:8989:8989 -p 127.0.0.1:7878:7878 -p 127.0.0.1:9696:9696 \
  -v "$(pwd)/data:/data" haos-nix-arr-probe:ci
~~~

This command is for a **disposable environment**, not the HAOS host. Check local data permissions first; the image expects to create three directories under `/data`.

## Next milestones

1. Obtain a green GitHub build+runtime smoke test and commit `flake.lock`. Do not add the app to the store while this is unverified.
2. Verify orderly stop/restart and persistent state across recreation, without migrating production data.
3. Verify non-root identities, shared media paths, download import/hardlinks, environment variables and read/write permissions.
4. Decide the HAOS manifest for one combined app (Ingress router vs exposed ports; supported storage mappings; backup). Choose fixed ports and secure access before exposing them on the LAN.
5. Add an API configuration reconciler **only** after assessing Nixflix/Nixarr/Declarr/Buildarr prior art.
6. Later consider Jellyfin and downloader/VPN as **separate Supervisor apps**, not part of this combined container.

Discuss decisions in [the media stack handoff](../../docs/media-stack/README.md). The existing OpenAI tunnel and OAuth variants must remain unaffected.
