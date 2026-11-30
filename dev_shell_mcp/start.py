#!/usr/bin/env python3
"""Launch the shell and tunnel, optionally supervising T3 independently."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

import backup_hook

OPTIONS_FILE = Path("/data/options.json")
DATA_DIR = Path("/data")
PORT = 8098
T3_PORT = 3773
T3_BIN = "/data/home/.local/bin/t3"
T3_RETRY_SECONDS = 15
STOP = False


def log(message: str) -> None:
    print(f"dev-shell: {message}", flush=True)


def read_options() -> dict[str, str]:
    if OPTIONS_FILE.exists():
        # HAOS: Supervisor owns the configured credentials.
        try:
            content = json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"cannot load Supervisor options: {exc}") from exc
        source = "Home Assistant app Configuration tab"
    else:
        # Portable OCI image (wslc / Docker): credentials are supplied with
        # --env-file, not committed into the image or persisted in /data.
        content = dict(os.environ)
        source = "container environment"
    if not isinstance(content, dict):
        raise RuntimeError("configuration must be a JSON object")
    options = {}
    for key in ("CONTROL_PLANE_TUNNEL_ID", "CONTROL_PLANE_API_KEY"):
        value = content.get(key)
        if not isinstance(value, str) or not value.strip():
            raise RuntimeError(f"configure {key} in {source}")
        options[key] = value.strip()
    options["LOG_LEVEL"] = str(content.get("LOG_LEVEL", "info"))
    options["LOG_FORMAT"] = str(content.get("LOG_FORMAT", "struct-text"))
    for key in ("T3_AUTOSTART", "T3_NETWORK"):
        value = content.get(key, False)
        if isinstance(value, bool):
            options[key] = str(value).lower()
        elif isinstance(value, str) and value.lower() in ("true", "false"):
            options[key] = value.lower()
        else:
            raise RuntimeError(f"{key} must be true or false")
    if options["T3_NETWORK"] == "true" and options["T3_AUTOSTART"] != "true":
        raise RuntimeError("T3_NETWORK requires T3_AUTOSTART")
    return options


def setup_folders() -> None:
    # HAOS preserves /data when this app is upgraded or restarted.
    DATA_DIR.chmod(0o755)
    for relative, mode in (
        ("home", 0o700),
        ("home/.config", 0o700),
        ("home/.cache", 0o700),
        ("workspace", 0o750),
        ("audit", 0o700),
    ):
        path = DATA_DIR / relative
        path.mkdir(parents=True, exist_ok=True)
        os.chown(path, 10001, 10001)
        path.chmod(mode)
    # Keep the tunnel's own state separate from model-visible workspace/config.
    tunnel_home = DATA_DIR / "tunnel-home"
    tunnel_home.mkdir(parents=True, exist_ok=True)
    os.chown(tunnel_home, 10002, 10002)
    tunnel_home.chmod(0o700)
    # Only root's launcher should ever read Supervisor-managed tunnel secrets.
    if OPTIONS_FILE.exists():
        OPTIONS_FILE.chmod(0o600)


def environments(options: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    base = {key: value for key, value in os.environ.items() if key not in {
        "SUPERVISOR_TOKEN", "HASSIO_TOKEN", "GH_TOKEN", "GITHUB_TOKEN",
        "CONTROL_PLANE_API_KEY", "CONTROL_PLANE_TUNNEL_ID",
    }}
    local_bin = "/data/home/.local/bin"
    path = base.get("PATH", "")
    path_parts = [p for p in path.split(":") if p != local_bin] if path else []
    shell = {**base,
        "PATH": ":".join([local_bin, *path_parts]),
        "HOME": "/data/home",
        "USER": "devshell",
        "LOGNAME": "devshell",
        "XDG_CONFIG_HOME": "/data/home/.config",
        "XDG_CACHE_HOME": "/data/home/.cache",
        "RELAY_SHELL_TRANSPORT": "http",
        "RELAY_SHELL_HTTP_HOST": "127.0.0.1",
        "RELAY_SHELL_HTTP_PORT": str(PORT),
        "RELAY_SHELL_AUTH_ENABLED": "false",
        "RELAY_SHELL_POLICY_MODE": "open",
        "RELAY_SHELL_AUDIT_PATH": "/data/audit/relay-shell.jsonl",
        "RELAY_SHELL_AUDIT_INTENT": "true",
        "RELAY_SHELL_SSH_KNOWN_HOSTS": "strict",
        "RELAY_SHELL_SSH_ALLOW_WEAKER_KNOWN_HOSTS": "false",
    }
    tunnel = {**base,
        "HOME": "/data/tunnel-home",
        "XDG_CONFIG_HOME": "/data/tunnel-home/.config",
        "CONTROL_PLANE_TUNNEL_ID": options["CONTROL_PLANE_TUNNEL_ID"],
        "CONTROL_PLANE_API_KEY": options["CONTROL_PLANE_API_KEY"],
        "MCP_SERVER_URL": f"http://127.0.0.1:{PORT}/mcp",
        "MCP_OAUTH_DISCOVERY": "disabled",
        "HEALTH_LISTEN_ADDR": "127.0.0.1:8080",
        "ALLOW_REMOTE_UI": "false",
        "LOG_LEVEL": options["LOG_LEVEL"],
        "LOG_FORMAT": options["LOG_FORMAT"],
    }
    return shell, tunnel


def is_listening() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.25):
            return True
    except OSError:
        return False


def terminate(children: list[subprocess.Popen[bytes]]) -> None:
    for process in children:
        if process.poll() is None:
            process.terminate()
    for process in children:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


class T3Supervisor:
    """An optional T3 failure must not take down the recovery shell or tunnel."""

    def __init__(self, options: dict[str, str], env: dict[str, str]):
        self.enabled = options.get("T3_AUTOSTART") == "true"
        self.host = "0.0.0.0" if options.get("T3_NETWORK") == "true" else "127.0.0.1"
        local_bin = "/data/home/.local/bin"
        path = env.get("PATH", "/usr/local/bin:/usr/bin:/bin")
        self.env = {**env, "PATH": ":".join([local_bin, *(p for p in path.split(":") if p != local_bin and path)])}
        self.process = None
        self.retry_at = 0.0
        self.backup_pause = None
        self.backup_generation = None

    def tick(self, now: float) -> None:
        if not self.enabled:
            return
        if self.process is not None:
            code = self.process.poll()
            if code is None:
                return
            log(f"T3 exited ({code}); retry in {T3_RETRY_SECONDS}s")
            self.process = None
            self.retry_at = now + T3_RETRY_SECONDS
        if now < self.retry_at:
            return
        self.retry_at = now + T3_RETRY_SECONDS
        try:
            # T3 prints pairing credentials on startup; never forward its output
            # into Supervisor logs. Its own persisted logs remain available.
            self.process = subprocess.Popen(
                ["/usr/sbin/gosu", "devshell", T3_BIN, "serve", "--host", self.host,
                 "--port", str(T3_PORT), "--base-dir", "/data/home/.t3"],
                cwd="/data/workspace", env=self.env,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True,
            )
            log(f"T3 started on {self.host}:{T3_PORT}")
        except OSError as exc:
            log(f"T3 launch failed ({type(exc).__name__}); retry scheduled")

    def t3_is_idle(self) -> bool:
        # A read-only SQLite WAL connection may create/update shared memory.
        # Run it as the owning user, never root.
        try:
            result = subprocess.run(
                ["/usr/sbin/gosu", "devshell", sys.executable,
                 "/usr/local/bin/backup_hook.py", "idle"],
                env=self.env, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=4,
            )
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def pause_for_backup(self, relay: subprocess.Popen[bytes]) -> bool:
        # Suspend rather than terminate T3. Idle providers often own separate
        # process groups, and stopping only the launcher is insufficient.
        p = self.process
        t3_pid = p.pid if p is not None and p.poll() is None else None
        if relay.poll() is not None or not backup_hook.devshell_idle(relay.pid, t3_pid):
            return False
        if t3_pid is not None and not self.t3_is_idle():
            return False
        pause = backup_hook.Pause()
        self.backup_pause = pause
        deadline = time.monotonic() + 10
        ready = False
        try:
            if not pause.stop(relay.pid, deadline):
                return False
            if t3_pid is not None and not pause.tree(t3_pid, deadline):
                return False
            # Both dispatchers are now frozen. A run admitted after the first
            # check will be detected here; it is resumed, never terminated.
            if not backup_hook.all_writers_paused(pause):
                return False
            if t3_pid is not None and not self.t3_is_idle():
                return False
            ready = True
            return True
        except (OSError, ValueError, StopIteration):
            return False
        finally:
            if not ready:
                self.resume_backup()

    def resume_backup(self) -> None:
        if self.backup_pause is not None:
            self.backup_pause.resume()
            self.backup_pause = None

    def backup_tick(self, relay: subprocess.Popen[bytes]) -> bool:
        state = backup_hook.request_state(backup_hook.CONTROL)
        if state is None or state[0] != self.backup_generation:
            self.resume_backup()
            self.backup_generation = None
        if state is None:
            return False
        token, status = state
        if status == "pending":
            ready = self.pause_for_backup(relay)
            if backup_hook.acknowledge(backup_hook.CONTROL, token, "paused" if ready else "busy"):
                self.backup_generation = token
            else:
                self.resume_backup()
        return True

    def stop(self) -> None:
        if self.process is None:
            return
        p = self.process
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
        self.process = None


def on_signal(_signum: int, _frame: object) -> None:
    global STOP
    STOP = True


def main() -> int:
    options = read_options()
    os.umask(0o077)
    setup_folders()
    while backup_hook.request_state(backup_hook.CONTROL) is not None:
        if STOP:
            return 0
        time.sleep(.5)
    shell_env, tunnel_env = environments(options)
    children: list[subprocess.Popen[bytes]] = []
    t3 = T3Supervisor(options, shell_env)
    try:
        log("checking MCP server configuration")
        subprocess.run(["gosu", "devshell", "relay-shell", "--check-config"],
                       cwd="/data/workspace", env=shell_env, check=True, timeout=30)
        log("starting shell MCP on loopback")
        relay = subprocess.Popen(["gosu", "devshell", "relay-shell"],
                                 cwd="/data/workspace", env=shell_env)
        children.append(relay)
        for _ in range(100):
            if STOP:
                return 0
            if relay.poll() is not None:
                raise RuntimeError(f"relay-shell exited: {relay.returncode}")
            if is_listening():
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("relay-shell did not open its MCP endpoint")

        log("starting outbound MCP tunnel")
        tunnel = subprocess.Popen(
            ["gosu", "tunnel", "/usr/local/bin/tunnel-client", "run"],
            env=tunnel_env, cwd="/",
        )
        children.append(tunnel)
        log("workspace: /data/workspace; gh credentials: /data/home/.config/gh")
        while not STOP:
            if not t3.backup_tick(relay):
                t3.tick(time.monotonic())
            for process in children:
                if process.poll() is not None:
                    raise RuntimeError(f"child process exited: {process.returncode}")
            time.sleep(0.5)
        return 0
    finally:
        try:
            t3.resume_backup()
            t3.stop()
        finally:
            terminate(children)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    try:
        sys.exit(main())
    except (RuntimeError, OSError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired) as exc:
        log(f"startup failed: {exc}")
        sys.exit(1)
