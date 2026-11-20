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


def sso_prototype() -> bool:
    return os.environ.get("MEDIA_STACK_SSO_PROTOTYPE") == "true"


def readiness_services():
    # Seerr's original host port returns 403 in the isolated SSO image;
    # its real API now binds only to container loopback on port 5056.
    if sso_prototype():
        return tuple((name, 5056 if name == "seerr" else port, path)
                     for name, port, path in SERVICES)
    return SERVICES


def audiobooks_enabled() -> bool:
    """Never enable new media paths without an explicit, boolean Supervisor opt-in."""
    if not sso_prototype():
        return False
    if not OPTIONS.exists():
        return False
    if OPTIONS.is_symlink() or not OPTIONS.is_file():
        raise ValueError("Unsafe Supervisor options path")
    option = json.loads(OPTIONS.read_text(encoding="utf-8")).get("audiobooks", False)
    if type(option) is not bool:
        raise ValueError("audiobooks option must be boolean")
    return option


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
    # Status is a fixed whitelist, never credentials; non-root dashboard
    # needs read access even when the parent uses a restrictive umask.
    os.fchmod(fd, 0o644)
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
    if not all(api_ready(*service) for service in readiness_services()):
        return False
    try:
        with socket.create_connection(("127.0.0.1", 8081 if sso_prototype() else 8080), timeout=3):
            return True
    except OSError:
        return False


def ensure_arr_web_login(name: str, port: int, api_version: str, password: str) -> str:
    """Create the first Forms admin account without replacing existing users.

    Sonarr/Radarr/Prowlarr expose a standard host-config API. Only initialize
    when both username and stored password are absent; do not reset accounts.
    Never print or persist the API response, which may contain password hashes.
    """
    key = (DATA / "internal" / (name + ".key")).read_text(encoding="ascii").strip()
    url = f"http://127.0.0.1:{port}/api/{api_version}/config/host"

    def request(method: str, payload=None):
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url, data=body, method=method,
            headers={"X-Api-Key": key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return resp.read()
        except urllib.error.HTTPError as err:
            raise RuntimeError(f"{name} host-config {method} returned HTTP {err.code}") from None

    config = json.loads(request("GET"))
    if config.get("username") or config.get("password"):
        return "existing account preserved"

    # Preserve all other host settings. The forms password is passed only to
    # the service over the shared loopback network and not written to logs.
    config.update({
        "username": "admin",
        "password": password,
        "passwordConfirmation": password,
        "authenticationMethod": "forms",
        "authenticationRequired": "enabled",
    })
    request("PUT", config)
    return "admin account initialized"


def initialize_web_logins() -> None:
    password_file = DATA / "internal" / "arr.admin-password"
    password = password_file.read_text(encoding="utf-8").rstrip("\n")
    if len(password) < 16:
        raise RuntimeError("Runtime admin password is missing or invalid")
    for name, port, api in (
        ("sonarr", 8989, "v3"),
        ("radarr", 7878, "v3"),
        ("prowlarr", 9696, "v1"),
    ):
        result = ensure_arr_web_login(name, port, api, password)
        print(f"{name} web UI: {result}", flush=True)



def ensure_bootstrap_helper(command: str, label: str, *, attempts: int = 5,
                            args: tuple[str, ...] = ()) -> None:
    """Retry idempotent local bootstrap when APIs first become responsive.

    Jellyfin may answer /System/Info/Public before authenticated endpoints
    are ready (503 during its migration/startup phase). A helper returns a
    nonzero status without publishing secrets; retry only a bounded number
    of times and leave its existing fail-closed validation unchanged.
    """
    for attempt in range(1, attempts + 1):
        result = subprocess.run([command, *args], timeout=45, check=False)
        if result.returncode == 0:
            return
        if attempt == attempts:
            raise RuntimeError(f"{label} failed after {attempts} attempts")
        print(f"{label} unavailable during startup; retrying ({attempt}/{attempts})",
              file=sys.stderr, flush=True)
        time.sleep(min(2 * attempt, 8))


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
        # The prototype's *arr UIs use externally authenticated loopback
        # services. Converting them back to Forms would bypass HA SSO.
        if not sso_prototype():
            initialize_web_logins()
        else:
            # Native TV/mobile Quick Connect must never provision an admin
            # profile. This idempotent step creates a dedicated playback user.
            ensure_bootstrap_helper("/bin/media-stack-jellyfin-viewer",
                                    "Jellyfin playback user provisioning")
            # Obtain Seerr's global key only through its authenticated settings
            # API, never by scraping or serving its internal settings files.
            ensure_bootstrap_helper("/bin/media-stack-seerr-key", "Seerr API key provisioning")
            # No JE browser scripts: this is an authenticated, server-only
            # Seerr adapter. Read both credentials from root-private files;
            # never persist or print the transient Jellyfin admin token.
            plugins = json.loads((DATA / 'options.json').read_text()).get('plugins', [])
            # Explicit per-library policies only; no broad subtitle/segment
            # scan or metadata refresh on a freshly adopted library.
            options = json.loads((DATA / 'options.json').read_text())
            if any(options.get(key) for key in (
                    'subtitle_libraries', 'intro_libraries',
                    'metadata_collections_libraries', 'opensubtitles_username')):
                ensure_bootstrap_helper('/bin/media-stack-subtitle-onboarding',
                                        'Opt-in subtitle/intro metadata onboarding', attempts=3, args=('--apply',))
            if 'jellyfin-enhanced' in plugins:
                ensure_bootstrap_helper("/bin/media-stack-je-configure",
                                        "Jellyfin Enhanced server-only Seerr configuration")
                # Verify that saving the administrative Seerr key preserved
                # Jellyfin-only XML ownership and preboot safety flags.
                result = subprocess.run([
                    "/bin/media-stack-je-preboot", "/data/jellyfin/plugins/configurations",
                    "--apply-preview", "--verify",
                    "--owner-uid", "2105", "--owner-gid", "2100"],
                    timeout=20, check=False)
                if result.returncode:
                    raise RuntimeError("Jellyfin Enhanced secret/configuration seal failed")
            # BookPlayer uses a native Jellyfin Books library, not a separate
            # service. Create it only on explicit Supervisor opt-in.
            if audiobooks_enabled():
                ensure_bootstrap_helper("/bin/media-stack-jellyfin-books",
                                        "Jellyfin Books library provisioning")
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
