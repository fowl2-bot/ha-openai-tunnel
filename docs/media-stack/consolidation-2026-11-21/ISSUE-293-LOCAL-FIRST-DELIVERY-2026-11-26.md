# ISSUE-293 — Local-first delivery after GitHub account suspension

26 November 2026. **Implementation staged, not deployed.**

## Decision

**Simplified primary path (26 November review): Home Assistant Supervisor
can build local app Dockerfiles itself using Docker BuildKit**, so local
app delivery does not need an image registry, GitHub, Forgejo Actions or a
separate container build runner. Keep the existing bare Git remotes as the
operational source of truth. Forgejo remains an OPTIONAL future source
forge for PR/issue UX; its OCI package registry is OPTIONAL if distributed
prebuilt images become desirable. Never fetch/push the suspended account
or rely on old GHCR images.

Docker automatically shares identical image layers. Supervisor building
locally avoids the transport/cache duplication of separate build host +
registry, but it does not automatically eliminate duplicate contents:
layer reuse requires identical digests. A local Nix store plus resulting
Docker image can temporarily consume MORE host disk. No measured savings
have yet been demonstrated. Rebuild and old cache pruning must be deliberate,
not untested attempts on the live HAOS host.

Use Home Assistant Supervisor's **Local apps** catalogue for local app
discovery. Its files live on HAOS under /local_apps (formerly /addons);
placing app source there does not require a GitHub repository. An app
manifest without an image key is built from its Dockerfile, rather than
pulled from GHCR. The Supervisor app ID changes from 2bd78627_appname to
local_appname: private app data, ingress paths and clients do not move
automatically. **Never uninstall or replace the existing running tunnel or
Dev Shell as a side effect of this migration.**

## Verified starting state

- DawnHA bare source remote /data/workspace/git-remotes/ha-openai-tunnel.git
  is working. The media team worktrees use dawnha for local fetch/push;
  a now-dead GitHub origin URL remains historical metadata only.
- HAOS 18.4/Core 2026.11.3/Supervisor 2026.11.0 is healthy and its
  management API is accessible. Home Assistant showed no current full
  backup. Backup verification is mandatory before migration.
- Existing tunnel 2bd78627_openai_tunnel v0.1.15 and Dev Shell MCP
  2bd78627_dev_shell_mcp v0.1.5 are installed and running.
- Old Media Stack 0.1.14 and SSO preview 0.0.4 are only in the external
  store, not installed. Both pull images from the suspended GHCR account;
  the old regular app publishes SIX host ports on fresh installs.
  Do not install these obsolete manifests.
- The Dev Shell container currently does not mount HAOS /local_apps.
  Its local /data directory is independent of the Supervisor host folder.

## Offline preparation already implemented and tested

Run from the local repository's worktree:

    python3 scripts/prepare_local_apps.py \
      --source /data/workspace/haos-media-3.1-experience \
      --output /data/workspace/ha-local-apps-stage-20261126

The script only copies clean, committed, Git-tracked source files; it
preserves file modes, rejects unsafe app paths and symlinks, refuses to
overwrite an existing output, and does not contact any remote.
**Peer review found and required fixes** for YAML inline-ports and
host_network yes/True bypasses and Git assume-unchanged false provenance:
the corrected script now rejects unsupported/inline/doubled YAML keys,
requires host_network absent or literal false, validates and replaces
every block port, and copies exact immutable commit-pinned Git blobs
while comparing on-disk bytes. Every tree/blob lookup uses the initial
captured SHA, even if HEAD changes during staging. The output parent
must be an existing non-symlink directory outside the source worktree.
No lazy Git blob fetch is allowed. Re-run stage under a
NEW output directory; earlier candidates are unreviewed and must not
be installed. The third peer review exposed an additional valid YAML
four-space options.auto_configure: true bypass. The updated tool rejects
all options children not exactly two-space-indented and fails closed on
nested mappings rather than preserving hidden auto-configuration.
It supports a deliberately restricted subset of YAML,
not arbitrary Home Assistant app manifests. It strips
suspended-account manifest URLs and remote image fields, disables all
published host ports, makes auto_configure false by default and sets
boot: manual_only. An independent SOURCE-MANIFEST.json records exact
commit, candidate Supervisor slugs and config SHA-256 checksums.

