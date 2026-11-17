# Dev Shell MCP with Windows WSL containers (`wslc`)

This is **not a separate implementation**: `wslc` builds the same `dev_shell_mcp/Dockerfile` as the HAOS app. Git repositories and the GitHub CLI authentication persist in a named Linux volume. It needs no Docker Desktop, Windows admin shell access, or host filesystem mount.

## Requirements

- Windows with WSL containers (generally available since September 2026).
- `wsl --update` and `wslc version` from PowerShell. Follow Microsoft's [WSL container guide](https://learn.microsoft.com/en-us/windows/wsl/tutorials/wsl-containers).
- A **new dedicated OpenAI tunnel** and a restricted runtime API key with Tunnels Read + Use.

## Setup (PowerShell)

From the cloned `ha-openai-tunnel` repository:

```powershell
Copy-Item .\wslc\wslc.env.example .\wslc\wslc.env
notepad .\wslc\wslc.env
.\wslc\start.ps1
```

The PowerShell script pulls GitHub changes (fast-forward only, if run from a Git clone), builds only when image inputs change, and starts/recreates the container as needed. Repeated runs with no changes do nothing; stopped containers are started without rebuilding. Changing `wslc.env` recreates the container without rebuilding the image. The named volume `dev-shell-mcp-data` preserves the workspace and GitHub login. The dedicated outbound tunnel provides ChatGPT access. Secrets are read through `--env-file`; `wslc.env` and deployment state files are gitignored.

**Updating (same command as setup):**

```powershell
.\wslc\start.ps1
```

To get automatic updates, make sure the repository was obtained using `git clone https://github.com/fowl2-bot/ha-openai-tunnel.git`, not a downloaded ZIP. If upgrading from a ZIP, clone once and copy your existing `wslc.env` to the new checkout's `wslc` directory. Do **not** copy or delete the named volume; it is managed by `wslc` separately. The first run from a new checkout rebuilds and adopts the existing container. `-SkipUpdate` disables the fetch for offline use; `-ForceRebuild` rebuilds even if inputs have not changed. `git pull --ff-only` refuses conflicts rather than overwriting local changes.

Updates are checked when you explicitly run the script, **not** automatically in the background.

In ChatGPT, use `shell_exec` to verify `pwd`, `git --version`, `gh --version`; use a `shell_spawn` PTY for `gh auth login --hostname github.com --git-protocol https --web`. Authenticate the dedicated bot account in your browser, then run `gh auth setup-git`.

## Lifecycle

```powershell
wslc container logs dev-shell-mcp
wslc container stop dev-shell-mcp
wslc container start dev-shell-mcp
wslc container restart dev-shell-mcp
```

The named volume survives container removal; back it up appropriately because it contains the authenticated `gh` configuration. The shell and tunnel processes do not survive a container stop, but Git repositories and credentials do.

Re-run `start.ps1` to fetch updates, rebuild when necessary, and replace the container. The old container remains running if downloading or building fails. **Do not delete the named volume** if you want to keep the workspace or GitHub login.

### Windows integration

- The workspace is inside the named WSL container volume, **not** an arbitrary Windows folder.
- `wslc exec` and `wslc container cp` can transfer files; future optional bind mounts can expose selected Windows folders, at the cost of different filesystem semantics.
- Keep `wslc.env` private, and don't grant shell access to a Windows user profile or the WSL host.
- Availability requires Windows and the WSL containers runtime to be running; container auto-start after host reboot isn't configured by this script.

**Validation:** The common image is built in GitHub Actions for amd64 and aarch64. The portable environment fallback is smoke-tested on Linux. `wslc` itself cannot be exercised in this repository's current Linux CI runner; run `start.ps1` on a supported Windows machine for end-to-end verification.

## USB devices

