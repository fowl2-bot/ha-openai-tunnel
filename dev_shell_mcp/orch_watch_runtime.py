"""Run one bounded lifetime of the optional Orch watcher as devshell.

The launcher supervises this helper's process group. Renewal is a restart,
not a token-file swap under an already authenticated event stream.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import tempfile
import time
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import UUID

T3 = "/data/home/.local/bin/t3"
ORCH = "/data/home/.local/bin/orch"
ORIGIN = "http://127.0.0.1:3773"
STATE = Path("/data/workspace/meta-orchestrator-state/t3-watch")
TTL_SECONDS = 900
RENEW_MARGIN = 120
SAFE_ENV = ("HOME", "PATH", "USER", "LOGNAME", "LANG", "LC_ALL", "TZ", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR")
STOP = False


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def valid_id(value):
    return isinstance(value, str) and 0 < len(value) <= 256 and value.isascii() and value.isprintable() and not value.startswith("-") and not any(c.isspace() for c in value)


def command(env, *args):
    result = subprocess.run([T3, "auth", "session", *args], env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=True)
    if len(result.stdout) > 65536:
        raise ValueError("invalid session response")
    return json.loads(result.stdout) if args[0] == "issue" else None


def revoke(env, session):
    try:
        command(env, "revoke", session)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass  # TTL bounds sessions even when the server is gone.


def mint(env, scope):
    issued = time.monotonic()
    data = command(env, "issue", "--scope", scope, "--ttl", "15m", "--label", "orch-urgent-watch", "--json")
    sid = data.get("sessionId") if isinstance(data, dict) else None
    try:
        token = data["token"]
        remaining = (datetime.fromisoformat(data["expiresAt"]) - datetime.now(timezone.utc)).total_seconds()
        if not valid_id(sid) or data["scopes"] != [scope] or not isinstance(token, str) or not 0 < len(token) <= 8192 or not token.isascii() or any(c.isspace() for c in token) or not RENEW_MARGIN < remaining <= TTL_SECONDS + 5:
            raise ValueError("invalid scoped session")
        return sid, token, min(issued + TTL_SECONDS, time.monotonic() + remaining)
    except (KeyError, TypeError, ValueError):
        if valid_id(sid):
            revoke(env, sid)
        raise ValueError("invalid scoped session") from None


def verify_environment(expected):
    if str(UUID(expected)) != expected:
        raise ValueError("invalid environment pin")
    with build_opener(ProxyHandler({}), NoRedirect()).open(Request(ORIGIN + "/.well-known/t3/environment"), timeout=5) as response:
        raw = response.read(65537)
    if len(raw) > 65536:
        raise ValueError("invalid descriptor")
    data = json.loads(raw)
    if data.get("environmentId") != expected or type(data.get("orchestrationProtocolVersion")) is not int or data["orchestrationProtocolVersion"] != 2:
        raise ValueError("environment mismatch")


def bindings(raw):
    data = json.loads(raw)
    if not isinstance(data, dict) or not data:
        raise ValueError("provider bindings required")
    seen = set()
    for namespace, row in data.items():
        if not isinstance(row, dict) or set(row) != {"instance", "driver"} or not all(valid_id(v) for v in row.values()):
            raise ValueError("invalid provider bindings")
        pair = (row["instance"], row["driver"])
        if namespace == "junie":
            if pair != ("junie", "acpRegistry"):
                raise ValueError("invalid Junie provider binding")
        elif namespace not in {"codex", "opencode", "antigravity"}:
            raise ValueError("invalid provider bindings")
        if pair in seen:
            raise ValueError("ambiguous provider binding")
        seen.add(pair)
    return json.dumps(data, sort_keys=True)


def private_dir(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError("unsafe watcher state directory")


def write_token(path, token):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write(token)


def request_stop(*_):
    global STOP
    STOP = True


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    env = {k: os.environ[k] for k in SAFE_ENV if k in os.environ}
    sessions = []
    child = None
    try:
        expected = os.environ["ORCH_T3_WAKE_ENVIRONMENT_ID"]
        provider_bindings = bindings(os.environ["ORCH_T3_PROVIDER_BINDINGS"])
        verify_environment(expected)
        private_dir(STATE)
        # Only the deduplication ledger/index persist. Tokens are in a private
        # per-run temporary directory and expire even after forced shutdown.
        with tempfile.TemporaryDirectory(prefix="orch-watch-") as directory:
            files = []
            deadlines = []
            for scope in ("orchestration:read", "orchestration:operate"):
                if STOP:
                    return 0
                sid, token, deadline = mint(env, scope)
                sessions.append(sid)
                path = Path(directory) / scope.split(":")[1]
                write_token(path, token)
                files.append(str(path))
                deadlines.append(deadline)
            verify_environment(expected)
            if STOP or time.monotonic() >= min(deadlines) - RENEW_MARGIN:
                return 0
            child = subprocess.Popen([ORCH, "t3-watch"], cwd="/data/workspace", env={**env,
                "ORCH_T3_API_ORIGIN": ORIGIN, "ORCH_T3_PROVIDER_BINDINGS": provider_bindings,
                "ORCH_T3_INDEX_FILE": str(STATE / "index.json"),
                "ORCH_T3_TOKEN_FILE": files[0], "ORCH_T3_WAKE_TOKEN_FILE": files[1],
                "ORCH_T3_WAKE_ENVIRONMENT_ID": expected, "ORCH_T3_WAKE_ENABLE": "1",
                "ORCH_T3_ROUTINE_WAKE_ENABLE": "1" if os.environ.get("ORCH_T3_ROUTINE_WAKE_ENABLE") == "1" else "0"},
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                while not STOP and time.monotonic() < min(deadlines) - RENEW_MARGIN:
                    code = child.poll()
                    if code is not None:
                        return 1
                    time.sleep(0.5)
            finally:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(timeout=2)
            return 0
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        return 1  # No bearer, subprocess output or exception text in logs.
    finally:
        for sid in sessions:
            revoke(env, sid)


if __name__ == "__main__":
    raise SystemExit(main())
