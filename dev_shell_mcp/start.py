#!/usr/bin/env python3
"""Launch relay-shell and the outbound tunnel as separate unprivileged users."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

OPTIONS_FILE = Path("/data/options.json")
DATA_DIR = Path("/data")
PORT = 8098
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


def on_signal(_signum: int, _frame: object) -> None:
    global STOP
    STOP = True


def main() -> int:
    options = read_options()
    os.umask(0o077)
    setup_folders()
    shell_env, tunnel_env = environments(options)
    children: list[subprocess.Popen[bytes]] = []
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
            for process in children:
                if process.poll() is not None:
                    raise RuntimeError(f"child process exited: {process.returncode}")
            time.sleep(0.5)
        return 0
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
