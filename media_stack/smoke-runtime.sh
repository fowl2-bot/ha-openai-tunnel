#!/usr/bin/env bash
# Shared disposable smoke-test engine selection. Source from Bash only.
# Docker remains the default; Podman must be local and rootless.
case "${MEDIA_STACK_CONTAINER_ENGINE:-docker}" in
  docker)
    fixture_admin() { sudo "$@"; }
    fixture_remove() { rm -rf -- "$1"; }
    ;;
  podman)
    if [[ "$(podman --remote=false info --format '{{.Host.Security.Rootless}}')" != true ]]; then
      echo 'Local rootless Podman required' >&2
      return 1
    fi
    if [[ "${RUN_BROWSER_SSO:-false}" == true ]]; then
      echo 'WebKit smoke is not yet validated under rootless Podman' >&2
      return 1
    fi
    # Use the same namespace mapping for bind-mount fixtures and the
    # container. Do not change ownership on the host as real root.
    docker() {
      if [[ "$1" == run ]]; then
        shift
        podman --remote=false run --userns=host "$@"
      else
        podman --remote=false "$@"
      fi
    }
    fixture_admin() { podman --remote=false unshare "$@"; }
    fixture_remove() { fixture_admin rm -rf -- "$1"; }
    ;;
  *)
    echo 'Unsupported MEDIA_STACK_CONTAINER_ENGINE (docker or podman)' >&2
    return 1
    ;;
esac
