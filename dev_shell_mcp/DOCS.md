# Dev Shell MCP for HAOS

An isolated, persistent development shell with GitHub CLI, accessible to ChatGPT through the [OpenAI Secure MCP Tunnel](https://github.com/openai/tunnel-client). Uses the existing [relay-shell MCP server](https://github.com/rmednitzer/relay-shell) v0.5.3.

This is a shell **inside the app container**, not a shell on the Home Assistant host. No privileged mode, Supervisor API, host networking or host mounts.

## Install from Home Assistant UI

1. Under **Settings → Apps → ⋮ → Repositories**, add `https://github.com/fowl2-bot/ha-openai-tunnel` if you haven't already.
2. Install **Dev Shell MCP** from that repository.
3. Create a **new tunnel**, separate from your existing Home Assistant tunnel, at [OpenAI Platform → Tunnels](https://platform.openai.com/settings/organization/tunnels).
4. Supply a runtime API key with **Tunnels Read + Use** and its tunnel ID in the app configuration. Start the app.
5. Add the new tunnel to ChatGPT as a separate MCP app. Verify `server_info`, then `pwd`, `git --version`, and `gh --version` through `shell_exec`.

## Sign in to GitHub

From ChatGPT, use `shell_spawn` to execute:

```sh
gh auth login --hostname github.com --git-protocol https --web
```

Use the printed GitHub device URL and code in your own browser, signing in as the dedicated development account. Follow progress with `session_recv` / `session_send`. Then execute `gh auth setup-git` and verify `gh auth status`.

GitHub auth config persists in `/data/home/.config/gh`. Git repositories persist in `/data/workspace`. Audit records persist in `/data/audit`.

The app runs the shell as UID 10001 and the tunnel client as UID 10002. The tunnel runtime credential is not passed into the shell environment. The MCP listener is on container loopback only; the tunnel is outbound-only. The GitHub credential remains accessible to the shell user by design.

**Backup warning:** HAOS app backups include `/data` and therefore the GitHub CLI authentication. Protect backup archives accordingly.

## Concurrent agents

`/data/workspace` is shared between conversations.

- **Git:** use a task-specific worktree under `/data/workspace/worktrees/<task>` for concurrent edits; check existing worktrees with `git worktree list`.
- **Terminals:** `tmux` is available alongside relay-shell. Check `tmux list-sessions`; create a task-named session when persistent terminal state is useful. Reuse one only for a known continuation. When a user identifies a fork, give it a different task name.
- **HA/Supervisor writes:** coordinate through the shared `ha-lock` helper (below).

### `ha-lock` coordination

```sh
ha-lock status
ha-lock run --session media-b71c --operation "restart media-stack" -- <command> [arguments...]
```

The helper acquires the single advisory `/data/workspace/.ha-write.lock` using OS `flock`, records the session name, UTC acquisition time and operation, and executes the command. On conflict, it exits 75 and shows the current owner. The kernel releases the lock after the last process holding it exits, including after crashes. A clean success clears owner metadata; failed or interrupted operations retain it. **The next agent gets a warning automatically** on acquiring the lock, naming the previous session, time, operation and available exit status. `ha-lock status` shows the same warning when unlocked. Check HA state before proceeding: interrupted operations may have left partial changes. Old metadata is evidence of missing clean completion, not proof of a crash.

When a change is made through another MCP tool (rather than a subprocess), run `ha-lock run --session <task> --operation "<change>" -- bash` in an **interactive PTY**, perform the changes while that shell holds the lock, then `exit`. All collaborating agents must voluntarily use this lock; it does not lock Home Assistant's APIs globally.

**Don't delete the lock file.** Its path and inode must remain stable for kernel locking. Keep protected operations short; don't launch long-lived background services under the lock.

## Scope and limitations

- Base toolchain: Bash, Git, GitHub CLI, Python, curl, SSH client, jq, native C/C++ compiler/linker, make, patch and pkg-config.
- No Docker socket or Docker-in-Docker; build and test container images through GitHub Actions.
- `relay-shell` is deliberately permissive. Model-issued commands can delete workspace files or use the dedicated account's GitHub access. Limit the account's repository permissions.
- PTY sessions do not survive app restarts. Workspace and credentials do.
- No credential broker; optional future enhancement.
- CI builds amd64 and aarch64 and runs an amd64 smoke test.

### Persistent Rust toolchain

Install official Rustup as the unprivileged devshell user with the minimal
profile, using a checksum-verified installer from the Rust distribution.
Keep Rustup and Cargo in their default locations under persistent
`/data/home/.rustup` and `/data/home/.cargo`. Expose the desired Rustup
proxies through `/data/home/.local/bin`, which Dev Shell prepends to its
development PATH. Do not modify the tunnel process PATH. Workers share
Cargo's cache; prefer isolated project build outputs and coordinate
toolchain updates. Pin project-specific versions/targets in their repos.
Native GNU builds use the image's C toolchain; dependencies requiring
additional system libraries must be provisioned separately. Rustup itself
is not baked into the image, so Rust updates do not require an app rebuild.

### Upstream pins

- Relay Shell v0.5.3, signed release commit `5657aeda770c87d9d77f7158658dbbd72bd768eb`.
- OpenAI tunnel-client image `ghcr.io/openai/tunnel-client:v0.0.21`, matching the existing tunnel app.

## Optional T3 startup (0.1.5)

Enable `T3_AUTOSTART` only after installing T3 as the devshell user at
`/data/home/.local/bin/t3`. It runs against the existing `/data/home/.t3`
state, without changing T3 Connect configuration. A crash is retried every
15 seconds independently of the shell and tunnel. T3 pairing output is not
sent to Supervisor logs. The existing devshell user and volume are retained.

By default T3 binds container loopback. `T3_NETWORK` opts in to binding
the container interfaces. The optional 3773/tcp HAOS port mapping is disabled
by default. A conventional published port can also be accessible on the LAN;
do not enable it until authentication is verified and the exposure is accepted
or a host-loopback-only transport is established. The shell MCP port is never
published. Keep the existing app's slug and repository identity when upgrading;
a newly installed local app has different persistent storage. Do not uninstall
the running app as a migration shortcut.

For DawnHA, the approved Tailscale service points to host 127.0.0.1:3773.
It remains unavailable until a safe host-to-container transport is in place.
Test authenticated HTTP/WebSocket access and unauthenticated rejection,
T3 Connect, restart recovery, and shell access before production acceptance.
If startup fails, disable T3 options and the port mapping, and restore the
prior image using the verified same-slug deployment route.

The image retains Python 3.12 Bookworm and existing pinned CLI versions;
refresh base layers and package indexes at build time. No unverified major
dependency or tunnel update is included.

## Native backup exclusions

HAOS backups exclude the explicitly named Git-managed checkout directories
in `config.yaml`. Git is the source of truth for those checkouts; local bare
Git hubs, Orch databases and journals, T3 state and scratch directories,
credentials, app settings, and other workspace paths remain included.
The two named standalone checkouts had clean working trees and all local
branch/tag tips and HEADs present in their respective local hubs when
selected (2026-11-30). Other standalone clones remain included until their
Git recovery has been verified.

The exclusion applies to whole directories, not individual tracked files.
Commit and publish work to the local Git hub, or explicitly retain unique
untracked/ignored files elsewhere, before relying on an HA backup. Unpublished
checkout state, local-only refs not present in retained Git stores, and build
outputs in an excluded checkout are not protected by this backup. Do not use
these directories as the sole store for valuable non-Git artifacts. Retained
local Git hubs are still part of the HA backup because they are on the same
disk and are not an independent off-device backup.

No extra backup engine, quiescence hook, data migration, or backup mode change
is introduced. Use the existing native HA backup workflow during an idle
window. The static list does not auto-detect new standalone repositories.
Actual Supervisor archive/restore and compressed size remain release checks.
