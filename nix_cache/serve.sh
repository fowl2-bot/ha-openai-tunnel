#!/bin/sh
set -eu
# Never evaluate the SSH command supplied by the client. Native legacy
# --write is trusted publisher authority (includes build/import RPCs).
case "${3:-}" in
  external)
    /usr/local/bin/cache-entrypoint --check-store
    root=/cache-media/dawnha_storage/@nix-cache
    ;;
  test) root=/data/cache ;;
  *) exit 1 ;;
esac
store="local?root=$root"
case "$1" in
  read) exec nix-store --store "$store" --serve ;;
  publish)
    # Check disk reserve before accepting a new publisher session. This is a
    # guard, not a hard quota: one large/concurrent import can exceed it.
    free=$(df -Pk "$root" | awk 'NR==2 {print $4}')
    case "$free" in ''|*[!0-9]*) exit 1;; esac
    if [ "$free" -lt "$(($2 * 1024 * 1024))" ]; then
      echo 'Nix cache disk reserve reached; operator GC required' >&2
      exit 1
    fi
    exec nix-store --store "$store" --serve --write
    ;;
  *) exit 1 ;;
esac