WSL containers currently have no supported `--device`/USB passthrough. A device attached using `usbipd attach --wsl` is visible to an ordinary WSL2 distro, **not** inside this WSL container. For USB firmware diagnostics, run a separate MCP shell directly in a normal WSL2 distro rather than weakening the dedicated development container. See [Microsoft's USB instructions](https://learn.microsoft.com/en-us/windows/wsl/connect-usb) and [WSL USB passthrough issue #41031](https://github.com/microsoft/WSL/issues/41031).

## Double-click launchers

- **`wslc/start.cmd`** runs the existing `start.ps1` with `-ExecutionPolicy Bypass` for this invocation only. Extra arguments are passed through (for example `start.cmd -ForceRebuild`). It does not modify Windows' persistent execution policy.
- **`wslc/start-wsl.cmd`** starts a **separate native WSL** tmux-backed MCP server and OpenAI tunnel using the **same** `wslc.env`, with no container or GitHub CLI required. Optional: `start-wsl.cmd -Distribution Ubuntu`. Press Ctrl+C to stop the tunnel (existing tmux sessions continue).
- **`wslc/watch-wsl.cmd`** lists native WSL tmux sessions and prompts you to select one (or **0 for all sessions in a live dashboard**), then attaches in **read-only mode**. Use `watch-wsl.cmd -All` to show every session in a **live tmuxwatch dashboard in the current terminal**, automatically tracking new or removed sessions, `-List` to display sessions without attaching, `-Session carplay` to skip the menu, or `-Distribution Ubuntu` to select a WSL distribution. Detach with `Ctrl+B`, then `D`. Use `-Writable` to take control explicitly. The watcher runs the LF-normalized watch-wsl.sh script via a translated WSL path (avoiding Windows PowerShell argument and line-ending issues). The all-session view uses the MIT-licensed tmuxwatch TUI (https://github.com/steipete/tmuxwatch); its pinned, SHA-256-verified Linux binary is downloaded into the WSL user profile on first use. It uses the standard `TMUX` environment variable to select the dedicated MCP socket without an adapter. **Unlike single-session read-only attachment, tmuxwatch is interactive** and supports sending keys and killing stale sessions. Press `q` to return to the terminal.

### Keeping Windows awake

`start-wsl.cmd` starts a Windows sleep guard automatically, without admin privileges.
While the native WSL tunnel is running:

- On AC power, prevent automatic idle sleep indefinitely. The display may still turn off.
- On battery, release the request within 20 seconds; re-enable it when AC returns.
- On exit (or launcher crash), stop the guard. The guard watches the launcher PID as a fallback.

This does not override explicit sleep, lid-close behaviour, hibernation, restart, or sign-out.
It does not configure Windows startup; run `start-wsl.cmd` after reboot.
The guard writes diagnostic status to `%TEMP%\dev-shell-wsl-awake-<launcher-PID>.status`.

The native WSL launcher requires **tmux 3.0+, python3, curl, tar, and coreutils and util-linux** (on Ubuntu: `sudo apt update && sudo apt install tmux python3 curl`). On first run it downloads the pinned, checksum-verified `tmux-mcp-rs v0.6.0` prebuilt binary and the pinned OpenAI tunnel runtime v0.0.21. Later launches reuse these files. No WSL GitHub authentication is required.

The tunnel launches `tmux-mcp-rs` through native **stdio MCP** (`MCP_COMMAND`), so no HTTP bridge or additional TCP listener is required. A minimal stdio compatibility wrapper (`mcp-legacy-stdio.py`) answers modern `server/discover` probes with JSON-RPC `-32601 Method not found` without terminating the child, allowing ChatGPT's MCP client to fall back to the supported 2025 `initialize` handshake. All other MCP frames pass through unchanged. This is required by the pinned `rmcp` implementation in `tmux-mcp-rs v0.6.0`; it is not an HTTP bridge or a replacement MCP server. It uses a dedicated Unix tmux socket at `~/.local/share/dev-shell-mcp-native/tmux.sock` and a local config file at `~/.local/share/dev-shell-mcp-native/tmux-mcp.toml`. The initial `workspace` session is created automatically. Create separate named sessions or panes for parallel tasks, and attach independently with `watch-wsl.cmd -Session <name>`. **One tracked command per pane at a time**; terminals have independent shell state but share the underlying WSL filesystem and user account. Use separate Git worktrees for simultaneous development against one repository.

Stop the old native WSL launcher before switching from relay-shell to tmux-mcp-rs. New launches use a local `flock` lock to refuse duplicate native tunnel processes. **Fix for early tmux launcher versions:** a tmux daemon could inherit `tunnel.lock`, leaving a stale "already running" error after the tunnel exits. Updating the repository and running `start-wsl.cmd` again uses the corrected `tunnel-v2.lock` and preserves existing tmux sessions; no manual lock-file deletion or tmux restart is needed. Check that the previous tunnel process really stopped before starting a replacement.

The updated launcher prevents tmux from inheriting the tunnel credentials and scrubs the *tmux-managed* session/global environment for existing sessions. Shells and tmux daemons already running under an earlier launcher may retain their inherited environment until restarted; don't expose them to other users.

The tmux server persists after the MCP/tunnel process exits, until its last session is closed or the WSL distribution stops. You can restart `start-wsl.cmd` to reconnect without losing tmux sessions. Tracking state in `tmux-mcp-rs` may not survive a restart; shell processes continue in tmux.

The default policy restricts the MCP server to the dedicated socket and advertises a bounded set of tmux tools, but allows ordinary shell commands and interactive keys. Native WSL is **not a sandbox**. Do not treat terminal capture as secret-safe audit logging.

**Important:** Both launchers read `wslc.env`. If running both simultaneously, **give native WSL a separate tunnel ID and runtime key** (or stop the WSL container) to avoid two clients claiming the same tunnel. Native WSL's shell runs as your normal Linux account and has access to that account's filesystem, network, and USB devices passed through with `usbipd-win`. Unlike the isolated `wslc` container, it is **not a security sandbox**, and processes of the same Linux user may inspect each other's credentials. Restrict use to a trusted dedicated WSL distro if possible.

`wslc.env` is parsed as literal `KEY=value` entries on Windows (not executed as a shell script). Only four expected keys are forwarded using `WSLENV`; the credential is not placed into the command line or written to disk by the launcher. The WSL distribution's normal environment remains accessible to the MCP shell.

### Windows line endings

The native WSL launcher strips Windows CRLF characters from the Bash script while launching. The repository also forces LF for `*.sh` through `.gitattributes` so future checkouts work with `core.autocrlf=true`. A GitHub CLI update in the shared development image is also picked up by rerunning `start.cmd`; its existing named volume keeps your GitHub login.
