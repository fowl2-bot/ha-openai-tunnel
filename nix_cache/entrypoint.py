#!/usr/bin/python3
"""Render a key-only, forced-command SSH configuration from HAOS options."""
import base64
import binascii
import json
import os
from pathlib import Path
import re
import struct
import stat
import subprocess
import sys

DATA = Path("/data")
RUN = Path("/run/nix-cache")
MEDIA = Path("/cache-media")
HDD = MEDIA / "dawnha_storage"
STORE = HDD / "@nix-cache"
UID = 10001
KEY = re.compile(r"ssh-ed25519 ([A-Za-z0-9+/]+={0,2})(?: [^\r\n]*)?")


def canonical_key(value):
    if not isinstance(value, str) or not (m := KEY.fullmatch(value)):
        raise ValueError("Only plain ssh-ed25519 public keys are accepted")
    try:
        blob = base64.b64decode(m[1], validate=True)
    except binascii.Error as exc:
        raise ValueError("Invalid public key encoding") from exc
    expected = struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32)
    if len(blob) != len(expected) + 32 or not blob.startswith(expected):
        raise ValueError("Invalid Ed25519 public key")
    return "ssh-ed25519 " + base64.b64encode(blob).decode()


def render(options):
    floor = options.get("min_free_gib", 15)
    if type(floor) is not int or not 5 <= floor <= 100:
        raise ValueError("min_free_gib must be between 5 and 100")
    mode = "external" if options.get("require_external_store", True) is True else "test"
    seen, lines = set(), []
    for role, field in (("read", "read_keys"), ("publish", "publisher_keys")):
        keys = options.get(field, [])
        if not isinstance(keys, list):
            raise ValueError("Keys must be lists")
        for raw in keys:
            key = canonical_key(raw)
            if key in seen:
                raise ValueError("Duplicate SSH key across roles")
            seen.add(key)
            lines.append(f'restrict,command="/usr/local/bin/cache-serve {role} {floor} {mode}" {key}')
    if not lines:
        raise ValueError("Configure at least one authorized public key")
    return "\n".join(lines) + "\n"

def mount_records(mountinfo):
    for line in mountinfo.splitlines():
        before, sep, after = line.partition(" - ")
        if not sep:
            continue
        fields, tail = before.split(), after.split()
        if len(fields) >= 6 and len(tail) >= 3:
            yield (fields[4], fields[2], fields[3], set(fields[5].split(",")),
                   tail[0], tail[1])


def one_mount(records, path, ignore_autofs=False):
    matches = [r for r in records if r[0] == str(path)
               and not (ignore_autofs and r[4] == "autofs")]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one mount at {path}")
    return matches[0]


def verify_external_store(mountinfo, data, media=MEDIA):
    hdd = media / "dawnha_storage"
    store = hdd / "@nix-cache"
    records = list(mount_records(mountinfo))
    _, data_dev, _, _, _, data_source = one_mount(records, data)
    one_mount(records, media)
    _, dev, root, flags, fs, source = one_mount(records, hdd, ignore_autofs=True)
    if (fs != "btrfs" or root != "/" or "rw" not in flags
            or dev == data_dev or source == data_source):
        raise ValueError("Cache requires separately mounted writable Btrfs HDD")
    # Reject redirects/nested mounts. Btrfs subvolume roots use inode 256;
    # subvolumes can have a different anonymous st_dev from their parent.
    if any(r[0] == str(store) or r[0].startswith(str(store) + "/") for r in records):
        raise ValueError("Unexpected mount inside cache subvolume")
    for parent in (media, hdd):
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
                or stat.S_IMODE(info.st_mode) & 0o022):
            raise ValueError("Cache parents must be real root-owned non-writable directories")
    info = store.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_ino != 256
            or info.st_uid != UID or info.st_gid != UID
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("Provision @nix-cache as a real Btrfs subvolume, UID/GID 10001, mode 0700")
    return store


def verify_profile(label):
    if not re.fullmatch(r"(?:[A-Za-z0-9]+_)?nix_cache \(enforce\)", label.strip()):
        raise ValueError("Nix cache requires its own enforcing AppArmor profile")


def prepare_store(options, data=DATA, mountinfo=None, media=MEDIA, profile=None):
    required = options.get("require_external_store", True)
    if type(required) is not bool:
        raise ValueError("require_external_store must be boolean")
    if mountinfo is None:
        mountinfo = Path("/proc/self/mountinfo").read_text()
    if required:
        if profile is None:
            profile = Path("/proc/self/attr/current").read_text()
        verify_profile(profile)
        return verify_external_store(mountinfo, data, media)
    # Test-only escape hatch: never allow an SSD fallback in a mapped app.
    # Not exposed in Supervisor's options schema.
    if media.exists() or media.is_symlink() or any(
            r[0] == str(media) or r[0].startswith(str(media) + "/")
            for r in mount_records(mountinfo)):
        raise ValueError("Private test store forbidden with mapped media")
    store = data / "cache"
    store.mkdir(mode=0o700, exist_ok=True)
    info = store.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("Invalid persistent store directory")
    os.chown(store, UID, UID)
    store.chmod(0o700)
    return store


def allow_store_traversal(data):
    # sshd's non-root forced command must traverse the app's private
    # data mount to reach its UID-owned store. Do not grant directory
    # listing/read/write access or relax any private key permissions.
    info = data.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0:
        raise ValueError("App data directory must be a real root-owned directory")
    mode = stat.S_IMODE(info.st_mode)
    if not mode & stat.S_IXOTH:
        data.chmod(mode | stat.S_IXOTH)


SSHD_CONFIG = """Port 2222
ListenAddress 0.0.0.0
HostKey /data/ssh_host_ed25519_key
PidFile /run/nix-cache/sshd.pid
AuthorizedKeysFile /run/nix-cache/authorized_keys
AuthenticationMethods publickey
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitEmptyPasswords no
PermitRootLogin no
UsePAM no
AllowUsers nixcache
DisableForwarding yes
PermitTTY no
PermitUserRC no
PermitUserEnvironment no
StrictModes yes
LogLevel VERBOSE
MaxSessions 1
LoginGraceTime 30
"""


def main():
    os.umask(0o077)
    options = json.loads((DATA / "options.json").read_text())
    authorized = render(options)
    prepare_store(options)
    RUN.mkdir(mode=0o755, exist_ok=True)
    RUN.chmod(0o755)
    key = DATA / "ssh_host_ed25519_key"
    if not key.exists():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    if key.is_symlink():
        raise ValueError("Invalid SSH host key")
    key.chmod(0o600)
    allow_store_traversal(DATA)
    (RUN / "authorized_keys").write_text(authorized)
    # sshd opens the authorized_keys as the target user.
    (RUN / "authorized_keys").chmod(0o644)
    (RUN / "sshd_config").write_text(SSHD_CONFIG)
    subprocess.run(["/usr/sbin/sshd", "-t", "-f", str(RUN / "sshd_config")], check=True)
    subprocess.run(["ssh-keygen", "-lf", str(key) + ".pub"], check=True)
    os.execv("/usr/sbin/sshd", ["/usr/sbin/sshd", "-D", "-e", "-f", str(RUN / "sshd_config")])


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--check-store"]:
            prepare_store({})
        elif not sys.argv[1:]:
            main()
        else:
            raise ValueError("Unknown command")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Nix cache startup refused: {exc}", file=sys.stderr)
        sys.exit(1)
