#!/usr/bin/env python3
"""One-time, non-destructive state provisioning for a combined media stack.

Credentials live only under /data/internal. Nothing secret is evaluated by Nix,
baked into the OCI archive, or sent to GitHub Actions as a build argument.
"""
import base64
import json
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat


DATA_ROOT = Path(os.environ.get("MEDIA_STACK_DATA_DIR", "/data"))
MEDIA_ROOT = Path(os.environ.get("MEDIA_STACK_MEDIA_ROOT", "/media/media-stack"))
INTERNAL = DATA_ROOT / "internal"
GROUP = 2100
USERS = {
    "sonarr": 2101,
    "radarr": 2102,
    "prowlarr": 2103,
    "qbittorrent": 2104,
    "jellyfin": 2105,
    "seerr": 2106,
}


def require_mounted_media(root: Path, mountinfo: Path = Path("/proc/self/mountinfo")) -> None:
    """Refuse transient container storage if Supervisor's media bind is absent.

    HAOS mounts the media share at /media; disposable CI mounts the app folder
    directly at /media/media-stack. A root overlay mount is NOT sufficient.
    Explicit alternate paths outside /media are for local bootstrap tests.
    """
    media = Path("/media")
    if not root.is_absolute():
        raise RuntimeError("Media root must be an absolute path")
    if not root.is_relative_to(media):
        return
    try:
        mounts = []
        for record in mountinfo.read_text(encoding="utf-8").splitlines():
            fields = record.split(" - ", 1)[0].split()
            if len(fields) >= 5:
                point = fields[4]
                # Linux mountinfo encodes spaces, tabs and backslashes.
                for escaped, raw in ((r"\040", " "), (r"\011", "\t"), (r"\134", chr(92))):
                    point = point.replace(escaped, raw)
                mounts.append(Path(point))
    except OSError as error:
        raise RuntimeError("Cannot confirm persistent media mount") from error
    if not any(point == media or point.is_relative_to(media)
               for point in mounts if point == root or point in root.parents):
        raise RuntimeError(
            f"Persistent media volume must be mounted at /media or within {root}; "
            "refusing to write to ephemeral container storage"
        )


def migrate_legacy_media_parent(
    root: Path, *, legacy_uid: int = 0, legacy_gid: int = 0, media_gid: int = GROUP
) -> bool:
    """Repair exactly the directory layout created by versions through 0.1.1.

    Those images created the three media children with group 2100 but created
    the *parent* implicitly under umask 0027: root:root/0750. The six
    non-root services cannot traverse that parent. Restrict the migration to
    this distinctive layout rather than changing user-managed media folders.
    No contents or child directory permissions are modified.
    """
    if root.is_symlink() or not root.is_dir():
        return False
    parent = root.stat()
    if (parent.st_uid, parent.st_gid, stat.S_IMODE(parent.st_mode)) != (
        legacy_uid, legacy_gid, 0o750
    ):
        return False
    for name in ("downloads", "movies", "tv"):
        child = root / name
        if child.is_symlink() or not child.is_dir():
            return False
        info = child.stat()
        if (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) != (
            legacy_uid, media_gid, 0o2775
        ):
            return False
    if os.geteuid() != 0:
        raise RuntimeError("Root privileges required to migrate legacy media directory")
    os.chown(root, 0, GROUP)
    os.chmod(root, 0o2775)
    print("Migrated legacy Media Stack parent permissions to root:media/2775.")
    return True


def mkdir(path: Path, mode: int, uid: int | None = None, *, preserve_existing: bool = False) -> None:
    if any(parent.is_symlink() for parent in (path, *path.parents)):
        raise RuntimeError(f"Unsafe directory symlink: {path}")
    existed = path.exists()
    path.mkdir(parents=True, exist_ok=True)
    # Existing media folders belong to their owners; do not silently chmod
    # or chown them just because the app is being installed or updated.
    if preserve_existing and existed:
        return
    if os.geteuid() == 0 and uid is not None:
        os.chown(path, uid, GROUP)
    # Even when tested without root, created credential directories must be private.
    os.chmod(path, mode)


def secret(path: Path, length: int = 32) -> str:
    if path.is_symlink():
        raise RuntimeError(f"Refusing to follow credential symlink: {path}")
    if path.exists():
        data = path.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{" + str(length * 2) + r"}", data):
            raise RuntimeError(f"Unexpected credential format in {path}; refusing to overwrite")
        return data

    new = secrets.token_hex(length)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags, 0o600), "w", encoding="ascii") as output:
        output.write(new + "\n")
    return new


def write_once(path: Path, content: str, uid: int, mode: int = 0o600) -> None:
    if path.is_symlink():
        raise RuntimeError(f"Refusing to follow configuration symlink: {path}")
    if path.exists():
        # Existing user-customized application config takes precedence.
        return
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags, mode), "w", encoding="utf-8") as output:
        output.write(content)
    if os.geteuid() == 0:
        os.chown(path, uid, GROUP)


