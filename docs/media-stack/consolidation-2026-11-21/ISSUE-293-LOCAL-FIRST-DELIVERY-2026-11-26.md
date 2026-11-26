# ISSUE-293 — Local-first delivery after GitHub account suspension

26 November 2026. **Implementation staged, not deployed.**

## Decision

Use **Forgejo**, rather than inventing Git hosting, PRs, issues, CI or an
OCI image registry. Its built-in OCI package registry and Forgejo Actions
can replace GitHub/GHCR once an authenticated HTTPS endpoint and isolated
runner are available. Keep the existing bare Git remotes as the operational
source of truth until Forgejo is tested. Do not fetch/push the suspended
GitHub origin or assume old GHCR images can still be pulled.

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
overwrite an existing output, and does not contact any remote. It strips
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
installable. All six published ports are null in both manifests,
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
2. Deploy Forgejo as a dedicated, persistent, backed-up service (not
   a subprocess of Dev Shell). Disable public account signup. Keep web,
   Git and packages private on LAN/Tailscale. Mirror branches/tags from
   local bare Git using verified local transport. Forgejo issues are
   NOT a replacement for the orchestration SQLite control plane.
3. Run Nix/Docker/Playwright builds on an isolated laptop/WSL runner,
   not with privileged CI access to the HAOS host Docker socket. Use
   exact pinned source and image digests, required release tests and
   immutable OCI tags. Publish successful images to Forgejo's OCI
   registry over TLS.
4. Confirm the actual HAOS *Docker daemon* resolves the registry
   hostname, validates the HTTPS certificate and is authenticated.
   HA ingress authentication by itself does not make a Docker
   registry; do not weaken TLS or expose an unauthenticated registry.
5. Only then transfer reviewed app source to HAOS /local_apps using
   a separately approved Terminal/SSH or Samba path, reload the app
   store, and inspect new local_* entries. First canary: new slug,
   no published ports, no auto-provisioning, explicit manual startup,
   read back real trusted HA ingress headers and credentials boundary.
6. Keep 2bd78627_* running until new copies pass state migration,
   client pairing, recovery and tunnel/Dev Shell reconnect tests.
   Roll back the canary without destroying the old app or its volume.
7. Media Stack remains STOP-SHIP until genuine two-user Seerr
   cookie/CSRF/role/logout, native Jellyfin browser sessions and
   authenticated HLS/WebSocket/in-flight revocation, and exact
   six-service HAOS image acceptance are demonstrated. Keep
   /seerr/* HTTP503 in that candidate until proof.

## Explicit limitations

This removes dependence on the **suspended user account**, not all
third-party downloads. Existing source Dockerfiles still reference
external pinned base images and third-party distributions; fully
offline rebuilds require independently mirrored, verified base
images and language dependencies. A Forgejo instance/registry has
not been installed, CI not moved, and HAOS has not been modified.

Rollback: deleting an unused candidate staging directory changes
nothing on HAOS. For real migrated apps, restore only the affected
app/config after validating backup, never blindly replace
Supervisor internal files or a running tunnel.
