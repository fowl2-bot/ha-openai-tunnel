#!/usr/bin/env bash
set -e
socket="$HOME/.local/share/dev-shell-mcp-native/tmux.sock"
if ! command -v tmux >/dev/null; then
  echo 'tmux not found in this WSL distribution.' >&2
  exit 1
fi

if [[ "${1:-}" = --list ]]; then
  if ! tmux -S "$socket" list-sessions -F '#{session_name}' 2>/dev/null; then
    echo 'No tmux sessions found. Is the native WSL MCP server running?' >&2
    exit 1
  fi
  exit 0
fi

session="${1:?Session name required}"
mode="${2:-readonly}"
if ! tmux -S "$socket" has-session -t "=$session" 2>/dev/null; then
  echo "Session '$session' unavailable. Run watch-wsl.cmd -List to see sessions." >&2
  exit 1
fi

echo "Watching '$session' ($mode). Detach with Ctrl+B, then D."
if [[ "$mode" = writable ]]; then
  exec tmux -S "$socket" attach-session -t "=$session"
else
  exec tmux -S "$socket" attach-session -r -t "=$session"
fi