The first staged catalogue includes:
- local_openai_tunnel v0.1.15
- local_openai_tunnel_oauth v0.1.24
- local_dev_shell_mcp v0.1.4 **(older than running 0.1.5; do not migrate it)**

These are **staged on Dev Shell /data**, not in HAOS /local_apps. They
have not been built, published, registered, installed or started.

An additional separate staging directory at
/data/workspace/ha-local-media-stage-20261126 contains image-less manifests
and Dockerfile wrappers for local_media_stack and local_media_stack_sso;
both use explicitly named LOCAL base tags. The underlying OCI images
were NOT imported to HAOS and the staged apps are NOT currently
installable. Our flake.nix uses pkgs.dockerTools.buildLayeredImage, which
produces an OCI/Docker image archive; a wrapper Dockerfile starting from
haos-media-stack:sso-ci cannot build that archive from flake.nix by itself.
A real local-only source Dockerfile would need a separately designed and
tested Nix build stage/closure installation, or a preloaded matching local
OCI base. Do NOT present an unbuilt wrapper as a working self-build path. All six published ports are null in both manifests,
auto_configure is false and boot is manual_only.

Image-only Media Stack apps cannot be staged as installable candidates
without an actual local OCI image. The tool requires an explicit LOCAL
base tag for them. For example (staging only):

    python3 scripts/prepare_local_apps.py \
      --source /data/workspace/haos-media-3.1-experience \
      --output /data/workspace/ha-local-media-stage \
      --app media_stack_sso \
      --local-image-base media_stack_sso=haos-media-stack:sso-ci

This creates a Dockerfile referring to a locally imported image, not
a GHCR manifest. **It does not import the image.** Verify that HAOS
BuildKit can resolve the imported base image without a network pull
before using this fallback; the preferred long-term path is Forgejo's
authenticated HTTPS OCI registry.

## Production migration order

1. Protect installed custom app data and credentials, plus current
   Tailscale and independent admin paths. Take and verify a full HA
   backup before changing any running app. Preserve existing app slugs.
2. Run host-only source regressions and a lightweight local Dockerfile
   canary on non-production HAOS, or an explicitly approved isolated
   new local_* slug. Verify actual Supervisor BuildKit behavior and
   shared layer/cache accounting. DO NOT build the large Nix closure on
   the HAOS host until memory, disk, build cache and failure/recovery
   limits are proven.
3. Use a source-build Dockerfile for each app wherever practical.
   Existing tunnel and Dev Shell Dockerfiles support this; their pinned
   third-party base images still need downloads/mirroring. For the
   six-service Nix media image, choose between a validated multi-stage
   Nix Dockerfile build (more HAOS CPU/disk pressure) and offline Nix
   archive build on the laptop followed by local import into HAOS.
   Neither route has been tested end to end.
4. Transfer reviewed app source to HAOS /local_apps using a separately
   approved Terminal/SSH or Samba path, reload the app store, and
   inspect new local_* entries. First canary: new slug, no published
   ports, no auto-provisioning, explicit manual startup, read back
   trusted HA ingress headers and credentials boundary.
5. Keep 2bd78627_* running until new copies pass state migration,
   client pairing, recovery and tunnel/Dev Shell reconnect tests.
   Roll back the canary without destroying the old app or its volume.
6. Optionally deploy Forgejo later for local PR review/issues, without
   coupling app installation or builds to its OCI registry. An
   external registry becomes worthwhile only for multi-host deployment
   or publishing prebuilt immutable, test-gated images.
7. Media Stack remains STOP-SHIP until genuine two-user Seerr
   cookie/CSRF/role/logout, native Jellyfin browser sessions and
   authenticated HLS/WebSocket/in-flight revocation, and exact
   six-service HAOS image acceptance are demonstrated. Keep
   /seerr/* HTTP503 in that candidate until proof.

## Explicit limitations

This staging removes manifest pull dependencies on the **suspended
user account**. It does NOT yet provide a fully working image build
or eliminate all third-party downloads. Existing source Dockerfiles still reference
external pinned base images and third-party distributions; fully
offline rebuilds require independently mirrored, verified base
images and language dependencies. A Forgejo instance/registry has
not been installed, CI not moved, and HAOS has not been modified.

Rollback: deleting an unused candidate staging directory changes
nothing on HAOS. For real migrated apps, restore only the affected
app/config after validating backup, never blindly replace
Supervisor internal files or a running tunnel.
