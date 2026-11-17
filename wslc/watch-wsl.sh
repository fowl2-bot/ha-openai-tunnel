#!/usr/bin/env bash
set -e
socket="$HOME/.local/share/dev-shell-mcp-native/tmux.sock"
if ! command -v tmux >/dev/null; then
  echo 'tmux not found in this WSL distribution.' >&2
  exit 1
fi

if [[ "${1:-}" = --dashboard ]]; then
  version=0.10.3
  tools_dir="$HOME/.local/share/dev-shell-mcp-native/bin"
  binary="$tools_dir/tmuxwatch-$version"
  case "$(uname -m)" in
    x86_64) arch=amd64; sha=1b4e5f1475ab39256c114653dd260e14cde831c75498de51fbdb7aeb315d394c ;;
    aarch64|arm64) arch=arm64; sha=e0d15805b4ef300cdee33b9fd4c1c6e10848adc4362b2d1da725dbead2b45422 ;;
    *) echo "Unsupported tmuxwatch CPU architecture: $(uname -m)" >&2; exit 1 ;;
  esac
  if [[ ! -x "$binary" ]]; then
    mkdir -p "$tools_dir"
    temp_dir=$(mktemp -d)
    trap 'rm -rf "$temp_dir"' EXIT
    archive="tmuxwatch_$version"_"linux_$arch.tar.gz"
    printf 'Installing verified tmuxwatch v%s (%s) into WSL profile...\n' "$version" "$arch"
    curl -fsSL --retry 2 --connect-timeout 10 --max-time 45 \
      "https://github.com/steipete/tmuxwatch/releases/download/v$version/$archive" \
      -o "$temp_dir/$archive"
    printf '%s  %s\n' "$sha" "$temp_dir/$archive" | sha256sum -c - >/dev/null
    tar -xzf "$temp_dir/$archive" -C "$temp_dir" ./tmuxwatch
    install -m 0755 "$temp_dir/tmuxwatch" "$binary"
    rm -rf "$temp_dir"
    trap - EXIT
  fi
  # Native tmux honours TMUX as the socket selector. No wrapper executable.
  # tmuxwatch is interactive (including send-keys and kill-session actions).
  export TMUX="$socket,0,0"
  exec "$binary" --interval 1s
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
