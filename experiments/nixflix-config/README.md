# Nixflix standalone configuration extraction (experimental)

**Goal:** reuse Nixflix configuration reconcilers against independent HAOS apps, without systemd, without replacing the apps, and without touching the user's real API keys or services.

## Design

This proof of concept evaluates the **unmodified upstream Nixflix NixOS module** using Nix's normal module evaluator. It extracts the `script` strings of selected `systemd.services.*` config units into executable shell files. **The scripts themselves are ordinary shell code calling curl/jq**; merely evaluating/extracting them neither starts NixOS nor requires systemd on the eventual target.

The first integration test runs the unmodified `prowlarr-applications` script against a *local fake Prowlarr API*, verifying that it updates one existing Sonarr connection and uses secret-file references. The fake server refuses all deletes and unexpected creates. This tests *mechanical portability*, not compatibility with the installed HAOS apps.

Pinned source: upstream Nixflix commit `7e4439a2651e6dbfe401f137524764303fbdc76b` (2026-11-12). Additional transitive inputs should be locked in `flake.lock` after CI resolves them.

## Verified CI result

[GitHub Actions: Nixflix standalone configuration experiment, run #4](https://github.com/fowl2-bot/ha-openai-tunnel/actions/runs/43762253178) passed. The pinned Nixflix/Nixpkgs NixOS module evaluated, six configuration scripts exported, and the unmodified **Prowlarr application sync** script ran **outside systemd** against an isolated mock server. The mock recorded **one update, zero deletions**, with a Sonarr API key read from a runtime file rather than embedded in the Nix store.

This proves the configuration script is *executable independently*, **not** that all Nixflix functionality is portable or that unmodified scripts are safe against an existing HAOS installation.

### Proposed design boundary

- **Generation:** evaluate Nixflix's declarative options and generate reconciliation scripts using pinned Nix sources on CI, rather than installing NixOS on HAOS.
- **Execution:** run selected scripts in a purpose-built, *one-shot* reconciler container with explicit app API endpoints and runtime-mounted credentials; avoid systemd/service-management units altogether.
- **Safe application:** require a read-only plan/diff, default-disable deletion/pruning and host-setting changes, and allow each service/operation to be opted in explicitly.
- **Packaging:** independently installed HAOS apps remain unmodified. [arr-in-one](https://github.com/thespad/docker-arr-in-one) remains an alternative for a combined media app, independent of configuration reconciliation.

**Credential discovery isn't solved:** independently installed HAOS apps may hold API keys in private per-app state. Do not assume the reconciler can read another app's private files or Supervisor secrets. Initial opt-in credential provision or narrowly authorized integration may be necessary.

## Current issues before any real use

- Nixflix currently generates **destructive** synchronizers that can delete undeclared Prowlarr indexers/applications and root folders. Never execute extracted scripts against production apps without a default-safe no-prune mode.
- Nixflix's host-settings sync calls `systemctl restart`, and changes some server/network settings. It must be excluded or modified for external services.
- Nixflix often derives an API URL from the **service's own bind address**, which is incorrect when it runs externally in a different HAOS app. A separate `apiEndpoint` option/argument is likely needed.
- You still need runtime API keys, safe credential mounts/injection, network access between HAOS apps, and a read-only plan/diff before an apply phase.
- Some Nixflix modules rely on Linux users, systemd unit dependencies, a VPN namespace or a reverse proxy. The extracted reconciliation scripts must not assume those facilities.
- Output `/nix/store` script dependencies must be packaged into an OCI container or made available to a Nix-equipped runner. **HAOS does not need Nix installed** if this container is prebuilt.

## Suggested path

1. Prove NixOS module **evaluation + script extraction + mocked API call** in GitHub Actions.
2. Add standalone `apiEndpoint` separate from server listen/bind settings, preferably as an upstream-compatible opt-in.
3. Add **safe-by-default non-destructive mode** and dry-run plan output to reconcilers; include tests that existing unrelated entries are preserved.
4. Run as a one-shot reconciler container with appropriate short-lived or file-mounted credentials. Discover deployed HAOS app URLs and secrets without storing credentials in Git.
5. Only then test against explicitly disposable HAOS app state, and later integrate into a reusable HAOS app/workflow.

We keep [`thespad/docker-arr-in-one`](https://github.com/thespad/docker-arr-in-one) as the existing combined-container alternative; this experiment does **not** replace or package the existing media apps.

See [media-stack handoff](../../docs/media-stack/README.md) for context.
