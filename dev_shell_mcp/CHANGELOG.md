# Changelog

## 0.1.24 - 2026-12-17

- Add static regression guards for the native OpenSSL build dependencies (Orch #652): the Dockerfile package list and build-time assertion, the amd64 smoke test, the documented preflight/jLap guidance, and the amd64+aarch64 image targets are checked by `test_image_dependencies.py` without building an image.

## 0.1.23 - 2026-12-17

- Record verification proof for Orch #652: the native OpenSSL build dependencies baked into the image (`libssl-dev`) resolve via `pkg-config` and link a trivial program, and `cargo check -p catplay_carplay --offline` succeeds against them (CatPlay side), closing the remaining CatPlay openssl-sys verification. aarch64 image build remains CI-only.

## 0.1.22 - 2026-12-12

- Refresh immutable uv/uvx to 0.13.14 and GitHub CLI to 2.107.0 using verified release checksums for both architectures.
- Include the previously merged optional independent Orch tunnel, disabled by default.

## 0.1.21 - 2026-12-09

- Launch the release-owned Orch watcher with reloadable private settings. Requires a compatible Orch release; subsequent watcher changes no longer require a DevShell rebuild. Retain the separate native T3 verifier bootstrap and maintenance gate.

## 0.1.20 - 2026-12-09

- Accept the exact opt-in Junie ACP watcher binding (PR #482). Requires compatible Orch routine-recovery policy; all cost, identity and lifecycle safeguards remain in place.

## 0.1.19 - 2026-12-09

- Add separate default-off routine historical review notice wake configuration (#863), scoped exclusively to the supervised Orch watcher. Requires urgent wakes and supervised T3; Orch retains free-model, hold and rate gates.

## 0.1.18 - 2026-12-09

- Isolate watcher settings from shared shell and tunnel environments and introduce explicit opt-in native T3 verifier configuration (#861).
- Retain the deployed 0.1.17 relay UID listener ownership fix (#854).

## 0.1.17 - 2026-12-08

- Fix relay-shell startup readiness on protected HAOS: perform socket ownership inspection under the relay UID, retaining exact session checks and fail-closed behavior.

## 0.1.16 - 2026-12-07

- Support a persistent root-owned T3 maintenance hold and explicit resume; ignore untrusted markers. Allow up to 60 seconds for graceful T3 shutdown within the 120-second app stop timeout.
- Harden process-group shutdown and crash recovery across T3, relay-shell, tunnel and Orch Web: sweep surviving descendants, guard against PID reuse, preserve escalation across hold changes, and bound post-SIGKILL waits.
- Clarify relay-shell signal-provenance limits and add regression coverage. Sender attribution is recorded only when observed by the wrapper; signals sent directly to the child may have unknown senders.
- Verify relay listener ownership before declaring readiness, avoiding false success from an orphaned listener.
- Add an opt-in supervised Orch T3 urgent-notice watcher with renewable scoped credentials and explicit environment binding; disabled by default.
- Expand isolated supervisor, shutdown-budget, readiness and runtime regression coverage. Retain existing wheel and legacy runtime support; no Orch database migration is performed by this app update.

## 0.1.15 - 2026-12-06

- Relay-shell is now an independently supervised child after startup: a relay-shell runtime crash or external signal no longer exits the whole process tree. The launcher records the event and keeps the outbound tunnel, T3, cron and Orch Web running, so the HA watchdog is no longer triggered by a relay-shell-only failure. (`--check-config` still runs before supervision starts and can abort startup on a config error.)
- Relay-shell restarts use bounded exponential backoff (15 s doubling to a 300 s cap, reset after 600 s of sustained uptime or once the MCP endpoint is ready). Startup readiness is reported in launcher logs and the audit log; a shell that is not (yet) ready no longer aborts the launcher.
- Redacted signal provenance: relay-shell runs behind a minimal wrapper using Linux `signalfd` (no ptrace, no tracing, no privileges). It captures signal number, sender PID/UID (where the kernel siginfo carries them) and timestamps, forwards the signal to relay-shell, and re-raises it so wait status still distinguishes signal deaths from ordinary exits. On non-Linux platforms it degrades to signal-number-only capture.
- New root-owned `/data/diag` audit area: `relay-shell-events.jsonl` (bounded event log: spawn, ready, crash, external-signal, supervisor-stop, launch-failed), `relay-shell-outage.json` (last outage) and `relay-shell-signal.json` (last captured signal). Records contain only structural fields (signals, PIDs, UIDs, timestamps, exit codes); credentials, environment values and command lines are never written. Provenance files are read back through a strict field whitelist.
- New `python start.py --relay-diagnostics` command explains the last relay-shell outage (cause, sender where known, named child PID, readiness, scheduled retry) without a restart, and distinguishes (a) relay-shell crash, (b) supervisor-requested stop, and (c) process-wide shutdown (the launcher itself received SIGTERM/SIGINT, whose number is also reported).
- 44 isolated regression tests (external SIGTERM/SIGINT, failed start, crash loop with backoff bounds and reset, supervisor stop, relay death not affecting other children, provenance formatter with simulated data, signalfd parser, whitelist redaction, wrapper integration on Linux).

## 0.1.14 - 2026-12-06

- Add supervised native Debian cron to the Dev Shell app: foreground `cron` runs under the existing launcher supervisor, starts after app restart, shuts down cleanly on stop, and an isolated cron failure is retried every 15 seconds without taking down relay-shell or the tunnel.
- Support persistent, explicitly configured devshell jobs in `/data/cron/jobs.crontab` (crontab(5) format, reinstalled on file change). Jobs are installed into the devshell spool with a sanitized environment: only `SHELL`, `PATH`, `HOME`, `LOGNAME`, `LANG` and `TZ` (when set) reach jobs; no Supervisor token, tunnel or control-plane credentials are inherited.
- Bake `cron`, and a `cron-job-run` wrapper that gives every job bounded per-job logging (256 KiB rotation, one retained generation) in `/data/cron/log/`; non-overlap via `flock` is the default for every job, opt-out per job with `# cron-overlap: allow`.
- Escape literal `%` in job commands as `\%` when installing the sanitized crontab (cron treats an unescaped `%` as a newline/stdin separator); operator-written `\%` is kept as-is and a `%` in schedule fields is rejected as invalid.
- Bound job logs during each run, not only between runs: a single job run can no longer push `/data/cron/log/<job>.log` past the cap (previously a 3 MiB run was possible against the 256 KiB cap). Surplus output is dropped and announced in the log; the job is never killed by the bound and its exit status is still recorded.
- Managed runtime paths: root-owned `/data/cron` with devshell-owned `jobs.crontab` (0644), `locks/` and `log/`. `cron/jobs.crontab` is added to the backup inclusion list; logs and locks stay excluded.
- Document job format, name/overlap directives, and how to add a job in `dev_shell_mcp/DOCS.md`; extend the amd64 smoke test with a live cron integration check (execution, sanitization, permissions, failure isolation, restart survival, clean shutdown).

## 0.1.13 - 2026-12-06

- Bake Debian trixie `libssl-dev` in the Dev Shell image so native OpenSSL builds (for example Rust `openssl-sys` crates) resolve headers and link libraries via pkg-config without host provisioning.
- Assert OpenSSL pkg-config discovery plus a compile-and-link smoke check in the Dockerfile (covers cross-target aarch64 builds) and in the amd64 smoke test.
- Document host-vs-cross-target dependency expectations, an exact native-build preflight command, and the disposable jLap build container alternative in `dev_shell_mcp/DOCS.md`.

## 0.1.12 - 2026-12-06

- Support verified versioned Orch wheel environments in the CLI and web supervisor. Preserve legacy ZIP release selection and rollback.
- Includes the previously staged 0.1.11 runtime and smoke-test updates.

## 0.1.11 - 2026-12-06

- Remove the duplicate top-level `panel_icon` key so the local staging parser accepts the manifest unchanged.
- Update pinned uv/uvx to 0.13.13 for both supported architectures (official SHA-256 checksums verified).
- Refresh baked CPython 3.14.10 build containing OpenSSL 3.5.10; assert OpenSSL 3.5.10 at build time and in smoke test.
- Fix smoke-test quoting regression so bash -n passes inside the docker smoke script.

## 0.1.10 - 2026-12-01

- Move the HAOS dev shell image to `debian:trixie-slim` with no system Python or pip.
- Bake pinned uv/uvx 0.13.10, a managed Python 3.14.10 runtime, relay-shell 0.5.3, waitress 3.0.2, and locked transitive dependencies under `/opt/devshell`.
- Run launcher and supervised Python workers with explicit `/opt/devshell/venv/bin/python`.
- Keep ordinary agent PATH free of `python`/`python3`/`pip`; use explicit `uv run`/`uv tool` workflows for managed runtimes.
- Do not leak `UV_PYTHON_INSTALL_DIR`/`UV_NO_CACHE` globally; expose baked managed runtimes via user-default uv python dir symlinks so uid 10001 persistent installs and existing interpreter discovery work.
- Add stable developer utilities (ripgrep, fd-find, procps, lsof, iproute2, dnsutils, rsync, zip/unzip, zstd, file, sqlite3) while preserving pinned gh 2.106.0 and tunnel-client v0.0.21.

## 0.1.9 - 2026-11-30

- Expose local HA app sources to Dev Shell for ordinary Git mirror publication. Keep Supervisor API access disabled.
- Update pinned GitHub CLI from 2.104.0 to official 2.106.0 (release 2026-11-25), with independently verified SHA-256 checksums for amd64 and arm64.

## 0.1.8 - 2026-11-30

- Optional supervised Orch v3 web dashboard with HA Ingress mount support.
- Preserve T3 and relay-shell startup; no backup layout migration.

## 0.1.7 - 2026-11-30

- Fix non-login relay-shell PATH so user-installed tools such as Orch are discoverable.
- Preserve the deployed 0.1.5 T3 supervision and authenticated network options.
- Avoid duplicating the local bin entry in the T3 environment.
- Selective backup and native Orch Web changes remain separate, pending migration and acceptance.

## 0.1.5 - 2026-11-26

- feat(dev-shell): optional T3 auto startup and crash recovery
- feat(dev-shell): authenticated LAN on 3773
- chore(dev-shell): HAOS boot auto
- feat(dev-shell): independent supervision
- chore(dev-shell): retain existing persistent data and T3 Connect settings

## 0.1.4 - 2026-11-17

- fix(dev-shell): warn next agent after interrupted HA operations (#31)

## 0.1.3 - 2026-11-17

- feat(dev-shell): add cooperative HA write lock and tmux (#30)

## 0.1.2 - 2026-11-16

- fix(wsl): normalize CRLF and update pinned GitHub CLI (#25)

## 0.1.1 - 2026-11-16

- feat: persistent MCP development shell for HAOS and WSL containers (#19)
