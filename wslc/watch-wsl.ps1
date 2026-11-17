# Attach to native WSL agent tmux sessions from a Windows terminal.
[CmdletBinding()]
param(
    [string]$Session = '',
    [string]$Distribution = '',
    [switch]$Writable,
    [switch]$List
)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw 'WSL is unavailable.'
}
if ($Writable -and -not $List) {
    Write-Warning 'Writable mode permits editing the same terminal as the MCP agent.'
}
$wslArgs = @()
if ($Distribution) { $wslArgs += @('--distribution', $Distribution) }
$mode = $(if ($Writable) { 'writable' } else { 'readonly' })
$action = $(if ($List) { 'list' } else { 'watch' })
$watch = @'
set -e
socket="$HOME/.local/share/dev-shell-mcp-native/tmux.sock"
if ! command -v tmux >/dev/null; then
  echo 'tmux not found in this WSL distribution.' >&2
  exit 1
fi

if [[ -z "$1" || "$3" = list ]]; then
  if ! tmux -S "$socket" list-sessions >/dev/null 2>&1; then
    echo 'No tmux sessions found. Is the native WSL MCP server running?' >&2
    exit 1
  fi
  mapfile -t sessions < <(tmux -S "$socket" list-sessions -F '#{session_name}')
  echo 'Available tmux sessions:'
  for i in "${!sessions[@]}"; do
    printf '  %d) %s\n' "$((i + 1))" "${sessions[i]}"
  done
  if [[ "$3" = list ]]; then
    exit 0
  fi
  while true; do
    if ! read -r -p 'Session number (q to quit): ' selection; then
      echo 'No selection. Pass -Session <name> to skip the menu.' >&2
      exit 1
    fi
    if [[ "$selection" = q || "$selection" = Q ]]; then
      exit 0
    fi
    if [[ "$selection" =~ ^[0-9]+$ ]] &&
       (( 10#$selection >= 1 && 10#$selection <= ${#sessions[@]} )); then
      session="${sessions[10#$selection - 1]}"
      break
    fi
    echo 'Invalid selection.'
  done
else
  session="$1"
fi

if ! tmux -S "$socket" has-session -t "=$session" 2>/dev/null; then
  echo "Session '$session' unavailable. Run watch-wsl.cmd -List to see sessions." >&2
  exit 1
fi

echo "Watching '$session' ($2). Detach with Ctrl+B, then D."
if [[ "$2" = writable ]]; then
  exec tmux -S "$socket" attach-session -t "=$session"
else
  exec tmux -S "$socket" attach-session -r -t "=$session"
fi
'@
# PowerShell here-strings inherit CRLF from Windows checkouts.
# A CR in bash -c changes the meaning of 'set -e' and 'if'.
$watch = $watch.Replace([char]13, '')
$wslArgs += @('--exec', 'bash', '-c', $watch, 'watch-wsl', $Session, $mode, $action)
& wsl.exe @wslArgs
if ($LASTEXITCODE -ne 0) { throw "WSL tmux watcher exited with code $LASTEXITCODE" }
