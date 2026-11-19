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
    def ensure(name: str, expected: str, *, migrate: tuple[str, ...] = ()) -> None:
        nonlocal modified
        key = name + "="
        values = [line.split("=", 1)[1] for line in modified.splitlines()
                  if line.startswith(key)]
        if len(values) > 1:
            raise RuntimeError(f"Duplicate native WebUI setting {name}; refusing insecure SSO")
        if values:
            if values[0] == expected:
                return
            if values[0] not in migrate:
                raise RuntimeError(f"Unexpected native WebUI setting {name}; refusing insecure SSO")
            modified = modified.replace(key + values[0], key + expected, 1)
            return
        # qBittorrent may omit defaults while persisting QSettings on exit.
        # Never rely on native defaults for the internal HA-only listener;
        # explicitly restore the secure settings before relaunching.
        section = "[Preferences]\n"
        if modified.count(section) != 1:
            raise RuntimeError("Unexpected qBittorrent preferences section")
        modified = modified.replace(section, section + key + expected + "\n", 1)

    for before, after in REPLACEMENTS.items():
        name, default = before.split("=", 1)
        ensure(name, after.split("=", 1)[1], migrate=(default,))
    # qBittorrent's LocalHostAuth flag is counterintuitive: false bypasses
    # qBittorrent's native login *only on loopback*. The HA ingress proxy
    # still requires a verified Supervisor administrator and rejects peers.
    # Refuse explicit user changes to these security settings.
    ensure("WebUI\\LocalHostAuth", "false")
    ensure("WebUI\\CSRFProtection", "true")
    ensure("WebUI\\HostHeaderValidation", "true")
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
