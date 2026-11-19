#!/usr/bin/env python3
"""Prepare qBittorrent's WebUI as an internal-only HA ingress backend.

Runs as root after bootstrap and before qBittorrent starts, only in the SSO
preview. Qt/QSettings may omit defaults or normalize the WebUI bind address
when qBittorrent saves its config on shutdown, so reassert the *same* secure
binding every boot. Unknown/duplicate values fail closed. Credentials and
unrelated preferences are never rewritten or logged.
"""
from pathlib import Path
import os
import stat

ROOT = Path(os.environ.get("MEDIA_STACK_DATA_DIR", "/data"))
CONFIG = ROOT / "qbittorrent/qBittorrent/config/qBittorrent.conf"
MARKER = ROOT / "internal/qbittorrent.sso-managed"
PREFS = "[Preferences]"
# Explicitly support qBittorrent's documented '*' wildcard and default
# elision, but NEVER leave a wildcard binding in the persisted config.
SETTINGS = {
    r"WebUI\Address": ("127.0.0.1", {"127.0.0.1", "0.0.0.0", "*"}),
    r"WebUI\Port": ("8081", {"8080", "8081"}),
    r"WebUI\LocalHostAuth": ("false", {"false"}),
    r"WebUI\CSRFProtection": ("true", {"true"}),
    r"WebUI\HostHeaderValidation": ("true", {"true"}),
}


def _check_marker(marker: Path) -> bool:
    if marker.is_symlink():
        raise RuntimeError("Unsafe qBittorrent SSO marker")
    if not marker.exists():
        return False
    if not marker.is_file() or (stat.S_IMODE(marker.stat().st_mode) & 0o077):
        raise RuntimeError("Unsafe qBittorrent SSO marker permissions")
    if marker.read_bytes() != b"v1\n":
        raise RuntimeError("Unexpected qBittorrent SSO marker")
    return True


def _write_marker(marker: Path) -> None:
    if marker.parent.is_symlink() or not marker.parent.is_dir() or (stat.S_IMODE(marker.parent.stat().st_mode) & 0o077):
        raise RuntimeError("Unsafe internal credential directory")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    with os.fdopen(os.open(marker, flags, 0o600), "wb") as output:
        output.write(b"v1\n")


def configure(config: Path = CONFIG, *, marker: Path = MARKER) -> None:
    if config.is_symlink() or not config.is_file():
        raise RuntimeError("Unsafe or absent qBittorrent config")
    managed = _check_marker(marker)
    original = config.read_text(encoding="utf-8")
    lines = original.splitlines(keepends=True)
    sections = [index for index, line in enumerate(lines) if line.strip() == PREFS]
    if len(sections) != 1:
        raise RuntimeError("Missing or duplicate qBittorrent Preferences section")
    first = sections[0] + 1
    end = next((i for i in range(first, len(lines)) if lines[i].lstrip().startswith('[')), len(lines))
    keys = {}
    for index in range(first, end):
        line = lines[index].rstrip('\r\n')
        if '=' not in line or line.lstrip().startswith(('#', ';')):
            continue
        key, value = line.split('=', 1)
        if key not in SETTINGS:
            continue
        if key in keys:
            raise RuntimeError("Duplicate security-sensitive qBittorrent WebUI option")
        desired, allowed = SETTINGS[key]
        if value not in allowed:
            # Names only, never expose user-supplied config values or hashes.
            raise RuntimeError("Unexpected qBittorrent WebUI setting: " + key)
        keys[key] = index
        lines[index] = key + '=' + desired + ('\r\n' if lines[index].endswith('\r\n') else '\n')
    missing = [key for key in SETTINGS if key not in keys]
    if missing and not managed:
        raise RuntimeError("Unexpected native WebUI configuration; refusing insecure SSO (missing " + ', '.join(missing) + ')')
    # An already-managed qBittorrent may have omitted a value equal to its
    # default during shutdown. Reassert it before starting the service.
    for key in reversed(missing):
        lines.insert(end, key + '=' + SETTINGS[key][0] + '\n')
    modified = ''.join(lines)
    if modified != original:
        metadata = config.stat()
        replacement = config.with_name(config.name + ".sso-temp")
        if replacement.exists() or replacement.is_symlink():
            raise RuntimeError("Unexpected qBittorrent staging file")
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(replacement, flags, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                output.write(modified)
            os.chown(replacement, metadata.st_uid, metadata.st_gid)
            os.chmod(replacement, stat.S_IMODE(metadata.st_mode))
            os.replace(replacement, config)
        finally:
            if replacement.exists():
                replacement.unlink()
    if not managed:
        _write_marker(marker)


if __name__ == "__main__":
    configure()
