#!/usr/bin/env python3
"""Prepare qBittorrent's WebUI as an internal-only HA ingress backend.

Runs as root after bootstrap and before qBittorrent starts, exclusively in the
unpublished SSO test image. Refuses unexpected/managed settings, keeps files
and existing password hashes intact, and never prints credentials.
"""
from pathlib import Path
import os
import stat

ROOT = Path(os.environ.get("MEDIA_STACK_DATA_DIR", "/data"))
CONFIG = ROOT / "qbittorrent/qBittorrent/config/qBittorrent.conf"
REPLACEMENTS = {
    "WebUI\\Address=0.0.0.0": "WebUI\\Address=127.0.0.1",
    "WebUI\\Port=8080": "WebUI\\Port=8081",
}


def configure(config: Path = CONFIG) -> None:
    if config.is_symlink() or not config.is_file():
        raise RuntimeError("Unsafe or absent qBittorrent config")
    original = config.read_text(encoding="utf-8")
    modified = original
    for before, after in REPLACEMENTS.items():
        if before in modified:
            modified = modified.replace(before, after, 1)
        elif after not in modified:
            # Report only the *allowlisted setting name*, never the
            # password hash or other persisted qBittorrent preferences.
            setting = before.split("=", 1)[0]
            raise RuntimeError(f"Unexpected native WebUI setting {setting}; refusing insecure SSO")
    # qBittorrent's LocalHostAuth flag is counterintuitive:
    # false *disables* the login requirement for loopback; true enables it.
    # Only safe because the WebUI binds 127.0.0.1, with nginx :8080 denying.
    if "WebUI\\LocalHostAuth=false" not in modified:
        raise RuntimeError("Internal-only WebUI must permit authenticated HA ingress bypass")
    if "WebUI\\CSRFProtection=true" not in modified:
        raise RuntimeError("qBittorrent CSRF protection must remain enabled")
    if "WebUI\\HostHeaderValidation=true" not in modified:
        raise RuntimeError("qBittorrent Host validation must remain enabled")
    if modified == original:
        return
    metadata = config.stat()
    replacement = config.with_name(config.name + ".sso-temp")
    if replacement.exists() or replacement.is_symlink():
        raise RuntimeError("Unexpected qBittorrent staging file")
    try:
        fd = os.open(replacement, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            output.write(modified)
        os.chown(replacement, metadata.st_uid, metadata.st_gid)
        os.chmod(replacement, stat.S_IMODE(metadata.st_mode))
        os.replace(replacement, config)
    finally:
        if replacement.exists():
            replacement.unlink()


if __name__ == "__main__":
    configure()
