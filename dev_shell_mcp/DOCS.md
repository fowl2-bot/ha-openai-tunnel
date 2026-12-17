# Dev Shell MCP for HAOS

## Optional separate Orch MCP tunnel (candidate configuration)

The optional `ORCH_TUNNEL_AUTOSTART` setting is disabled by default. After the
native Orch build with Unix-socket MCP support is installed, an operator may
configure a separately provisioned tunnel ID and API key in `ORCH_TUNNEL_ID`
and `ORCH_TUNNEL_API_KEY`. This starts a second instance of the existing
`TunnelSupervisor`; the current relay-shell tunnel keeps its existing ID,
process, URL, and environment.

The Orch MCP HTTP endpoint runs under `devshell` and binds only the local Unix
socket `/data/orch-mcp/orch.sock`. Its parent directory is owned by
`devshell:orch-mcp` with mode `0750`; the socket is mode `0660` and group
`orch-mcp`. A dedicated `orch-tunnel` UID connects through that group and has
its own mode-`0700` home. It does not share a UID with the existing tunnel
client, and it cannot traverse `/data/home`. The tunnel API key remains in the
tunnel client's environment and is not passed to the Orch MCP process.

Socket permissions restrict which local processes can connect; they are not
Orch authorization. Requests still use the native MCP dispatcher and its
existing identity checks. MCP Apps `visibility` metadata is a client hint; the
host's enforcement must be verified before relying on app-only visibility.
This candidate adds no TCP listener, gateway, auth layer, tunnel registration,
or credential provisioning. Enabling it requires a separately provisioned
tunnel and explicit operator configuration; this change does not enable it.

