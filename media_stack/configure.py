#!/usr/bin/env python3
"""One-shot, safe-by-default startup provisioning for a combined HAOS app.

Reads Supervisor's /data/options.json. Waiting for APIs and applying changes
never blocks the media processes; only new, named integrations are created.
The read-only status file contains no credentials or host-specific information.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

DATA = Path(os.environ.get("MEDIA_STACK_DATA_DIR", "/data"))
OPTIONS = DATA / "options.json"
STATUS = DATA / "status" / "provisioning.json"
SERVICES = (
    ("sonarr", 8989, "/api/v3/system/status"),
    ("radarr", 7878, "/api/v3/system/status"),
    ("prowlarr", 9696, "/api/v1/system/status"),
    ("jellyfin", 8096, "/System/Info/Public"),
    ("seerr", 5055, "/api/v1/settings/public"),
)
TIMEOUT_SECONDS = 240


def enabled() -> bool:
    env = os.environ.get("MEDIA_STACK_AUTO_CONFIGURE")
    if env is not None:
        if env.lower() not in ("true", "false"):
            raise ValueError("MEDIA_STACK_AUTO_CONFIGURE must be true or false")
        return env.lower() == "true"
    if not OPTIONS.exists():
        return False  # ordinary Docker use requires explicit opt-in
    data = json.loads(OPTIONS.read_text(encoding="utf-8"))
    choice = data.get("auto_configure", False)
    if type(choice) is not bool:
        raise ValueError("Supervisor option auto_configure must be boolean")
    return choice


def status(state: str) -> None:
    if state not in ("disabled", "waiting", "applying", "complete", "failed"):
        raise ValueError("Unknown status")
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    if STATUS.parent.is_symlink() or STATUS.is_symlink():
        raise ValueError("Refusing symlinked status path")
    tmp = STATUS.with_name("provisioning." + str(os.getpid()) + ".tmp")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(tmp, flags, 0o644)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({"status": state}, out)
            out.write("\n")
        os.replace(tmp, STATUS)
    finally:
        if tmp.exists():
            tmp.unlink()


def api_ready(name: str, port: int, path: str) -> bool:
    url = f"http://127.0.0.1:{port}{path}"
    headers = {}
    if name in ("sonarr", "radarr", "prowlarr"):
        secret = DATA / "internal" / (name + ".key")
        headers["X-Api-Key"] = secret.read_text(encoding="ascii").strip()
    try:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=3) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


def services_ready() -> bool:
    # The app's main processes are started by runit first.
    if not all(api_ready(*service) for service in SERVICES):
        return False
    try:
        with socket.create_connection(("127.0.0.1", 8080), timeout=3):
            return True
    except OSError:
        return False


def main() -> int:
    try:
        should_apply = enabled()
        if not should_apply:
            status("disabled")
            print("Media provisioning disabled by Supervisor option", flush=True)
            return 0

        status("waiting")
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            if services_ready():
                break
            time.sleep(2)
        else:
            raise TimeoutError("Media API readiness timeout; no configuration applied")

        status("applying")
        print("Media services ready; applying additive first-run connections", flush=True)
        env = {**os.environ, "MEDIA_WIRING_APPLY": "true"}
        result = subprocess.run(["/bin/haos-wire", "--apply"], env=env, timeout=360, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"Provisioning adapter exited with status {result.returncode}")
        status("complete")
        print("Media provisioning complete", flush=True)
        return 0
    except (OSError, ValueError, TimeoutError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"Media provisioning failed: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        status("failed")
        return 1
    except subprocess.TimeoutExpired:
        print("Media provisioning failed: adapter timeout", file=sys.stderr, flush=True)
        status("failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
