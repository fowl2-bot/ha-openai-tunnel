#!/usr/bin/env bash
# Preflight the native OpenSSL build dependencies (headers, pkg-config
# metadata and linker libraries) used by Rust openssl-sys and other native
# builds. Read-only: this never installs packages or edits the system.
#
# Run it in the exact environment that will execute the build.
# Exit codes: 0 ok, 10 pkg-config missing, 11 cc missing,
#             12 OpenSSL pkg-config metadata missing, 13 compile/link failed,
#             14 compiled probe failed to run.
set -u

readonly PROG="preflight-openssl"

fail() {
  local code="$1"
  shift
  printf '%s: FAIL: %s\n' "$PROG" "$*" >&2
  exit "$code"
}

hint() {
  printf '%s: HINT: %s\n' "$PROG" "$*" >&2
}

container_hint() {
  hint "In the Dev Shell image this is an image defect: do not install packages ad hoc into a running HAOS app or restart active workers."
  hint "Rebuild through the supported app build path, or use the disposable jLap build container (host:jlap-build, rootless podman with a scratch context)."
}

if ! command -v pkg-config >/dev/null 2>&1; then
  hint "Install pkg-config: Debian/Ubuntu 'sudo apt-get install pkg-config'; Fedora/RHEL 'sudo dnf install pkgconf-pkg-config'."
  container_hint
  fail 10 "pkg-config not found on PATH"
fi

if ! command -v cc >/dev/null 2>&1; then
  hint "Install a C toolchain: Debian/Ubuntu 'sudo apt-get install build-essential'; Fedora/RHEL 'sudo dnf groupinstall 'Development Tools''."
  container_hint
  fail 11 "C compiler 'cc' not found on PATH"
fi

if ! pkg_config_error="$(pkg-config --exists openssl 2>&1)"; then
  hint "Host: install the OpenSSL development package: Debian/Ubuntu 'sudo apt-get install libssl-dev'; Fedora/RHEL 'sudo dnf install openssl-devel'."
  hint "A runtime library such as /usr/lib/x86_64-linux-gnu/libssl.so.3 is not enough: pkg-config also needs openssl.pc and the headers."
  hint "Cross-target: run this preflight inside the target-architecture container, not on the build host."
  container_hint
  if [ -n "$pkg_config_error" ]; then
    hint "pkg-config said: $pkg_config_error"
  fi
  fail 12 "OpenSSL pkg-config metadata not found (openssl.pc)"
fi

openssl_version="$(pkg-config --modversion openssl 2>/dev/null)" \
  || fail 12 "could not read the OpenSSL version from pkg-config"
# shellcheck disable=SC2086  # pkg-config emits a whitespace-separated flag list
openssl_flags="$(pkg-config --cflags --libs openssl 2>/dev/null)" \
  || fail 12 "pkg-config --cflags --libs openssl failed"

workdir="$(mktemp -d "${TMPDIR:-/tmp}/openssl-preflight.XXXXXX")" \
  || fail 13 "could not create a temporary directory"
trap 'rm -rf "$workdir"' EXIT

cat > "$workdir/probe.c" <<'PROBE'
#include <openssl/ssl.h>
#include <openssl/opensslv.h>

int main(void) {
    return (int) (OpenSSL_version_num() == 0);
}
PROBE

# shellcheck disable=SC2086  # intentional flag splitting
if ! cc -x c "$workdir/probe.c" $openssl_flags -o "$workdir/probe" 2>"$workdir/cc.log"; then
  while IFS= read -r line; do
    printf '%s: cc: %s\n' "$PROG" "$line" >&2
  done < "$workdir/cc.log"
  hint "Headers or link libraries are missing/incomplete. On a host install libssl-dev (Debian/Ubuntu) or openssl-devel (Fedora/RHEL)."
  container_hint
  fail 13 "compile/link against OpenSSL failed"
fi

if ! "$workdir/probe"; then
  fail 14 "the OpenSSL probe compiled but failed to run"
fi

printf 'openssl %s\n' "$openssl_version"
printf 'PREFLIGHT_OK\n'
