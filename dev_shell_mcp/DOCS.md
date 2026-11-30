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

## Selective native backups (ISSUE-422)

This candidate recovers the reviewed native hot-backup quiescence and disk
admission machinery from `e98ccf4`, without the former blanket workspace
exclusion or durable-directory migration. Current Orch v3 worktrees and
unpublished files, T3 scratch/worktrees/attachments, Git mirrors, SQLite
databases including journals, audit records and configuration remain selected.

Only the explicitly listed cache directories in `config.yaml` are excluded:
Yocto shared-state cache, Rustup installed toolchains/downloads/temp,
Cargo registry cache/source/index, uv cache and T3 cache. Cargo and Rustup
settings, credential files, Rustup proxies, Yocto source downloads and
configuration backups remain included. This intentionally retains
unclassified workspace and home data. Do not store unique files or edits
in the excluded cache directories. A restored installation must provision
its pinned toolchains and dependencies before use; this backup is not a
complete offline build environment. No source or worktree migration occurs.

### Admission and consistency

The Supervisor native hot-backup pre-hook requests a generation-scoped
pause of the relay dispatcher and supervised idle T3 process tree. It refuses
nonterminal or unknown T3 state, unrelated devshell processes, or insufficient
estimated free space. The post-hook resumes the same paused processes.
PID file descriptors guard against recycled PIDs. A missing post requires
independent maintenance access and verified completion of the archive before
using the documented `backup_hook.py recover TOKEN` command; never resume
on a timer. Do not restart the app, start external writers or overlap backup
operations during the archive. No app/host/root writer outside the controlled
process tree may modify the selected files. This is a stable-file archive
including SQLite WAL, not a cross-application atomic snapshot.

Admission estimates uncompressed selected data, allows two copies of a
2 GiB estimated image export, 10% overhead and 1 GiB free reserve. It is a
guardrail, not a disk reservation; the actual local image export and other HA
backup components must be included in the deployment preflight. Supervisor
skips hooks for stopped apps; the exclusion list is therefore conservative
even in that case.

### Evidence and remaining release gates

At the 2026-11-30 offline development check, the named cache paths occupied
approximately 2.2 GiB Yocto sstate, 826 MiB Rustup toolchains, 1.8 GiB uv
cache and 860 KiB T3 caches. This is allocated filesystem size, not measured
compressed archive savings. Larger build trees remain included until a
separately reviewed recovery manifest can prove every unique file is
preserved; do not claim full state-only backup yet.

Run from `dev_shell_mcp` with pinned SecureTar 2026.10.0 available:

```sh
python3 -B -m unittest test_start test_t3_supervisor test_backup_hook test_backup_native -q
```

The disposable round-trip uses Supervisor-style Path.match directory
exclusions and the pinned SecureTar walker; it preserves an actual bare
Git mirror, an untracked file, configuration, attachments and the WAL
database of a paused detached writer. The image entry is synthetic. No
actual Supervisor backup/restore or native image build has been performed.

Before activation, independently review the exact candidate, measure the
complete selected archive footprint and real image export size, coordinate
the existing app rollout and all active builds, verify real Supervisor
pre/post behavior, and perform an encrypted isolated restore. If the
selected data still exceeds disk capacity, keep the app excluded from
automatic HA backups until a reviewed safe reduction or external backup
destination is available. Do not delete existing backups or activate this
candidate without the applicable operator approval.

### Smaller HA backups and cross-generation deduplication

The conservative exclusion list above is an intermediate fallback, not the
state-only target. Native SecureTar walks files with tarfile dereference
disabled and can represent hardlinks in a single tar; independent compressed
encrypted HA archives do not share content chunks. Do not deduplicate live
worktrees by rewriting their hardlinks or backing up already encrypted HA
archives expecting good deduplication.

Preferred design: keep native HA backups for HA itself and other apps; move
Dev Shell recovery to a separate encrypted, deduplicating Restic repository.
Only exclude Dev Shell from the HA backup schedule after an independently
verified off-device recovery exists. A repository on the same system disk
is not disaster recovery and risks repeating the storage problem. A separate
local disk can be a first copy, but retain an independent off-device copy.
Select the destination and credential custody explicitly; do not embed the
password in the app, source repo, logs, or automation prompts.

Reuse the existing coordinated backup quiescence and recovery contracts.
The external backup runner must obtain maintenance approval and control all
writers, using a verified offline data volume or a proven stable-files hold
with independent release access. Back up raw selected files, not nested
encrypted archives. Preserve every unclassified workspace file, dirty
checkout and unique artifact until an independently reviewed path-specific
exclusion has demonstrated regeneration. Keep current Git hubs, Orch v3
state and journals, T3 state and provider history, credentials, app options,
installation recipes, and any locally built image/bootstrap artifact needed
to restore the app. Exclude only explicit regenerable caches, and ensure the
repository is outside the source tree. Do not run this against live state
until the quiescence protocol and a real restore have been verified.

Observed 2026-11-30: T3 live SQLite is approximately 1.2 GiB plus WAL;
T3 historical backup directories 3.3 GiB, Orch historical backups 1.5 GiB,
pnpm store 2.5 GiB. Git hubs occupy about 177 MiB and the Orch journal
about 486 MiB. Old backup generations may contain otherwise unique history;
retain them in the external repository until a reviewed retention decision.
The 17+ GiB measured retained native data excludes most working copies;
actual compressed sizes and real dedup ratio have not been measured.

Offline proof with Restic 0.20.0 (official release asset SHA-256
`0ccd9fa7885074a24603b051e01bf9bd8b5e45d6a1791e9d9887e9e9372107f7`):
```sh
RESTIC_TEST_BINARY=/path/to/verified/restic python3 -B -m unittest test_backup_restic -v
```

Two separate 8 MiB files with identical incompressible contents plus SQLite
state produced 8,400,421 packed bytes; unchanged second snapshot added 288
bytes; an edit to one file plus an added SQLite row added 2,794,620 bytes.
Repository check with data verification and both independently selected
snapshot restores passed, including dirty/untracked content and SQLite
integrity. This is a synthetic local repository with a disposable password;
no production data, backup destination, secret, upload, deletion, or
schedule was used. It establishes the mechanism, not a real savings estimate.

Release gates: provision an independently recoverable repository and
credential, measure first and incremental backups, verify inventory and
restore against isolated app and current Orch schema 301, measure image and
native HA backup footprints, and prove the idle/hold/resume and failure
paths. Only then enable small native HA backups without Dev Shell payload
and establish a reviewed independent retention policy.
