#!/usr/bin/python3
"""Render a key-only, forced-command SSH configuration from HAOS options."""
import base64
import binascii
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

DATA = Path("/data")
RUN = Path("/run/nix-cache")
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
            lines.append(f'restrict,command="/usr/local/bin/cache-serve {role} {floor}" {key}')
    if not lines:
        raise ValueError("Configure at least one authorized public key")
    return "\n".join(lines) + "\n"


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
    authorized = render(json.loads((DATA / "options.json").read_text()))
    RUN.mkdir(mode=0o755, exist_ok=True)
    RUN.chmod(0o755)
    store = DATA / "cache"
    store.mkdir(mode=0o700, exist_ok=True)
    if store.is_symlink() or not store.is_dir():
        raise ValueError("Invalid persistent store directory")
    os.chown(store, UID, UID)
    store.chmod(0o700)
    key = DATA / "ssh_host_ed25519_key"
    if not key.exists():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    if key.is_symlink():
        raise ValueError("Invalid SSH host key")
    key.chmod(0o600)
    (RUN / "authorized_keys").write_text(authorized)
    # sshd opens the authorized_keys as the target user.
    (RUN / "authorized_keys").chmod(0o644)
    (RUN / "sshd_config").write_text(SSHD_CONFIG)
    subprocess.run(["/usr/sbin/sshd", "-t", "-f", str(RUN / "sshd_config")], check=True)
    subprocess.run(["ssh-keygen", "-lf", str(key) + ".pub"], check=True)
    os.execv("/usr/sbin/sshd", ["/usr/sbin/sshd", "-D", "-e", "-f", str(RUN / "sshd_config")])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Nix cache startup refused: {exc}", file=sys.stderr)
        sys.exit(1)