def protect_supervisor_options() -> None:
    """Don't expose a configured admin password to non-root services.

    Supervisor rewrites options.json before each start, potentially resetting
    its mode. The dashboard needs world-readable /data/status, not options.
    """
    options = DATA_ROOT / "options.json"
    if options.is_symlink():
        raise RuntimeError("Refusing symlinked Supervisor options file")
    if options.exists():
        if not options.is_file():
            raise RuntimeError("Supervisor options path is not a regular file")
        options.chmod(0o600)


def configured_admin_password() -> str | None:
    """Supervisor password option, or disposable-Docker test override."""
    options = DATA_ROOT / "options.json"
    if options.exists():
        settings = json.loads(options.read_text(encoding="utf-8"))
        value = settings.get("admin_password")
    else:
        value = os.environ.get("MEDIA_STACK_ADMIN_PASSWORD")
    if value is None:
        return None
    if not isinstance(value, str) or not (16 <= len(value) <= 512):
        raise ValueError("admin_password must contain 16-512 characters")
    if value != value.strip() or any(c in value for c in ("\n", "\r", "\x00")):
        raise ValueError("admin_password cannot contain control characters or outer whitespace")
    return value


def password_secret(path: Path, chosen: str | None = None) -> str:
    """Persist a password exactly once; never rotate established credentials."""
    if path.is_symlink():
        raise RuntimeError(f"Refusing to follow password symlink: {path}")
    if path.exists():
        data = path.read_text(encoding="utf-8").rstrip("\n")
        if not data or len(data) > 512 or "\n" in data or "\r" in data:
            raise RuntimeError(f"Invalid existing password format in {path}")
        return data
    new = chosen if chosen is not None else secrets.token_hex(32)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags, 0o600), "w", encoding="utf-8") as out:
        out.write(new + "\n")
    return new


def qbittorrent_password_hash(password: str) -> str:
    """qBittorrent's PBKDF2-SHA512 WebUI credential representation."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha512", password.encode("utf-8"), salt, 100_000)
    return "@ByteArray(" + base64.b64encode(salt).decode() + ":" + base64.b64encode(digest).decode() + ")"


def main() -> None:
    require_mounted_media(MEDIA_ROOT)
    mkdir(DATA_ROOT, 0o755)
    protect_supervisor_options()
    mkdir(INTERNAL, 0o700)
    # Sanitized health/queue snapshots are intentionally shared with the
    # non-root ingress user; private credentials remain in INTERNAL (0700).
    mkdir(DATA_ROOT / "status", 0o755)
    # Per-service config databases and password hashes are private to their
    # owning UID. The shared media group is only for /media, not /data.
    # In particular, the ingress dashboard must not traverse an arr app's
    # config directory and read its persisted API key.
    for name, uid in USERS.items():
        mkdir(DATA_ROOT / name, 0o700, uid)
    # Create the shared parent explicitly: mkdir(parents=True) would otherwise
    # leave it root:root with a restrictive umask, blocking non-root services.
    mkdir(MEDIA_ROOT, 0o2775, 0 if os.geteuid() == 0 else None,
          preserve_existing=True)
    migrate_legacy_media_parent(MEDIA_ROOT)
    for item in ("downloads", "movies", "tv"):
        mkdir(MEDIA_ROOT / item, 0o2775, 0 if os.geteuid() == 0 else None,
              preserve_existing=True)

    for name in ("sonarr", "radarr", "prowlarr"):
        secret(INTERNAL / f"{name}.key")

    # One masked Supervisor option initializes all UI accounts; each app
    # retains its own identity and credentials after first run.
    supplied_password = configured_admin_password()
    password_secret(INTERNAL / "jellyfin.admin-password", supplied_password)
    password_secret(INTERNAL / "arr.admin-password", supplied_password)
    qb_password = password_secret(INTERNAL / "qbittorrent.password", supplied_password)
    qb_dir = DATA_ROOT / "qbittorrent" / "qBittorrent" / "config"
    mkdir(DATA_ROOT / "qbittorrent" / "qBittorrent", 0o700, USERS["qbittorrent"])
    mkdir(qb_dir, 0o700, USERS["qbittorrent"])
    qb_config = qb_dir / "qBittorrent.conf"
    write_once(
        qb_config,
        "[LegalNotice]\nAccepted=true\n\n"
        "[Preferences]\n"
        "WebUI\\Username=admin\n"
        f'WebUI\\Password_PBKDF2="{qbittorrent_password_hash(qb_password)}"\n'
        "WebUI\\Address=0.0.0.0\n"
        "WebUI\\Port=8080\n"
        "WebUI\\CSRFProtection=true\n"
        "WebUI\\HostHeaderValidation=true\n"
        # Do not bypass the WebUI credentials even for loopback clients.
        "WebUI\\LocalHostAuth=false\n"
        f"Downloads\\SavePath={MEDIA_ROOT}/downloads/\n",
        uid=USERS["qbittorrent"],
    )

    print("Provisioned persistent data directories and existing/new internal credentials (no secrets logged).")


if __name__ == "__main__":
    main()
