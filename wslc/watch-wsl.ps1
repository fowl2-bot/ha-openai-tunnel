# Read-only attachment to native WSL agent tmux sessions.
[CmdletBinding()]
param(
    [string]$Session = 'workspace',
    [string]$Distribution = '',
    [switch]$Writable
)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw 'WSL is unavailable.'
}
if ($Writable) {
    Write-Warning 'Writable mode permits editing the same terminal as the MCP agent.'
} else {
    Write-Host "Watching session '$Session' in read-only mode. Detach with Ctrl+B, then D."
}
$wslArgs = @()
if ($Distribution) { $wslArgs += @('--distribution', $Distribution) }
$mode = $(if ($Writable) { 'writable' } else { 'readonly' })
$watch = @'
set -e
socket="$HOME/.local/share/dev-shell-mcp-native/tmux.sock"
if ! command -v tmux >/dev/null; then
  echo 'tmux not found in this WSL distribution.' >&2
  exit 1
fi
if ! tmux -S "$socket" has-session -t "=$1" 2>/dev/null; then
  echo "Session '$1' unavailable. Existing sessions:" >&2
  tmux -S "$socket" list-sessions 2>&1 || true
  exit 1
fi
if [[ "$2" = writable ]]; then
  exec tmux -S "$socket" attach-session -t "=$1"
else
  exec tmux -S "$socket" attach-session -r -t "=$1"
fi
'@
$wslArgs += @('--exec', 'bash', '-c', $watch, 'watch-wsl', $Session, $mode)
& wsl.exe @wslArgs
if ($LASTEXITCODE -ne 0) { throw "WSL tmux watcher exited with code $LASTEXITCODE" }
