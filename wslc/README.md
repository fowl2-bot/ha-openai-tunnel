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

The PowerShell script builds the image, creates `dev-shell-mcp-data` (if absent), and runs the container detached, with no published ports. The dedicated outbound tunnel provides ChatGPT access. Secrets are read through `--env-file`; `wslc.env` is gitignored.

In ChatGPT, use `shell_exec` to verify `pwd`, `git --version`, `gh --version`; use a `shell_spawn` PTY for `gh auth login --hostname github.com --git-protocol https --web`. Authenticate the dedicated bot account in your browser, then run `gh auth setup-git`.

## Lifecycle

```powershell
wslc container logs dev-shell-mcp
wslc container stop dev-shell-mcp
wslc container start dev-shell-mcp
wslc container restart dev-shell-mcp
```

The named volume survives container removal; back it up appropriately because it contains the authenticated `gh` configuration. The shell and tunnel processes do not survive a container stop, but Git repositories and credentials do.

If you need to rebuild after source changes, stop and remove the container, then rerun `start.ps1`. **Do not delete the named volume** if you want to keep the workspace or GitHub login.

### Windows integration

- The workspace is inside the named WSL container volume, **not** an arbitrary Windows folder.
- `wslc exec` and `wslc container cp` can transfer files; future optional bind mounts can expose selected Windows folders, at the cost of different filesystem semantics.
- Keep `wslc.env` private, and don't grant shell access to a Windows user profile or the WSL host.
- Availability requires Windows and the WSL containers runtime to be running; container auto-start after host reboot isn't configured by this script.

**Validation:** The common image is built in GitHub Actions for amd64 and aarch64. The portable environment fallback is smoke-tested on Linux. `wslc` itself cannot be exercised in this repository's current Linux CI runner; run `start.ps1` on a supported Windows machine for end-to-end verification.