An isolated, persistent development shell with GitHub CLI, accessible to ChatGPT through the [OpenAI Secure MCP Tunnel](https://github.com/openai/tunnel-client). Uses the existing [relay-shell MCP server](https://github.com/rmednitzer/relay-shell) v0.5.3.

This is a shell **inside the app container**, not a shell on the Home Assistant host. No privileged mode, Supervisor API, host networking or Docker socket. The local HA app source directory (`/local_apps`) and HA media directory (`/media`) are mapped writable; normal filesystem permissions still apply.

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

## Publishing local HA app releases

Use the existing Supervisor repository mirror, not the live app checkout. For example, where the administrator has already configured the `2bd78627` mirror and granted UID 10001 write permission to that mirror:

```sh
git --git-dir=/data/workspace/git-remotes/ha-openai-tunnel.git push /local_apps/.repo-mirrors/2bd78627.git refs/heads/main:refs/heads/main
```

Only publish reviewed commits; do not force-push. Refresh the app store and request the update using the existing Home Assistant MCP. This keeps the updater outside Dev Shell during its restart. Do not grant write permission to unrelated local app sources. The writable mapping expands the trust boundary: Dev Shell can modify any files in it that its shell UID is permitted to write.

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

- Base toolchain: Bash, Git, GitHub CLI, uv/uvx, curl, SSH client, jq, native C/C++ compiler/linker, make, patch, pkg-config, native OpenSSL headers and link libraries via `libssl-dev` (see below), ripgrep, fd-find, procps, lsof, iproute2, dnsutils, rsync, zip/unzip, zstd, file, sqlite3.
- Image Python runtime: managed Python 3.14.10 and locked relay-shell/waitress dependencies are baked under `/opt/devshell`; no system `python`/`python3`/`pip` is installed on ordinary PATH.
- Use explicit managed runtimes: `/opt/devshell/venv/bin/python` for image-internal scripts, and `uv run --python ...` / `uv tool ...` for user workflows. Do not rely on ambient `python3`.
- No Docker socket or Docker-in-Docker; build and test container images through GitHub Actions.
- `relay-shell` is deliberately permissive. Model-issued commands can delete workspace files or use the dedicated account's GitHub access. Limit the account's repository permissions.
- PTY sessions do not survive app restarts. Workspace and credentials do.
- No credential broker; optional future enhancement.
- CI builds amd64 and aarch64 and runs an amd64 smoke test.

### Tunnel, Orch Web and T3 process groups

The tunnel, Orch Web and T3 workers run in their own session/process group. On a
deliberate stop the launcher sends a group SIGTERM, gives descendants a
bounded grace to finish cleanly, then group-SIGKILLs and reaps the leader.
The same sweep runs when a leader crashes or exits on its own before `stop()`:
the supervisor keeps the exited leader unreaped so its pgid stays pinned while
surviving group members are signalled, reaps within the same bound, and only
then allows the replacement start. If the leader exits between supervisor ticks
and `stop()` runs before the next tick, `stop()` still sweeps the group, because
it selects children whose leader has not been reaped rather than children that
are alive. A leader that was already reaped is not signalled, since its pgid may
have been reused. A reap that exceeds the bound is logged as
an abandoned group, without claiming it exited. Descendants that detach into a
new session/process group are out of scope and are neither signalled nor reaped.

### Shutdown budget

The add-on stop timeout is 120s (`config.yaml`). Stopping in order (tunnel, Orch
Web, T3, cron, relay-shell) can take 119s if every child ignores TERM and KILL:
12 + 12 + (60 + 5) + (5 + 5) + (15 + 5). That sum starts only after the main
loop iteration that was running when the signal arrived has finished, because
Python resumes an interrupted sleep or wait after the signal handler returns.
The in-flight tail is up to 7 (T3 sweep) + 12 (web release-change stop) + 7
(tunnel crash sweep) + 15 + 10 (crontab install plus cron restart) + 0.5 (loop
sleep) = 51.5s, so the plain sum can reach 170.5s.

The first SIGTERM/SIGINT therefore starts one global deadline of 117s
(`SHUTDOWN_BUDGET_SECONDS`). Every bounded wait and sleep on a stop or sweep
path is limited to the time left, and post-SIGKILL reaps keep a 0.2s floor so
a process that dies to SIGKILL is still reaped. Later stages in a compound
worst case get SIGTERM followed by an immediate SIGKILL instead of their full
grace; each process is still signalled. The 117s budget plus at most six 0.2s
floors stays under 120s. Normal shutdowns finish far inside the deadline and
keep the full per-stage waits (T3 still gets its 60s grace). The 60s T3 grace,
the 15s T3/cron/relay retry delays and the maintenance-hold behaviour are
unchanged. The cron and relay-shell stop paths log and continue past a
process-group signal error other than "no such process" (for example
`PermissionError`) instead of aborting the stop chain, as the T3 path already did.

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

### Native OpenSSL build dependencies

The image bakes Debian trixie `libssl-dev` alongside the existing
`pkg-config` and `build-essential`, so native builds that need OpenSSL
headers and link libraries (for example Rust `openssl-sys` crates) work
inside Dev Shell without host provisioning. The image asserts this at
build time for both amd64 and aarch64, and the amd64 smoke test
(`dev_shell_mcp/smoke-test.sh`) repeats it.

- **Image vs host:** these dependencies live in the image only. A host that
  merely ships the runtime library `/usr/lib/x86_64-linux-gnu/libssl.so.3`
  (as DawnHA does) is *not* build-ready: `pkg-config --modversion openssl`
  fails without the matching `openssl.pc` and headers from `libssl-dev`.
- **Cross-target builds:** when building for a different architecture
  (for example aarch64 through CI buildx), dependency resolution happens in
  the target container, not on the build host. Do not install or symlink
  host libraries for a cross build.
- **Preflight** (run in the exact environment that will execute the build):
  run `scripts/preflight` style checks manually with:

  ```sh
  pkg-config --exists openssl \
    && printf 'openssl %s\n' "$(pkg-config --modversion openssl)" \
    && printf '#include <openssl/ssl.h>\nint main(void) { return (int) (OpenSSL_version_num() == 0); }\n' \
       | cc -x c - $(pkg-config --cflags --libs openssl) -o /tmp/openssl-preflight \
    && /tmp/openssl-preflight && rm -f /tmp/openssl-preflight && echo PREFLIGHT_OK
  ```

  Exit 0 with `PREFLIGHT_OK` means headers, pkg-config metadata and the
  linker are all usable. A failing `pkg-config --exists openssl` on a
  shared host is a missing `libssl-dev` (Debian/Ubuntu) or
  `openssl-devel` (Fedora/RHEL) package, not an image defect.
- **Scripted preflight:** from a repository checkout run
  `dev_shell_mcp/preflight-openssl.sh` (also linked from the repository
  `AGENTS.md`). It performs the same checks and adds stable exit codes and
  actionable diagnostics: `10` missing `pkg-config`, `11` missing `cc`,
  `12` missing OpenSSL pkg-config metadata, `13` compile/link failure,
  `14` compiled probe failed to run. It distinguishes host, cross-target
  and Dev Shell image cases and never installs packages.
- **jLap build container alternative:** for image or native builds outside
  Dev Shell, use the disposable jLap build container (rootless podman on
  the jLap host, acquired as `host:jlap-build` / run under
  `laptop-runner:disposable-rootless-pod` via Orch supervised exec) with an
  isolated scratch context. Do not install packages on the jLap host
  itself; the host intentionally has no toolchain and no sudo usage.
  CI (GitHub Actions) remains the primary build route.
- **Verification proof (Orch #652):** `pkg-config --exists openssl` plus
  the compile-and-link smoke check above pass in the built image, and a
  real CatPlay `cargo check -p catplay_carplay --offline` resolves
  `openssl-sys` against the image's `libssl-dev` (exit 0, warnings only).
  `dev_shell_mcp/test_image_dependencies.py` statically guards this
  provisioning (Dockerfile package list and assertion, smoke test, docs and
  amd64+aarch64 targets) without building an image. The aarch64 image build
  is exercised by CI buildx and is not proven locally.

### Upstream pins

- Relay Shell v0.5.3, signed release commit `5657aeda770c87d9d77f7158658dbbd72bd768eb`.
- OpenAI tunnel-client image `ghcr.io/openai/tunnel-client:v0.0.21`, matching the existing tunnel app.
- GitHub CLI v2.107.0, pinned official linux amd64/arm64 release with verified SHA-256 checksums.
- uv/uvx 0.13.14, pinned official linux amd64/arm64 release tarballs with verified SHA-256 checksums.
- Managed CPython 3.14.10 installed into `/opt/devshell/python` via uv.
- Python runtime dependencies locked in `dev_shell_mcp/requirements-runtime.txt` (includes waitress 3.0.2 and relay-shell 0.5.3 transitive dependencies).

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

The image is based on Debian trixie-slim and retains pinned CLI/runtime versions;
refresh base layers and package indexes at build time. No unverified major
dependency or tunnel update is included. The image runtime has no system
Python/pip; use uv-managed interpreters for user workflows.

## Scheduled jobs (native cron, 0.1.14)

Dev Shell runs the standard Debian `cron` in the foreground under the same
launcher supervisor as T3, Orch Web and the tunnel. It is enabled by default
(`CRON_AUTOSTART: true` in `config.yaml` options); this default is a
deliberate decision: the cron runtime is inert until the operator adds jobs
(a fresh install ships an empty `/data/cron/jobs.crontab`), it opens no
network ports, and persistent scheduled jobs are part of the app's supported
workflow. Exactly what starts and as which user: the Debian `cron` daemon
runs as `root` in the foreground, started and supervised by the app launcher
(retried every 15 seconds after a crash, stopped cleanly on app stop), while
every operator job executes as the unprivileged `devshell` user (uid/gid
10001) from cron's spool. No other process is started. Disabling
`CRON_AUTOSTART` leaves the rest of the app unchanged. A cron crash never
takes down relay-shell or the tunnel. There is no
additional app, custom scheduler or LLM dependency.

### Job format and location

- Jobs live in `/data/cron/jobs.crontab`, in standard `crontab(5)` format,
  owned by the `devshell` user (0644). Edit it as devshell, for example via
  the relay shell: `nano /data/cron/jobs.crontab`.
- The launcher installs the sanitized crontab into the devshell spool
  whenever the file changes (within one supervisor tick) and restarts cron so
  the schedule applies immediately. A syntactically invalid file keeps the
  previously installed schedule and is reported in launcher logs; it never
  crashes the app.
- `@reboot` jobs run only on the first cron start after a container start
  (Debian cron tracks this with `/run/crond.reboot`), not on every job-file
  edit or app restart. Prefer ordinary schedules for anything that must run
  reliably.

- Literal `%` characters in a command are escaped automatically
  (`%` becomes `\%`) when the sanitized crontab is installed, because cron
  otherwise treats an unescaped `%` as a newline/stdin separator and
  silently breaks commands such as `date +%s`. If you already wrote `\%`,
  it is kept as-is (not double-escaped). A `%` in the schedule fields is
  rejected as an invalid line.

### Environment

Jobs never inherit the daemon environment. The installed crontab header sets
an explicit whitelist: `SHELL=/bin/sh`, a fixed `PATH` (including
`/opt/devshell/bin`), `HOME=/data/home`, `LOGNAME=devshell`, `LANG=C.UTF-8`,
`MAILTO=""`, plus `TZ` from the app environment when set. No Supervisor
token, tunnel or control-plane credentials reach jobs. Operator variables can
be defined directly in the jobs file as ordinary `crontab` `VAR=value` lines.

### Logging and non-overlap

Every schedule line is wrapped automatically:

- `flock -n /data/cron/locks/<job>.lock` prevents overlapping runs by
  default; a skipped run exits without logging. Opt out per job by placing
  `# cron-overlap: allow` on the line directly above it.
- Output and the exit status go to `/data/cron/log/<job>.log`. The log is
  bounded twice: it is rotated at 256 KiB between runs (one retained
  generation as `<job>.log.1`), and it is bounded during each run, so a
  single chatty job can never push the file past 256 KiB. Surplus output
  is dropped and announced with an `output truncated` line; the job itself
  is never killed by the bound and its exit status is still recorded.
  Override the threshold with `DEV_SHELL_CRON_LOG_MAX_BYTES` as a job-file
  variable.

Job names default to `job-<sha256 prefix>` of the command; set a readable
name with `# cron-name: <name>` on the line directly above a job (allowed
characters: `A-Z a-z 0-9 . _ -`).

### Adding a job

```sh
# as devshell, in the relay shell
printf '%s\n' '# cron-name: autosync' '*/10 * * * * /data/home/.local/bin/autosync >> /dev/null' \
  >> /data/cron/jobs.crontab
# the launcher installs and applies it automatically; check with:
tail -f /data/cron/log/autosync.log
```

Keep commands short and put logic in scripts under `/data/home`. Scheduled
retries or reconciliation that touch Orch identity (quota refresh, git
autosync) must go through the Orch CLI identity policy, not around it; cron
provides scheduling only.

## Relay-shell supervision and outage diagnostics (0.1.15)

relay-shell (the MCP shell server on loopback `127.0.0.1:8098`) runs as an
independently supervised child of the launcher, like T3, Orch Web, cron and
the tunnel. A relay-shell runtime exit — crash or external signal — is
recorded and retried with bounded exponential backoff (15 s doubling to a
300 s cap; reset only after 600 s of sustained readiness). A live child
that fails to open the MCP port within 30 s is recycled without blocking
other supervisors; termination escalates after a bounded grace period. The outbound tunnel, T3, cron and Orch Web keep running; the
app no longer exits 0 when relay-shell stops, so the HA watchdog is no longer
triggered by a relay-shell-only failure. The tunnel client keeps its own
reconnection logic and is never restarted by a relay-shell failure.

Exit kinds are distinguished in the audit log:

- **relay-shell crash** (`crash`): the process exited on its own with an
  exit code. Exit 0 does not exclude a signal handled by the child itself.
- **startup timeout** (`startup-timeout`, `startup-timeout-exit`): the
  supervisor recycled a child that failed the startup readiness deadline.
- **external signal** (`external-signal`): the process was killed by a
  signal (SIGTERM, SIGINT, SIGHUP, SIGQUIT, ...), with the sender PID/UID
  when the kernel provides them.
- **supervisor stop** (`supervisor-stop`): the launcher itself stopped the
  shell (for example during a normal app stop). A process-wide shutdown is
  visible as a supervisor stop plus the launcher receiving SIGTERM/SIGINT,
  whose signal number is reported by the diagnostics command.

### Readiness proves listener ownership (issue #714)

A TCP connect to `127.0.0.1:8098` alone does not mean the supervised child is
serving: an orphan listener left by a previous run would let a replacement
that failed to bind look ready. Readiness now requires both the connect and
proof that every loopback-reachable `LISTEN` socket on the port belongs to the
child's own session (the child is started with `start_new_session=True`, so
its session ID is its PID, and the wrapper and relay-shell share it):

1. Socket inodes for the port come from `/proc/net/tcp` and `/proc/net/tcp6`
   (state `0A`; `127.0.0.0/8`, `0.0.0.0`, `::` and their v4-mapped forms).
2. Each `/proc/<pid>` is attributed to the session by `/proc/<pid>/stat`, and
   its `/proc/<pid>/fd` links are matched against `socket:[<inode>]`. A pidfd
   is opened first and polled again after the reads, so the stat and fd table
   cannot come from a recycled pid. Where `pidfd_open` is unavailable
   (kernel older than 5.3, seccomp, or `EPERM`) the scan logs it once and
   compares the process start time before and after instead.
3. The scan is bounded to 1 s per tick (`RELAY_OWNERSHIP_SCAN_SECONDS`) and
   runs only while the child is not yet ready, at the existing tick cadence.

Fail closed: if any listener on the port is not held by the child's session,
if `/proc` cannot be read, or if the scan runs out of time, the relay stays
not ready. The supervisor logs the reason once per distinct reason
(`relay-shell not ready: ...`, with the foreign PID and session) and the
existing 30 s startup timeout recycles the child with the usual backoff. There
is no opt-out. Nothing is ever signalled on the basis of a listener: a foreign
orphan is reported, never killed. Supervisor stop signals only the child's own
process group, as before.

Limits: a listener that moved itself into a new session with `setsid()` is
treated as foreign, like the T3 process-group contract. A socket inherited by
a process outside the session is not detected as long as one holder is inside
it. The port must be visible in the launcher's network namespace, which holds
for the add-on's loopback relay. If an orphan holds the port, the relay
reports unready and retries until the orphan is removed by the operator.

### Orphan listener on the relay port (issue #719)

An orphan listener on the relay port now shows up as a visible
`relay-shell not ready` log line that names the foreign PID and session, then
as a startup-timeout retry loop. The supervisor never signals the orphan. The
operator clears it by stopping the process with the reported PID, after
confirming that its session matches the reported session. The next retry
then starts the relay normally.

### Signal provenance capture

relay-shell runs behind a minimal wrapper (`python start.py --relay-wrapper`)
that uses Linux `signalfd` to observe signals delivered to the wrapper and, when
kernel siginfo carries them (`si_code <= 0`, i.e. kill/tkill-style sends),
the sender PID and UID. Before execing relay-shell the wrapper resets the
child signal mask/handlers so relay-shell receives SIGTERM/SIGINT normally.
It forwards a signal it catches to relay-shell, waits up to 10 s for graceful
shutdown, then re-raises the same signal so the launcher's wait status still
distinguishes signal deaths from ordinary exits. The mechanism uses no
ptrace, no tracing, no extra privileges and no kernel modules; on non-Linux
platforms (or if signalfd setup fails) it degrades to ordinary handlers that
record only the signal number (sender PID/UID unknown). If a signal is sent
directly to the relay-shell child PID (bypassing the wrapper), the wrapper
cannot observe sender identity; it still preserves signal-death wait status
when the child dies by signal, but reports sender as unknown. If the child
handles the signal and exits normally, the wrapper cannot distinguish this
from a voluntary exit. Receiver-side or host tracing is needed to identify
that sender; this implementation does not claim to solve that case. The
wrapper logs both PIDs and its process-group and session IDs on launch.

#### Direct-to-child signal sender attribution (issue #688)

**Decision: evidence-documented, not a receiver-side hack.** A direct
SIGTERM/SIGINT sent to the relay-shell child PID (bypassing the wrapper)
cannot have its sender recorded by anything in `dev_shell_mcp/start.py`
without changing signal semantics or modifying relay-shell. Facts checked
on this stack (no production restart, no mutation; Linux 6.18 HAOS,
CPython 3.12 launcher / relay-shell on CPython 3.14, relay-shell 0.5.3,
non-root `devshell`, no `CAP_SYS_PTRACE`):

- The kernel DOES carry sender identity per signal: `siginfo_t.si_pid`,
  `si_uid`, `si_code`, `si_signo`. Verified empirically with a real
  subprocess: a blocked-signal receiver reading `_signal.sigtimedwait`
  (stdlib; `pthread_sigmask(SIG_BLOCK, ...)`) received a direct `kill(pid,
  SIGTERM)` with `si_signo=SIGTERM`, `si_code=0`, `si_pid=<sender pid>`,
  `si_uid=<sender uid>`. The same applies to `sigwaitinfo`, Linux
  `signalfd`, or a C `sigaction` handler installed with `SA_SIGINFO`.
  `test_relay_supervisor` keeps this kernel-level check as a regression
  test. This is **observed** attribution for a cooperative receiver.
- BUT siginfo is delivered **per process**. `signalfd` (used here) and
  `sigwaitinfo` only see signals delivered to *this* process. A parent
  wrapper cannot observe a signal sent to a child PID. This is why the
  existing wrapper captures sender identity only for signals sent to the
  wrapper PID, never for signals sent directly to relay-shell.
- CPython does **not** expose siginfo to Python-level `signal.signal()`
  callbacks (no `signal.SA_SIGINFO`; handlers receive `(signum, frame)`;
  `signal.raise_signal`; `_signal.sigtimedwait`/`sigwaitinfo` require the
  receiver itself to block the signal and read it). relay-shell (separate
  pinned package `relay-shell==0.5.3`, Python 3.14 venv, not in this repo,
  not modifiable; no unsupported production modifications) installs its own
  `signal.signal(SIGTERM, _on_sigterm)` which re-raises `KeyboardInterrupt`
  and relies on Uvicorn's SIGINT handling; ordering and re-raising cannot
  be wrapped from outside without a half-working injection shim.
- Receiver-side capture inside relay-shell would require relay-shell itself
  to block `SIGTERM`/`SIGINT`, read its own siginfo, record a bounded
  credential-free record, and then re-raise/forward the same signal with
  unchanged semantics. From `dev_shell_mcp/start.py` that is only possible
  by injecting code into relay-shell (`sitecustomize`, `LD_PRELOAD`
  re-wrapping `sigaction`, or monkey-patching `signal.signal`) or running
  relay-shell in-process; these are not supported minimal mechanisms and
  CPython async-signal restrictions make them unreliable. Blocking the
  signal in relay-shell would change its signal semantics. Receiver-side
  sender attribution for direct-to-child signals is therefore **genuinely
  not available on this stack**; what is reported for that case
  (`siginfo_available=false`, sender `null`, note `sender unknown` /
  `a handled direct-child signal cannot be excluded`) is **unknown**, not
  an observation of the sender.
- **Observed vs inferred in output.** `sender_pid`/`sender_uid` are filled
  only when the kernel siginfo was observed (`siginfo_available=true`,
  `si_code <= 0` kill/tkill-style, `note` `sender captured from kernel
  siginfo`); otherwise they are `null`, `siginfo_available=false`, and the
  note says `sender unknown`. `supervisor_request`, `startup_timeout`,
  `supervisor-stop`, and `process-wide-shutdown` distinguish
  supervisor-initiated stops from external signals; `crash` vs
  `external-signal` vs `no signal death reported` are not collapsed.
  Nothing infers a sender from logs, timing, or process listings.

**Supported tracing alternative (not shipped; prerequisites).** Run
relay-shell under a supported userspace tracer that preserves signal
delivery, e.g. `strace -f -e trace=kill,tkill,tgkill -xx -s0 -o
RELAY_TRACE relay-shell ...`, or attach `ptrace` with `PTRACE_TRACEME` /
`PTRACE_ATTACH`, `PTRACE_O_TRACECLONE|PTRACE_O_TRACEEXEC|PTRACE_O_EXITKILL`,
read `PTRACE_GETSIGINFO`, and **re-inject** each signal with
`PTRACE_CONT(..., sig)` so semantics are unchanged; or use kernel audit
(`auditctl -a always,exit -F arch=b64 -S kill -S tkill -S tgkill`, read
`si_pid`/`si_uid`). Prerequisites: `strace` (or `gdb`/`perf`/`bpftrace`)
installed in the image; `kernel.yama.ptrace_scope=0`, or tracing from the
direct parent, or `CAP_SYS_PTRACE`; not a rootless HAOS app; no seccomp
blocking `ptrace`; correct handling of relay-shell's threads and `gosu`
exec; bounded, redacted, credential-free output; reviewed through the
normal release path; and NO production restart solely for reproduction.
This host was checked read-only: `strace`/`gdb`/`perf`/`bpftrace` are not
present and `kernel.yama.ptrace_scope` is absent, so host tracing is not
currently available here. The minimal supported path on this stack today
remains the signalfd wrapper for wrapper-PID signals plus, when operators
can install and authorize it, host tracing for direct-to-child signals.

### Diagnostics without a restart

All events are appended to a root-owned audit area under `/data/diag`
(directory 0700):

- `relay-shell-events.jsonl` — bounded event log (spawn, ready, crash,
  external-signal, startup-timeout, startup-timeout-exit, supervisor-stop,
  launch-failed; rotated at 64 KiB).
- `relay-shell-outage.json` — the last runtime exit or startup-timeout record.
- `relay-shell-signal.json` — the last captured signal with sender PID/UID.

To explain a relay-shell outage after 0.1.15 is running (audit files are
created only from 0.1.15 onward; earlier exits are not retroactively
recoverable), run inside the app container:

```sh
/opt/devshell/venv/bin/python /usr/local/bin/dev-shell-start.py --relay-diagnostics
```

or, in the source tree, `python3 dev_shell_mcp/start.py --relay-diagnostics`.
It prints the captured signal provenance, the formatted last outage (cause,
sender, named child PID, readiness before exit, scheduled retry) and the
last 20 supervisor events. Every record contains only structural fields —
signal numbers, PIDs, UIDs, timestamps and exit codes. Credentials, tokens,
environment values and command lines are never written to the audit area,
and provenance files are read back through a strict field whitelist. A
`process-wide-shutdown` event is recorded when the launcher itself receives
SIGTERM/SIGINT.

`/data/diag` is root-owned with mode 0700. Run the diagnostics command as
root through authorized maintenance access; do not loosen the directory
permissions. A non-root run reports `permission denied` for each unreadable
audit file, says `diagnostics incomplete`, and exits 1 instead of misleadingly
printing `no outage record on disk`. Missing files on a fresh install still
exit 0, while unreadable or corrupt files exit 1; malformed event-log lines
are counted and skipped without hiding valid events.

Tracing was investigated read-only and deliberately not used:
the implementation depends only on `signalfd` and normal wait/kill APIs, so
it does not require ptrace, CAP_SYS_PTRACE, `strace`, or a kernel tracing
facility. On the dev-shell host observed read-only (2026-12-06, HAOS 6.18
kernel context), `strace`/`gdb`/`perf`/`bpftrace` were not present and yama
ptrace_scope was absent; `signalfd` was available. `pidfd_open`/
`PR_SET_CHILD_SUBREAPER`/`waitid(WNOWAIT)` were not required or exercised.

Note: `--check-config` still runs before supervision starts and aborts the
launcher on a relay-shell configuration error (it does not take the tunnel
or other children down at runtime because they are not started yet). Runtime
relay-shell exits after startup are supervised.

## Native backup inclusion list

`backup_include.txt` is the only source of truth for selected private data.
Each entry includes that exact file or entire subtree. Unlisted paths are
not backed up. Keep the local bare Git hubs, current Orch databases and
journals, current T3 state/history, provider configuration, the cron jobs
file (`cron/jobs.crontab`) and selected
unique device evidence. Git checkout files, old backup generations,
toolchains, installed runtimes and unlisted workspace data are omitted.

Supervisor 2026.11.0 supports only `backup_exclude`; the generator converts
the positive list into a deterministic complement of literal child names.
It uses absolute patterns anchored at the Supervisor's
`/data/apps/data/*_dev_shell_mcp` path, so an unrelated nested directory
with the same name does not cause unintended exclusions. The Supervisor
uses Path.match on each item before recursive descent. This is a generated
manifest, not a runtime hook, extra backup engine or migration. A future
Supervisor path/matcher change requires revalidation.

Edit the list, then run:
```sh
/opt/devshell/venv/bin/python -B generate_backup_exclude.py
/opt/devshell/venv/bin/python -B generate_backup_exclude.py --check
/opt/devshell/venv/bin/python -B -m unittest test_start test_t3_supervisor test_backup_exclude
```

On development hosts without the image runtime, use an equivalent managed Python 3.14 interpreter.

The archive test uses pinned SecureTar 2026.10.0 when available. Do not edit
the generated patterns by hand. The selected data contains credentials;
use encrypted HA backups. Before relying on it, publish unpublished Git
work, retain all valuable non-Git files explicitly, and verify the backup
and isolated restore against the installed Supervisor version. Back up
during a quiescent idle window; the existing native hot mode is unchanged,
so a busy live database archive is not an atomic snapshot. Do not delete
historical backups because their unique history may not be in this list.

Restore the app and its selected state, then recreate Git working copies
from retained hubs and reprovision project-pinned T3/Codex/OpenCode/other
runtimes and toolchain dependencies. Managed uv/python/tool payloads are not
backed up (image-baked `/opt/devshell` and user uv payloads/caches under
`/data/home/.local/share/uv`, `/data/home/.cache/uv`, and `/data/home/.local/bin`
launchers may be absent after restore).

Recovery steps (after app/image restore, before relying on the environment):
1. Recreate managed Python: `uv python install 3.12.16 3.13.* 3.14.10` (or project-pinned versions) and verify `~/.config/uv/uv.toml` has `python-preference = "only-managed"`.
2. Reinstall uv tools at pinned versions (e.g. `uv tool install --python 3.12.16 'mistral-vibe==3.1.5'`, `basedpyright==1.40.2`, `pytest==9.2.0`, `pygments==2.21.0`) and reconstruct launchers in `/data/home/.local/bin`.
3. Reinstall/relink T3, provider CLIs, Orch launcher, local-shell-mcp/model-poller wrappers per their canonical release sources; pin Orch/local-shell-mcp/model poller wrappers to `~/.local/bin/python3.12` as required.
4. Recreate Git working copies from retained bare hubs under `/data/workspace/git-remotes`. Restore/reprovision Orch activated releases, `current` activation symlink, and pinned Orch runtime under `/data/home/.local/share/orch-releases` and `/data/home/.local/share/orch-runtime`; ensure `/data/workspace/meta-orchestrator` and `/data/workspace/meta-orchestrator-state` exist with expected config/state before enabling `ORCH_WEB_AUTOSTART` (Orch Web runs from the activated release, not a primary checkout).
5. Reinstall project venvs from saved requirements/constraints receipts; verify `uv run`/`uv tool` workflows and T3/Orch/provider launchers before activation.

Some retained provider directories contain runtime data and are deliberately kept until their state split is verified. The restored environment is not immediately build-ready. No live migration, deletion or backup schedule change is introduced.

Offline measurement 2026-11-30: 4.52 GiB allocated selected data measured
directly; previous measurements add ~1.16 GiB device evidence and ~0.12 GiB
Vibe state, plus ~8 MiB retained Orch releases. Tunnel-home could not be
measured from the unprivileged shell. Approximately 5.8 GiB known selected
data, before compression, archive overhead and local app image; actual
encrypted archive size remains unverified.

### Optional Orch v3 dashboard (0.1.8)

Requires a compatible activated Orch v3 release supporting WSGI SCRIPT_NAME.
Both the CLI and web use the explicit, uv-managed Python environment in
`/data/home/.local/share/orch-runtime/cpython-3.12.16-waitress-3.0.2`.
As the devshell user, run `provision-orch-runtime.sh` explicitly before enabling
the web worker; this is a provisioning step, not part of service startup.
Install `orch-cli.sh` as `/data/home/.local/bin/orch` at the same time. For wheel releases, deploy this Dev Shell
version and update that wrapper **before** activating the wheel. The unchanged
selector `current -> releases/<digest>/orch` points to verified wheel bytes;
`wheel-ready.json` and `venv/` are created by Orch's release installer. The
CLI and web worker pin the selected interpreter, verify artifact and receipt
identity, and do not rescan the installed tree per call. The installer performs
full environment verification on activation or rollback. Legacy ZIP releases
continue using the pinned legacy runtime. Do not remove that runtime while
ZIP rollback remains supported. No Supervisor trust-boundary changes.
Both launchers bind to the selected digest and reject corrupt artifacts. The
release directory and interpreter are owned by the devshell account; processes
with that same UID are trusted, not isolated from each other.
The source checkout is only the Git control-plane root. The web worker verifies
the activated content-addressed artifact and uses the packaged release's own
materialiser, then imports from the verified release cache. Release activation
or rollback restarts only the web worker. A missing or invalid activation
fails closed; it never falls back to the mutable checkout or system Python.
Set ORCH_WEB_AUTOSTART only after confirming HA Supervisor ingress admin
authorization and trusted peer identity. The internal 8097 listener is not
mapped to the host. HA Ingress uses the validated `X-Forwarded-Prefix` from the
authenticated Supervisor peer (HA >= 2026.12.0 manifest minimum; Supervisor
sanitizes it). When the standard header is absent, the runtime accepts a
validated legacy `X-Ingress-Path` fallback only; malformed or conflicting
prefix headers are rejected and never fall back. Direct Tailscale access
requires the independently verified proxy peer and explicit login allowlist.
Do not trust forwarded IPs or publish the listener. Stop the previous
temporary tmux dashboard before enabling the supervised listener. Test
admin/non-admin and unauthenticated access, navigation, and restart recovery on
the actual HA instance before accepting rollout. Selective backup and
durable-directory migration are separate.


## Historical validation

- [Base-image upgrade test report (2026-12-01)](../docs/research/dev-shell-base-image-upgrade-2026-12-01.md) — Orch #432, superseded by #438.


### Operator T3 maintenance hold

From a trusted root terminal in the running Dev Shell container, create
`/data/t3-maintenance.stop` only after checking T3 runs and Orch operations
are idle. The supervisor stops T3 using SIGTERM with up to 60 seconds of
grace, then escalates if required. The stop is non-blocking: the supervisor
loop keeps serving other services while waiting for T3 to exit. The hold
persists across container restarts; an ordinary unexpected T3 exit still
triggers automatic restart. When the T3 leader exits on SIGTERM, the supervisor
keeps it unreaped, gives same-group descendants a 2s grace, then group-SIGKILLs
and reaps it, so a descendant that ignores SIGTERM does not outlive the stop.
Removing the marker while a stop is still draining does not cancel it: the
SIGKILL escalation timer keeps running and T3 is not restarted until the old
process has been reaped. Remove the marker as root when ready to resume
supervision. The agent user does not have write access to the root-owned
/data directory. This is an explicit stop request, not a T3 drain API or
proof that external provider processes are idle. It does not disable the
shell, web or tunnel services.

## Optional Orch urgent T3 wake watcher

Routine historical review wakes require a separate explicit opt-in: set `ORCH_T3_ROUTINE_WAKE_ENABLE: true` only with `ORCH_T3_WAKE_ENABLE: true` and supervised T3. Default false. The setting is forwarded only to the scoped watcher; routine delivery remains gated by Orch's exact-review, free-model, hold, deduplication and rate checks. Restart Dev Shell to apply changes.

Native T3 MCP verification is a separate opt-in (`ORCH_T3_NATIVE_VERIFY_ENABLE`, default false). Configure `ORCH_T3_PROVIDER_BINDINGS` with the exact, unambiguous T3 provider instance/driver map before enabling it. Only the supervised T3 process tree receives the loopback verifier origin and short-lived local read-auth mode; shared shell and tunnel children do not inherit watcher or verifier options. No standing bearer is passed to the T3 tree. Invalid opt-in bindings prevent T3 startup without disabling the recovery shell. The verifier still requires authenticated exact native-to-logical bindings, and existing legacy owner handles are not transferred automatically. Validate standalone and T3-native clients, wrong-owner rejection, and reconnect before production activation.

Requires a released Orch with native stop/hold enforcement (#349), a valid existing shared candidate hold store, and supervised T3 (`T3_AUTOSTART: true`). Leave `ORCH_T3_WAKE_ENABLE` off until the exact local T3 environment and provider bindings have been checked. Set `ORCH_T3_WAKE_ENVIRONMENT_ID` to the operator-pinned UUID returned by the local protocol-2 environment descriptor and `ORCH_T3_PROVIDER_BINDINGS` to the JSON mapping of native namespaces to verified provider instance/driver pairs. For example, an installation using the matching instance and driver may use `{"opencode":{"instance":"opencode","driver":"opencode"}}`. Do not guess provider IDs. For Junie routine recovery, the only supported ACP binding is `"junie":{"instance":"junie","driver":"acpRegistry"}`, and it requires a compatible Orch release with the exact Junie Lite cost/lifecycle checks. This does not enable other ACP agents or general native CLI identity. Enable using the HA app configuration, not by modifying the running container.

The Dev Shell supervisor launches the installed `orch t3-watch --supervised` as `devshell`. The released Orch runtime obtains separate read and operate scoped T3 sessions (15-minute TTL), validates returned scopes and expiration, writes private per-run token files and recycles the watcher before expiry; revocation is best effort and TTL bounds crashes. Tokens are never logged or passed as process arguments. The persistent private `meta-orchestrator-state/t3-watch` directory retains the index and deduplication receipts across rotation, release and app restarts. Preserve that directory; do not discard the ledger. T3 maintenance stops the watcher; release changes recycle it. A watcher crash restarts with bounded exponential backoff (15 s doubling to a 300 s cap), reset after 600 s of sustained uptime, a release change or a deliberate stop, so a crash loop cannot respawn it every 15 s indefinitely. Missing or invalid credentials, pin, bindings, store or lifecycle evidence fail closed. This does not start the autonomous dispatcher or clear operator holds. Disable delivery while retaining receipts via the release-owned private `meta-orchestrator-state/t3-watch/settings.json` file: set `wake_enabled` or `routine_enabled` to false, or replace `provider_bindings` with a verified map. Publish an atomic mode-0600 file owned by devshell. Changes recycle only the watcher. HA startup opt-ins and the environment pin remain authoritative, and the separate native T3 verifier continues to use HA bootstrap configuration. Install a compatible Orch release before this image; rolling back to an older Orch release safely disables the watcher until a compatible release is restored. See Orch's T3 urgent notice delivery documentation.
