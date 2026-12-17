#!/opt/devshell/venv/bin/python
"""Launch the shell and tunnel, optionally supervising T3 independently."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time

OPTIONS_FILE = Path("/data/options.json")
DATA_DIR = Path("/data")
PORT = 8098
T3_PORT = 3773
T3_BIN = "/data/home/.local/bin/t3"
T3_RETRY_SECONDS = 15
T3_SHUTDOWN_SECONDS = 60
# Bound for the reap after SIGKILL in terminate(), CronSupervisor.stop() and
# RelayShellSupervisor.stop(). A process that is still alive after this wait is
# abandoned (logged) so launcher shutdown cannot block forever.
# Worst-case launcher stop budget, in finally order (tunnel, web, T3, cron,
# relay, children), is 2*(5+2+5) + (60+5) + (5+5) + (15+5) = 119s of waits.
# The HA add-on stop timeout in config.yaml is 120s. The tunnel and web
# figures count the leader wait, the descendant TERM grace and the post-SIGKILL
# reap as sequential phases. The real per-group maximum is lower because the
# grace only runs when the leader has already exited.
#
# That sum is not the whole story. A signal can arrive in the middle of a main
# loop iteration, and Python resumes an interrupted sleep or wait after the
# handler returns (PEP 475), so tick work already in flight keeps running
# before the finally chain starts: a T3 maintenance sweep (2+5 = 7s), a web
# release-change stop (12s) or crash sweep (7s), a tunnel crash sweep (7s), a
# cron crontab install (15s) plus the cron restart stop (5+5 = 10s), and the
# 0.5s loop sleep. Worst case 7 + 12 + 7 + 25 + 0.5 = 51.5s, so
# 119 + 51.5 = 170.5s > 120s. The fix is one global deadline: the
# first signal stamps SHUTDOWN_STARTED_AT and every bounded wait or sleep on a
# stop or sweep path is clamped to what is left of SHUTDOWN_BUDGET_SECONDS
# (_shutdown_clamp). Stages late in the chain then get TERM followed by an
# immediate KILL instead of overrunning HA's SIGKILL. Normal shutdowns never
# approach the deadline and keep the full per-stage waits.
SHUTDOWN_BUDGET_SECONDS = 117.0
# Post-SIGKILL reaps keep a small floor so a process that dies to SIGKILL is
# still reaped (not logged as abandoned) when the deadline is already spent.
# At most six such waits run, so the floors add under 1.5s; the 3s between
# SHUTDOWN_BUDGET_SECONDS and the 120s HA timeout absorbs them.
SHUTDOWN_REAP_FLOOR_SECONDS = 0.2
TERM_LEADER_WAIT_SECONDS = 5
# Grace for descendants of a tunnel/web group after the leader exits on SIGTERM.
# They were already sent the group SIGTERM; this lets a clean flush finish
# before the group SIGKILL sweep.
DESCENDANT_TERM_GRACE_SECONDS = 2
POST_KILL_WAIT_SECONDS = 5
# Post-SIGKILL wait time for T3 processes (must equal POST_KILL_WAIT_SECONDS)
T3_SIGKILL_WAIT_SECONDS = POST_KILL_WAIT_SECONDS
T3_STOP_FILE = DATA_DIR / "t3-maintenance.stop"
# Only a root-owned maintenance marker is honoured. A non-root marker is
# ignored (logged) so an unprivileged writer cannot force a maintenance hold.
T3_STOP_MARKER_OWNER_UID = 0
ORCH_WEB_RETRY_SECONDS = 15
# The opt-in Orch watcher restarts with bounded exponential backoff so a
# crash loop cannot spawn a short-lived watcher every 15 s forever. The
# counter resets after sustained uptime, a deliberate stop or a release
# change (see OrchWatchSupervisor).
ORCH_WATCH_RETRY_SECONDS = 15
ORCH_WATCH_MAX_BACKOFF_SECONDS = 300
ORCH_WATCH_BACKOFF_RESET_SECONDS = 600
CRON_JOBS_FILE = Path("/data/cron/jobs.crontab")
CRON_LOCKS_DIR = Path("/data/cron/locks")
CRON_RETRY_SECONDS = 15
CRON_WRAPPER = "/usr/local/bin/cron-job-run"
CRON_BIN = "/usr/sbin/cron"
# Relay-shell supervision and diagnostics. Diagnostics live in a root-owned
# /data/diag tree and contain only structural fields (signals, pids, uids,
# timestamps); never credentials, environment values or command lines.
RELAY_RETRY_SECONDS = 15
RELAY_MAX_BACKOFF_SECONDS = 300
RELAY_BACKOFF_RESET_SECONDS = 600
RELAY_STOP_GRACE_SECONDS = 10
RELAY_START_TIMEOUT_SECONDS = 30
# Upper bound for one listener-ownership scan of /proc. A scan that cannot
# finish inside it reports "not owned" (fail closed); the next tick retries.
RELAY_OWNERSHIP_SCAN_SECONDS = 1.0
DIAG_DIR = DATA_DIR / "diag"
RELAY_EVENTS_LOG = DIAG_DIR / "relay-shell-events.jsonl"
RELAY_OUTAGE_FILE = DIAG_DIR / "relay-shell-outage.json"
RELAY_SIGNAL_PROVENANCE_FILE = DIAG_DIR / "relay-shell-signal.json"
RELAY_DIAG_MAX_BYTES = 65536
RELAY_DIAG_EVENTS_KEEP = 20
RELAY_WRAPPER_SIGNALS = (
    signal.SIGINT, signal.SIGTERM, signal.SIGHUP,
    signal.SIGQUIT, signal.SIGUSR1, signal.SIGUSR2,
)
# Fields copied from the wrapper-written provenance file. Anything else in
# the file is dropped before it can reach logs or the diagnostics output.
RELAY_PROVENANCE_KEYS = (
    "schema", "component", "event", "signal", "signal_number",
    "sender_pid", "sender_uid", "si_code", "siginfo_available",
    "received_at_unix", "received_at_utc", "wrapper_pid", "child_pid", "note",
)
# Cron jobs never inherit the daemon environment; only these variables are
# forwarded into the installed crontab header.
CRON_ENV_ALLOW = frozenset({"PATH", "LANG", "LC_ALL", "TZ"})
CRON_NAME_DIRECTIVE = "# cron-name:"
CRON_OVERLAP_DIRECTIVE = "# cron-overlap:"
CRON_NAME_SAFE = re.compile(r"[A-Za-z0-9._-]{1,64}")
CRON_ENV_LINE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*[ \t]*=")
STOP = False
LAST_SIGNAL_NUMBER = None
SHUTDOWN_STARTED_AT: float | None = None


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
    value = content.get("ORCH_TUNNEL_AUTOSTART", False)
    if isinstance(value, bool):
        options["ORCH_TUNNEL_AUTOSTART"] = str(value).lower()
    elif isinstance(value, str) and value.lower() in ("true", "false"):
        options["ORCH_TUNNEL_AUTOSTART"] = value.lower()
    else:
        raise RuntimeError("ORCH_TUNNEL_AUTOSTART must be true or false")
    for key in ("ORCH_TUNNEL_ID", "ORCH_TUNNEL_API_KEY"):
        value = content.get(key)
        options[key] = value.strip() if isinstance(value, str) else ""
    if options["ORCH_TUNNEL_AUTOSTART"] == "true" and not all(
        options[key] for key in ("ORCH_TUNNEL_ID", "ORCH_TUNNEL_API_KEY")
    ):
        raise RuntimeError("ORCH_TUNNEL_ID and ORCH_TUNNEL_API_KEY are required when ORCH_TUNNEL_AUTOSTART is true")
    for key in ("T3_AUTOSTART", "T3_NETWORK", "CRON_AUTOSTART", "ORCH_T3_WAKE_ENABLE", "ORCH_T3_ROUTINE_WAKE_ENABLE", "ORCH_T3_NATIVE_VERIFY_ENABLE"):
        value = content.get(key, False)
        if isinstance(value, bool):
            options[key] = str(value).lower()
        elif isinstance(value, str) and value.lower() in ("true", "false"):
            options[key] = value.lower()
        else:
            raise RuntimeError(f"{key} must be true or false")
    if options["T3_NETWORK"] == "true" and options["T3_AUTOSTART"] != "true":
        raise RuntimeError("T3_NETWORK requires T3_AUTOSTART")
    for key in ("ORCH_T3_WAKE_ENVIRONMENT_ID", "ORCH_T3_PROVIDER_BINDINGS"):
        value = content.get(key, "")
        options[key] = value if isinstance(value, str) else ""
    value = content.get("ORCH_WEB_AUTOSTART", False)
    options["ORCH_WEB_AUTOSTART"] = "true" if value is True or isinstance(value, str) and value.lower() == "true" else "false"
    for key in ("ORCH_WEB_TAILSCALE_PEER", "ORCH_WEB_TAILSCALE_LOGINS"):
        val = content.get(key, "")
        options[key] = val if isinstance(val, str) else ""
    return options


def _trusted_dir(path: Path, uid: int, gid: int, mode: int) -> None:
    """Create/verify a trusted top-level directory without following symlinks."""
    if path.is_symlink():
        raise RuntimeError(f"refusing symlinked trusted path: {path}")
    if path.exists():
        st = os.lstat(path)
        if not stat_isdir(st.st_mode):
            raise RuntimeError(f"trusted path is not a directory: {path}")
    else:
        path.mkdir(mode=mode)
    st = os.lstat(path)
    if stat_isdir(st.st_mode) and (st.st_mode & 0o7777) == mode and st.st_uid == uid and st.st_gid == gid:
        return
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchown(fd, uid, gid)
        os.fchmod(fd, mode)
    finally:
        os.close(fd)


def stat_isdir(mode: int) -> bool:
    import stat as stat_mod
    return stat_mod.S_ISDIR(mode)


def stat_isreg(mode: int) -> bool:
    import stat as stat_mod
    return stat_mod.S_ISREG(mode)


def sh_single_quote(value: str) -> str:
    return "'" + value.replace("'", "'\"'\"'") + "'"


def build_crontab(raw: str, environ: dict[str, str]) -> tuple[str | None, str | None]:
    """Render the sanitized devshell crontab from the operator's jobs file.

    Returns (text, None) on success or (None, reason) when the file is
    invalid. Every schedule line is wrapped with the bounded-logging wrapper
    and a nonoverlap flock. Jobs never inherit the daemon environment: the
    header carries an explicit, minimal whitelist.
    """
    header = [
        'MAILTO=""',
        "SHELL=/bin/sh",
        "PATH=/opt/devshell/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME=/data/home",
        "LOGNAME=devshell",
        "LANG=C.UTF-8",
    ]
    tz = environ.get("TZ", "")
    if tz and re.fullmatch(r"[A-Za-z0-9_+\-/]+", tz):
        header.append(f"TZ={tz}")
    body: list[str] = []
    used_names: dict[str, int] = {}
    job_name: str | None = None
    allow_overlap = False
    for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = line.strip()
        if stripped.startswith(CRON_NAME_DIRECTIVE):
            candidate = stripped[len(CRON_NAME_DIRECTIVE):].strip()
            job_name = candidate if CRON_NAME_SAFE.fullmatch(candidate) else None
            body.append(line)
            continue
        if stripped.startswith(CRON_OVERLAP_DIRECTIVE):
            allow_overlap = stripped[len(CRON_OVERLAP_DIRECTIVE):].strip().lower() == "allow"
            body.append(line)
            continue
        if (not stripped or stripped.startswith("#")
                or CRON_ENV_LINE.match(stripped)):
            body.append(line)
            continue
        fields = stripped.split()
        if stripped.startswith("@"):
            schedule, command_tokens, expected = fields[0], fields[1:], 2
        else:
            schedule, command_tokens, expected = " ".join(fields[:5]), fields[5:], 6
        if len(fields) < expected or not command_tokens:
            return None, f"invalid cron line: {stripped!r}"
        if "%" in schedule:
            # A literal % can never appear in schedule fields (cron treats it
            # as command text), so such a line would corrupt the crontab.
            return None, f"invalid cron line: {stripped!r}"
        command = " ".join(command_tokens)
        # cron(5): an unescaped % in the command ends the command and feeds
        # the remainder to the job as stdin, silently breaking jobs such as
        # `date +%s`. Normalize operator-written \% escapes first, then
        # escape every % so cron passes a literal % to the shell. Schedule
        # fields are handled above and are never rewritten.
        command = re.sub(r"\\%", "%", command).replace("%", "\\%")
        base = job_name or "job-" + hashlib.sha256(command.encode("utf-8")).hexdigest()[:10]
        seen = used_names.get(base, 0)
        name = base if seen == 0 else f"{base}-{seen + 1}"
        used_names[base] = seen + 1
        lock = ""
        if not allow_overlap:
            lock = f"/usr/bin/flock -n {sh_single_quote(str(CRON_LOCKS_DIR / f'{name}.lock'))} "
        body.append(
            f"{schedule} {lock}{CRON_WRAPPER} {sh_single_quote(name)}"
            f" /bin/sh -c {sh_single_quote(command)}"
        )
        job_name = None
        allow_overlap = False
    return "\n".join(header) + "\n\n" + "\n".join(body).rstrip() + "\n", None


def install_cron_jobs(jobs_file: Path, environ: dict[str, str]) -> bool:
    """Install the sanitized crontab for the devshell user.

    Invalid or unreadable job files keep the previously installed schedule;
    a launcher crash is never triggered by operator job edits.
    """
    try:
        raw = jobs_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        log(f"cron jobs unreadable ({type(exc).__name__}); previous schedule kept")
        return False
    text, error = build_crontab(raw, environ)
    if text is None:
        log(f"cron jobs rejected: {error}")
        return False
    fd, tmp = tempfile.mkstemp(prefix="devshell-crontab-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        install_timeout = _shutdown_clamp(15)
        if install_timeout <= 0:
            log("cron jobs install skipped: shutdown deadline reached; previous schedule kept")
            return False
        subprocess.run(["/usr/bin/crontab", "-u", "devshell", tmp],
                       check=True, timeout=install_timeout,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"crontab install failed ({type(exc).__name__}); previous schedule kept")
        return False
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return True


def _sanitized_helper_env() -> dict[str, str]:
    # Helper runs as devshell; never inherit Supervisor/tunnel/control-plane secrets.
    allow = {"PATH", "LANG", "LC_ALL", "TERM", "TMPDIR", "TZ", "HOME", "USER", "LOGNAME"}
    env = {k: v for k, v in os.environ.items() if k in allow}
    env["PATH"] = "/opt/devshell/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    env["HOME"] = "/data/home"
    env["USER"] = "devshell"
    env["LOGNAME"] = "devshell"
    return env


def setup_folders() -> None:
    # HAOS preserves /data when this app is upgraded or restarted.
    DATA_DIR.chmod(0o755)
    # Root only manages direct /data children that are not under /data/home.
    # All HOME descendant creation/permissions run as devshell helper.
    for relative, uid, gid, mode in (
        ("workspace", 10001, 10001, 0o750),
        ("audit", 10001, 10001, 0o700),
        ("tunnel-home", 10002, 10002, 0o700),
        ("orch-tunnel-home", 10003, 10002, 0o700),
        ("orch-mcp", 10001, 10003, 0o750),
    ):
        _trusted_dir(DATA_DIR / relative, uid, gid, mode)
    # Ensure /data/home exists as a non-symlink directory (direct child of /data).
    home = DATA_DIR / "home"
    if home.is_symlink():
        raise RuntimeError(f"refusing symlinked trusted path: {home}")
    if not home.exists():
        home.mkdir(mode=0o700)
    st = os.lstat(home)
    if not stat_isdir(st.st_mode):
        raise RuntimeError(f"trusted path is not a directory: {home}")
    if os.geteuid() == 0:
        fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fchown(fd, 10001, 10001)
            os.fchmod(fd, 0o700)
        finally:
            os.close(fd)
    # Managed cron runtime paths. The tree is root-owned; only the jobs file,
    # locks and per-job logs are devshell-writable.
    cron_dir = DATA_DIR / "cron"
    cron_locks = cron_dir / "locks"
    cron_log = cron_dir / "log"
    jobs = cron_dir / "jobs.crontab"
    if os.geteuid() == 0:
        _trusted_dir(cron_dir, 0, 0, 0o755)
        _trusted_dir(cron_locks, 10001, 10001, 0o755)
        _trusted_dir(cron_log, 10001, 10001, 0o755)
    else:
        uid, gid = os.geteuid(), os.getgid()
        _trusted_dir(cron_dir, uid, gid, 0o755)
        _trusted_dir(cron_locks, uid, gid, 0o755)
        _trusted_dir(cron_log, uid, gid, 0o755)
    if jobs.is_symlink():
        raise RuntimeError(f"refusing symlinked cron jobs path: {jobs}")
    if not jobs.exists():
        jobs.touch(mode=0o644)
    st = os.lstat(jobs)
    if not stat_isreg(st.st_mode):
        raise RuntimeError(f"cron jobs path is not a regular file: {jobs}")
    os.chmod(jobs, 0o644)
    if os.geteuid() == 0:
        os.chown(jobs, 10001, 10001)
    image_python_dir = Path("/opt/devshell/python")
    user_python_dir = DATA_DIR / "home/.local/share/uv/python"
    if os.geteuid() == 0:
        subprocess.run(
            ["/usr/sbin/gosu", "devshell", "/opt/devshell/venv/bin/python",
             os.path.abspath(__file__), "--prepare-devshell-home",
             str(image_python_dir), str(user_python_dir)],
            check=True,
            env=_sanitized_helper_env(),
        )
    else:
        prepare_devshell_home(image_python_dir, user_python_dir)
    # Only root's launcher should ever read Supervisor-managed tunnel secrets.
    if OPTIONS_FILE.exists() and not OPTIONS_FILE.is_symlink():
        os.chmod(OPTIONS_FILE, 0o600)


def _ensure_user_dir(path: Path, mode: int) -> None:
    """Create/verify a devshell-owned directory without following symlinks."""
    if path.is_symlink():
        raise RuntimeError(f"refusing symlinked user path: {path}")
    if path.exists():
        st = os.lstat(path)
        if not stat_isdir(st.st_mode):
            raise RuntimeError(f"user path is not a directory: {path}")
    else:
        path.mkdir(mode=mode)
    st = os.lstat(path)
    if not stat_isdir(st.st_mode):
        raise RuntimeError(f"user path is not a directory: {path}")
    if (st.st_mode & 0o7777) != mode:
        os.chmod(path, mode)


def prepare_devshell_home(image_python_dir: Path, user_python_dir: Path) -> None:
    """As devshell: ensure HOME layout and seed baked uv pythons safely."""
    home = DATA_DIR / "home"
    if home.is_symlink() or not home.exists() or not stat_isdir(os.lstat(home).st_mode):
        raise RuntimeError(f"unsafe HOME path: {home}")
    for relative, mode in (
        (".config", 0o700),
        (".cache", 0o700),
        (".local", 0o700),
        (".local/share", 0o700),
        (".local/share/uv", 0o700),
        (".local/share/uv/python", 0o700),
    ):
        _ensure_user_dir(home / relative, mode)
    seed_baked_uv_pythons(image_python_dir, user_python_dir)


def _seed_uv_entry(child: Path, target: Path, user_python_dir: Path) -> None:
    """Seed one baked uv python entry as the current (devshell) user."""
    if target.exists() or target.is_symlink():
        return
    tmp = user_python_dir / f".tmp-seed-{os.getpid()}-{child.name}"
    if tmp.exists() or tmp.is_symlink():
        if tmp.is_dir() and not tmp.is_symlink():
            shutil.rmtree(tmp)
        else:
            tmp.unlink()
    try:
        if child.is_symlink():
            link_target = os.readlink(child)
            try:
                resolved = child.resolve()
                image_python_dir = child.parent.resolve()
                if image_python_dir in resolved.parents or resolved == image_python_dir:
                    rel = resolved.relative_to(image_python_dir)
                    link_target = str(user_python_dir / rel)
            except OSError:
                pass
            os.symlink(link_target, tmp)
            os.rename(tmp, target)
            return
        if child.is_dir():
            shutil.copytree(child, tmp, symlinks=True)
        else:
            shutil.copy2(child, tmp)
        os.rename(tmp, target)
    except BaseException:
        if tmp.is_symlink() or (tmp.exists() and not tmp.is_dir()):
            try:
                tmp.unlink()
            except OSError:
                pass
        elif tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
        raise


def seed_baked_uv_pythons(image_python_dir: Path, user_python_dir: Path) -> None:
    """Expose baked managed runtimes in HOME-derived uv python dir as devshell."""
    if not image_python_dir.is_dir():
        return
    if not user_python_dir.is_dir() or user_python_dir.is_symlink():
        raise RuntimeError(f"unsafe uv python dir: {user_python_dir}")
    # Clean stale interrupted seed temps from this uid.
    for stale in user_python_dir.glob(".tmp-seed-*"):
        try:
            if stale.is_dir() and not stale.is_symlink():
                shutil.rmtree(stale)
            else:
                stale.unlink()
        except OSError:
            pass
    for child in sorted(image_python_dir.iterdir(), key=lambda p: p.name):
        target = user_python_dir / child.name
        if target.exists() or target.is_symlink():
            continue
        _seed_uv_entry(child, target, user_python_dir)


def environments(options: dict[str, str]) -> tuple[dict[str, str], dict[str, str], dict[str, str] | None]:
    # Watcher configuration belongs to the watcher, not every shell or MCP.
    base = {key: value for key, value in os.environ.items() if not key.startswith("ORCH_T3_") and key not in {
        "SUPERVISOR_TOKEN", "HASSIO_TOKEN", "GH_TOKEN", "GITHUB_TOKEN",
        "CONTROL_PLANE_API_KEY", "CONTROL_PLANE_TUNNEL_ID",
        "ORCH_TUNNEL_API_KEY", "ORCH_TUNNEL_ID", "ORCH_TUNNEL_AUTOSTART",
        "ORCH_WEB_PASSWORD", "ORCH_WEB_TAILSCALE_PEER", "ORCH_WEB_TAILSCALE_LOGINS",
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
    orch_tunnel = None
    if options.get("ORCH_TUNNEL_AUTOSTART") == "true":
        orch_tunnel = {
            **base,
            "HOME": "/data/orch-tunnel-home",
            "XDG_CONFIG_HOME": "/data/orch-tunnel-home/.config",
            "CONTROL_PLANE_TUNNEL_ID": options["ORCH_TUNNEL_ID"],
            "CONTROL_PLANE_API_KEY": options["ORCH_TUNNEL_API_KEY"],
            "MCP_SERVER_URL": "channel=main,url=http://orch-mcp/mcp,unix-socket=/data/orch-mcp/orch.sock",
            "MCP_OAUTH_DISCOVERY": "disabled",
            "HEALTH_LISTEN_ADDR": "127.0.0.1:8081",
            "ALLOW_REMOTE_UI": "false",
            "LOG_LEVEL": options["LOG_LEVEL"],
            "LOG_FORMAT": options["LOG_FORMAT"],
        }
    return shell, tunnel, orch_tunnel


def is_listening() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.25):
            return True
    except OSError:
        return False


_SOCKET_LINK = re.compile(r"socket:\[(\d+)\]")
_PIDFD_FALLBACK_LOGGED = False


def _addr_reachable_from_loopback(hex_addr: str) -> bool:
    """True if a LISTEN socket bound to this /proc/net/tcp{,6} address accepts
    a connect to 127.0.0.1: IPv4 127/8 or 0.0.0.0, IPv6 :: or v4-mapped of those.
    The kernel prints each 32-bit word of the address in host byte order."""
    raw = b"".join(int(hex_addr[i:i + 8], 16).to_bytes(4, sys.byteorder)
                   for i in range(0, len(hex_addr), 8))
    if len(raw) == 16:
        if raw == bytes(16):
            return True
        if raw[:12] != bytes(10) + b"\xff\xff":
            return False
        raw = raw[12:]
    return raw == bytes(4) or raw[0] == 127


def _listening_inodes(port: int) -> set[int]:
    """Inodes of LISTEN sockets on `port` that a 127.0.0.1 connect can reach.

    Reads /proc/net/tcp and /proc/net/tcp6 of this network namespace. Raises
    OSError if neither can be read; a missing tcp6 alone is not an error.
    """
    inodes: set[int] = set()
    failure: OSError | None = None
    readable = False
    for name in ("tcp", "tcp6"):
        try:
            lines = Path(f"/proc/net/{name}").read_text(encoding="ascii").splitlines()[1:]
        except OSError as exc:
            failure = exc
            continue
        readable = True
        for line in lines:
            f = line.split()
            if len(f) < 10 or f[3] != "0A":
                continue
            addr, _, hex_port = f[1].rpartition(":")
            if int(hex_port, 16) == port and _addr_reachable_from_loopback(addr):
                inodes.add(int(f[9]))
    if not readable:
        raise failure if failure is not None else OSError("no /proc/net/tcp")
    return inodes


def _proc_stat_fields(pid: int) -> tuple[int, int, str] | None:
    """(pgrp, session, starttime) from /proc/<pid>/stat, or None if unreadable."""
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
        # comm (field 2) may contain spaces and parentheses; split after the last ')'.
        rest = raw.rpartition(")")[2].split()
        return int(rest[2]), int(rest[3]), rest[19]
    except (OSError, ValueError, IndexError):
        return None


def _open_pidfd(pid: int) -> int | None:
    """pidfd for `pid`, or None where pidfd_open is unavailable (logged once).

    Raises ProcessLookupError if the process is already gone.
    """
    global _PIDFD_FALLBACK_LOGGED
    try:
        return os.pidfd_open(pid)
    except ProcessLookupError:
        raise
    except (AttributeError, OSError) as exc:
        if not _PIDFD_FALLBACK_LOGGED:
            _PIDFD_FALLBACK_LOGGED = True
            log(f"pidfd_open unavailable ({type(exc).__name__}); listener ownership uses a start-time recheck")
        return None


def _pidfd_exited(pidfd: int) -> bool:
    """A pidfd becomes readable when its process has terminated."""
    poller = select.poll()
    poller.register(pidfd, select.POLLIN)
    return bool(poller.poll(0))


def _inspect_pid(pid: int, inodes: set[int], only_session: int | None):
    """Return (session, held_inodes) for `pid`, or None if it is gone, unreadable
    or (with only_session) outside that session.

    A pidfd is opened first and checked again after the reads, so the stat and
    fd table both describe one process even if the pid number is recycled
    during the scan. Without pidfd_open the start time is compared before and
    after instead.
    """
    try:
        pidfd = _open_pidfd(pid)
    except ProcessLookupError:
        return None
    try:
        before = _proc_stat_fields(pid)
        if before is None or (only_session is not None and before[1] != only_session):
            return None
        held: set[int] = set()
        try:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                m = _SOCKET_LINK.fullmatch(os.readlink(f"/proc/{pid}/fd/{fd}"))
                if m and int(m.group(1)) in inodes:
                    held.add(int(m.group(1)))
        except OSError:
            return None
        if pidfd is not None:
            if _pidfd_exited(pidfd):
                return None
        else:
            after = _proc_stat_fields(pid)
            if after is None or after[2] != before[2]:
                return None
        return before[1], held
    finally:
        if pidfd is not None:
            os.close(pidfd)


def listener_ownership(port: int, session_id: int,
                       budget: float = RELAY_OWNERSHIP_SCAN_SECONDS) -> tuple[bool, str]:
    """Prove that every loopback-reachable listener on `port` is held by a
    process in session `session_id` (the supervised child's own session).

    Returns (True, "") or (False, reason). Fails closed: a listener that is
    not provably owned, an unreadable /proc, or a scan over `budget` seconds
    yields False. Nothing is signalled; a foreign listener is only reported.
    """
    deadline = time.monotonic() + budget
    try:
        inodes = _listening_inodes(port)
    except OSError as exc:
        return False, f"cannot read /proc/net/tcp ({type(exc).__name__}); ownership unverifiable"
    if not inodes:
        return False, f"no LISTEN socket for port {port} in this network namespace"
    try:
        pids = [int(n) for n in os.listdir("/proc") if n.isdigit()]
    except OSError as exc:
        return False, f"cannot list /proc ({type(exc).__name__}); ownership unverifiable"
    owned: set[int] = set()
    for pid in pids:
        if time.monotonic() > deadline:
            return False, f"ownership scan exceeded {budget:g}s"
        found = _inspect_pid(pid, inodes - owned, session_id)
        if found is not None:
            owned |= found[1]
        if owned >= inodes:
            return True, ""
    foreign = []
    for pid in pids:
        if time.monotonic() > deadline:
            break
        found = _inspect_pid(pid, inodes - owned, None)
        if found is not None and found[1]:
            foreign.append(f"pid {pid} (session {found[0]})")
    holders = ", ".join(foreign[:3]) if foreign else "no readable holder"
    return False, f"port {port} listener is not in supervised session {session_id}: {holders}"



def supervised_listener_ownership(port: int, session_id: int) -> tuple[bool, str]:
    """Scan as the relay UID: HAOS root lacks CAP_SYS_PTRACE for devshell fds."""
    if os.geteuid() != 0:
        return listener_ownership(port, session_id)
    try:
        result = subprocess.run(
            ["/usr/sbin/gosu", "devshell", "/opt/devshell/venv/bin/python",
             "-I", "-B", os.path.abspath(__file__), "--relay-listener-owner",
             str(port), str(session_id)],
            env=_sanitized_helper_env(), cwd="/", stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=RELAY_OWNERSHIP_SCAN_SECONDS + 2,
            check=False,
        )
        if result.returncode != 0:
            return False, "relay UID ownership helper failed"
        answer = json.loads(result.stdout.splitlines()[-1])
        if not isinstance(answer, list) or len(answer) != 2 or type(answer[0]) is not bool or not isinstance(answer[1], str):
            return False, "invalid relay UID ownership helper receipt"
        return answer[0], answer[1]
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        return False, "relay UID ownership unverifiable"


def signal_name(signo: int) -> str:
    try:
        return signal.Signals(signo).name
    except ValueError:
        return f"signal-{signo}"


def _read_relay_diag_file(path: Path) -> tuple[dict | None, str | None]:
    """Read one JSON object from the diagnostics area, keeping failures explicit.

    Returns (content, None) when readable, (None, "missing") when absent, or
    (None, reason) when present but unreadable or malformed. The reason is a
    fixed label or exception type, never file contents.
    """
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, "missing"
    except PermissionError:
        return None, "permission denied"
    except UnicodeDecodeError:
        return None, "invalid UTF-8"
    except OSError as exc:
        return None, f"unreadable ({type(exc).__name__})"
    try:
        content = json.loads(raw)
    except ValueError:
        return None, "invalid JSON"
    if not isinstance(content, dict):
        return None, "invalid JSON object"
    return content, None


def _read_signal_provenance_checked(path: Path | None = None) -> tuple[dict | None, str | None]:
    path = RELAY_SIGNAL_PROVENANCE_FILE if path is None else path
    content, problem = _read_relay_diag_file(path)
    if content is None:
        return None, problem
    return {key: content[key] for key in RELAY_PROVENANCE_KEYS if key in content}, None


def read_signal_provenance(path: Path | None = None) -> dict | None:
    """Read the wrapper-written provenance file, keeping only known fields."""
    content, _problem = _read_signal_provenance_checked(path)
    return content


def build_relay_outage_record(
    *,
    pid: int | None = None,
    exit_code: int | None = None,
    signal_number: int | None = None,
    provenance: dict | None = None,
    started_at_unix: float | None = None,
    ended_at_unix: float | None = None,
    supervisor_request: bool = False,
    startup_timeout: bool = False,
    ready: bool = False,
    retry_in_seconds: int | None = None,
) -> dict:
    """Build the redacted outage record from structural facts only.

    `provenance` must already be whitelist-filtered (see
    read_signal_provenance); this function never accepts free-form strings
    beyond fixed notes, so credentials or command lines cannot enter.
    """
    provenance = provenance or {}
    sender_pid = provenance.get("sender_pid")
    sender_uid = provenance.get("sender_uid")
    si_code = provenance.get("si_code")
    siginfo_available = bool(provenance.get("siginfo_available"))
    external_signal = isinstance(signal_number, int) and signal_number > 0
    if startup_timeout:
        note = "supervisor terminated relay-shell after startup readiness deadline"
    elif external_signal and not siginfo_available:
        note = "signal provenance unavailable; sender unknown"
    elif external_signal:
        note = "sender captured from kernel siginfo"
    else:
        note = "no signal death reported; a handled direct-child signal cannot be excluded"
    return {
        "schema": 1,
        "component": "relay-shell",
        "event": "relay-shell-outage",
        "pid": pid if isinstance(pid, int) else None,
        "exit_code": exit_code if isinstance(exit_code, int) else None,
        "signal_number": signal_number if external_signal else None,
        "signal": signal_name(signal_number) if external_signal else None,
        "sender_pid": sender_pid if isinstance(sender_pid, int) else None,
        "sender_uid": sender_uid if isinstance(sender_uid, int) else None,
        "si_code": si_code if isinstance(si_code, int) else None,
        "siginfo_available": siginfo_available,
        "supervisor_request": bool(supervisor_request),
        "startup_timeout": bool(startup_timeout),
        "ready_before_exit": bool(ready),
        "started_at_unix": started_at_unix,
        "ended_at_unix": ended_at_unix,
        "retry_in_seconds": retry_in_seconds,
        "note": note,
    }


def format_relay_outage_text(record: dict) -> str:
    """Render an outage record as redacted human-readable text."""
    ended = record.get("ended_at_unix")
    if isinstance(ended, (int, float)):
        stamp = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(ended))
    else:
        stamp = "unknown"
    lines = [f"relay-shell outage at {stamp} (unix {ended})"]
    signo = record.get("signal_number")
    if record.get("startup_timeout"):
        cause = "startup readiness timeout (supervisor-requested recycle)"
    elif record.get("supervisor_request"):
        cause = "supervisor-requested stop (not a crash)"
    elif isinstance(signo, int) and signo > 0:
        cause = f"external signal {record.get('signal') or signal_name(signo)} ({signo})"
    elif record.get("exit_code") is not None:
        cause = f"runtime exit with code {record['exit_code']}"
        if record["exit_code"] == 0:
            cause += " (a handled direct-child signal cannot be excluded)"
    else:
        cause = "unknown"
    lines.append(f"cause: {cause}")
    if record.get("startup_timeout"):
        pass  # The supervisor, not an external sender, initiated this stop.
    elif record.get("sender_pid") is not None:
        sender = f"sender: pid {record['sender_pid']} uid {record.get('sender_uid')} (kernel siginfo"
        if record.get("si_code") is not None:
            sender += f", si_code {record['si_code']}"
        lines.append(sender + ")")
    elif isinstance(signo, int) and signo > 0:
        unknown = "sender: unknown (siginfo unavailable)"
        if record.get("si_code") is not None:
            unknown = f"sender: unknown (siginfo unavailable, si_code {record['si_code']})"
        lines.append(unknown)
    lines.append(
        f"child pid: {record.get('pid')}; "
        f"ready before exit: {'yes' if record.get('ready_before_exit') else 'no'}")
    if record.get("retry_in_seconds") is not None:
        lines.append(f"restart scheduled in {record['retry_in_seconds']}s (bounded backoff)")
    lines.append("redacted record: no credentials, environment values or command lines")
    return "\n".join(lines)


def append_relay_event(event: dict) -> bool:
    """Append one bounded event line to the relay-shell audit log.

    Diagnostics degradation must never crash the supervisor: any I/O error
    is swallowed and reported by return value.
    """
    path = RELAY_EVENTS_LOG
    max_bytes = RELAY_DIAG_MAX_BYTES
    record = {"ts_unix": time.time(), **event}
    line = json.dumps(record, separators=(",", ":")) + "\n"
    try:
        if path.exists() and path.stat().st_size + len(line) > max_bytes:
            lines = path.read_text(encoding="utf-8").splitlines()
            lines = lines[len(lines) // 2:]
            path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        pass
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line)
        return True
    except OSError:
        return False


def _read_recent_relay_events_checked(
    limit: int = RELAY_DIAG_EVENTS_KEEP,
) -> tuple[list[dict], str | None, int]:
    """Read recent events, distinguishing missing from unreadable/corrupt."""
    path = RELAY_EVENTS_LOG
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return [], "missing", 0
    except PermissionError:
        return [], "permission denied", 0
    except UnicodeDecodeError:
        return [], "invalid UTF-8", 0
    except OSError as exc:
        return [], f"unreadable ({type(exc).__name__})", 0
    events = []
    malformed = 0
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            if line.strip():
                malformed += 1
            continue
        if isinstance(item, dict):
            events.append(item)
        elif line.strip():
            malformed += 1
    return events[-limit:], None, malformed


def read_recent_relay_events(limit: int = RELAY_DIAG_EVENTS_KEEP) -> list[dict]:
    events, _problem, _malformed = _read_recent_relay_events_checked(limit)
    return events


def write_relay_outage_record(record: dict) -> bool:
    path = RELAY_OUTAGE_FILE
    tmp = Path(f"{path}.tmp-{os.getpid()}")
    try:
        tmp.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        return False


def ensure_relay_diag_dir() -> bool:
    try:
        DIAG_DIR.mkdir(mode=0o700, exist_ok=True)
        return True
    except OSError:
        return False


def parse_signalfd_siginfo(buf: bytes) -> dict | None:
    """Parse one struct signalfd_siginfo (stable kernel ABI, 128 bytes)."""
    if len(buf) < 20:
        return None
    # struct signalfd_siginfo is packed (no kernel_siginfo padding):
    # ssi_signo@0, ssi_errno@4, ssi_code@8, ssi_pid@12, ssi_uid@16.
    # ssi_code is signed (SI_TKILL=-6, SI_QUEUE=-1, ...); ids are unsigned.
    signo, _errno, si_code = struct.unpack_from("=Iii", buf, 0)
    sender_pid = sender_uid = None
    # si_code <= 0 marks kill(2)/sigqueue/tkill-style signals and carries the
    # sender identity; kernel-generated signals do not have a sender pid.
    if si_code <= 0:
        sender_pid, sender_uid = struct.unpack_from("=II", buf, 12)
    return {
        "signal_number": signo,
        "si_code": si_code,
        "sender_pid": sender_pid,
        "sender_uid": sender_uid,
    }


def _signal_mask(signums) -> ctypes.Array:
    # Kernel sigset_t bit order: signal n occupies bit n-1.
    mask = (ctypes.c_uint64 * 16)()
    for signo in signums:
        mask[(signo - 1) // 64] |= 1 << ((signo - 1) % 64)
    return mask


def _signalfd_setup(signums) -> int:
    """Block the signals and return a nonblocking signalfd (Linux only)."""
    libc = ctypes.CDLL(None, use_errno=True)
    signal.pthread_sigmask(signal.SIG_BLOCK, set(signums))
    mask = _signal_mask(signums)
    libc.signalfd.restype = ctypes.c_int
    libc.signalfd.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    fd = libc.signalfd(-1, mask, 0)
    if fd < 0:
        raise OSError(ctypes.get_errno(), "signalfd failed")
    os.set_blocking(fd, False)
    return fd


def _unblock_signals(signums) -> None:
    signal.pthread_sigmask(signal.SIG_UNBLOCK, set(signums))


def _reset_child_signals(signums) -> None:
    """Run in the child (preexec) so relay-shell gets normal signal delivery.

    The wrapper blocks these signals for signalfd; without this reset the
    child inherits the blocked mask and cannot handle SIGTERM/SIGINT.
    """
    try:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, set(signums))
    except Exception:
        pass
    for signo in signums:
        try:
            signal.signal(signo, signal.SIG_DFL)
        except Exception:
            pass


class SignalProvenanceRecorder:
    """Capture terminating signals plus sender pid/uid where Linux allows.

    Minimal by design: signalfd reads kernel siginfo through a stable ABI
    without ptrace and without signal-handler context. On non-Linux platforms
    (or if signalfd is unavailable) it degrades to plain handlers that record
    only the signal number.

    Scope (issue #688; see DOCS.md "Signal provenance capture"):
    this recorder instruments THIS process only. Kernel siginfo
    (si_pid/si_uid/si_code sender identity) is delivered per-process; it
    cannot observe a signal sent directly to a CHILD pid (e.g. relay-shell
    behind this wrapper), which the child consumes in its own address space.
    Receiver-side sender capture inside relay-shell itself would require
    relay-shell to cooperate (block the signal and read its own siginfo via
    signalfd or _signal.sigwaitinfo/sigtimedwait) and then re-raise/forward
    it without changing semantics; relay-shell is a separate pinned package
    that installs its own SIGTERM/SIGINT handlers (SIGTERM is re-raised as
    KeyboardInterrupt) and cannot be modified here, and CPython does not
    expose siginfo to Python signal.signal() callbacks. A signalfd parent
    cannot see other processes' signals; LD_PRELOAD/sigaction injection or a
    ptrace tracer would not be a supported minimal mechanism (no CAP_SYS_PTRACE,
    no strace in image, multi-threaded target, re-injection risk). See the
    supported host-tracing alternative and its prerequisites in DOCS.md.
    Everything recorded is structural (signal number, pid/uid, si_code,
    timestamps); no credentials, environment values or command lines.
    """

    def __init__(self, provenance_path: str = "", signums=RELAY_WRAPPER_SIGNALS):
        self.provenance_path = provenance_path
        self.signums = tuple(signums)
        self.fd = None
        self._pending: list[tuple[int, dict | None]] = []
        self.siginfo_supported = False
        try:
            self.fd = _signalfd_setup(self.signums)
            self.siginfo_supported = True
        except Exception:
            # Never leave signals blocked when signalfd is unavailable; the
            # child inherits the process mask and shutdown would hang.
            self.fd = None
            try:
                signal.pthread_sigmask(signal.SIG_UNBLOCK, set(self.signums))
            except Exception:
                pass
            for signo in self.signums:
                try:
                    signal.signal(signo, self._fallback_handler)
                except (OSError, ValueError, RuntimeError):
                    pass

    def _fallback_handler(self, signum: int, _frame: object) -> None:
        self._pending.append((signum, None))

    def pending(self) -> tuple[int, dict | None] | None:
        if self.fd is not None:
            while True:
                try:
                    buf = os.read(self.fd, 128)
                except (BlockingIOError, OSError):
                    break
                if not buf:
                    break
                info = parse_signalfd_siginfo(buf)
                if info is not None:
                    self._pending.append((info["signal_number"], info))
                if len(buf) < 128:
                    break
        return self._pending.pop(0) if self._pending else None

    def wait(self, timeout: float) -> None:
        if self.fd is not None:
            try:
                select.select([self.fd], [], [], timeout)
                return
            except OSError:
                pass
        time.sleep(timeout)

    def write_record(self, info: dict | None, child_pid: int | None, *, signum: int | None = None) -> dict | None:
        if not self.provenance_path:
            return None
        now = time.time()
        signo = info["signal_number"] if info else signum
        record = {
            "schema": 1,
            "component": "relay-shell-wrapper",
            "event": "signal-received",
            "signal": signal_name(signo) if signo else "unknown",
            "signal_number": signo,
            "sender_pid": info.get("sender_pid") if info else None,
            "sender_uid": info.get("sender_uid") if info else None,
            "si_code": info.get("si_code") if info else None,
            "siginfo_available": bool(info),
            "received_at_unix": now,
            "received_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
            "wrapper_pid": os.getpid(),
            "child_pid": child_pid,
            "note": "forwarded to relay-shell and re-raised; no credentials, environment or command lines are recorded",
        }
        tmp = f"{self.provenance_path}.tmp-{os.getpid()}"
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(record, handle)
            os.replace(tmp, self.provenance_path)
        except OSError:
            return None
        return record

    def reraise(self, signo: int) -> None:
        """Die by the same signal so wait(2) still reports a signal death."""
        if self.fd is not None:
            try:
                _unblock_signals(self.signums)
            except Exception:
                pass
        try:
            signal.signal(signo, signal.SIG_DFL)
        except (OSError, ValueError):
            pass
        try:
            os.kill(os.getpid(), signo)
        except OSError:
            os._exit(128 + signo)
        time.sleep(1)
        os._exit(128 + signo)


def relay_wrapper_command() -> list[str]:
    return [sys.executable, os.path.abspath(__file__), "--relay-wrapper"]


def _terminate_relay_child(child: "subprocess.Popen", label: str) -> bool:
    """SIGKILL a relay child that ignored the forwarded signal; bounded wait.

    Returns True if the child was reaped within POST_KILL_WAIT_SECONDS. If it
    was not (e.g. uninterruptible D-state), log that it is being abandoned and
    return False. The caller continues its own re-raise path and must not
    treat the child as exited.
    """
    child.kill()
    try:
        child.wait(timeout=POST_KILL_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        log(f"{label}: child did not exit after SIGKILL; abandoning it")
        return False
    return True


def relay_wrapper_main(argv: list[str]) -> int:
    """Run relay-shell behind a minimal signal-provenance shim.

    The shim observes signals delivered to the wrapper and from whom (when
    kernel siginfo allows), forwards that signal to the child and re-raises
    it. It handles no credentials and records no environment or commands.
    """
    if not argv:
        log("relay wrapper: missing command")
        return 2
    recorder = SignalProvenanceRecorder(
        provenance_path=os.environ.get("RELAY_SIGNAL_PROVENANCE", ""))
    try:
        child = subprocess.Popen(
            argv, cwd="/data/workspace", stdin=subprocess.DEVNULL,
            preexec_fn=lambda: _reset_child_signals(recorder.signums))
    except OSError as exc:
        log(f"relay wrapper: cannot start relay-shell ({type(exc).__name__})")
        return 127
    log(f"relay wrapper pid={os.getpid()} child_pid={child.pid} pgid={os.getpgrp()} sid={os.getsid(0)}")
    while True:
        received = recorder.pending()
        if received is not None:
            break
        code = child.poll()
        if code is not None:
            if code < 0:
                # Child died by signal (e.g. OOM SIGKILL sent to relay-shell).
                # Re-raise so the supervisor sees a signal death, not exit 247.
                recorder.reraise(-code)
            return code
        recorder.wait(0.05)
    signo, info = received
    recorder.write_record(info, child_pid=child.pid, signum=signo)
    try:
        os.kill(child.pid, signo)
    except ProcessLookupError:
        pass
    try:
        child.wait(timeout=RELAY_STOP_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        _terminate_relay_child(child, "relay wrapper")
    recorder.reraise(signo)
    return 128 + signo


def print_relay_diagnostics(limit: int = RELAY_DIAG_EVENTS_KEEP) -> int:
    """Explain the last relay-shell outage without a restart."""
    incomplete = False
    print("relay-shell diagnostics (redacted; no credentials, environment or command lines)")
    provenance, p_problem = _read_signal_provenance_checked()
    if provenance is not None:
        print("--- last captured relay-shell signal ---")
        print(json.dumps(provenance, indent=2, sort_keys=True))
    elif p_problem == "missing":
        print("no signal provenance captured (no wrapped signal observed)")
    else:
        incomplete = True
        print(f"signal provenance unavailable: {p_problem} reading {RELAY_SIGNAL_PROVENANCE_FILE}")
    outage, o_problem = _read_relay_diag_file(RELAY_OUTAGE_FILE)
    if outage is not None:
        print("--- last relay-shell outage ---")
        print(format_relay_outage_text(outage))
    elif o_problem == "missing":
        print("no outage record on disk")
    else:
        incomplete = True
        print(f"outage record unavailable: {o_problem} reading {RELAY_OUTAGE_FILE}")
    events, e_problem, malformed = _read_recent_relay_events_checked(limit)
    if e_problem == "missing":
        print("no supervisor event log on disk")
    elif e_problem is not None:
        incomplete = True
        print(f"supervisor event log unavailable: {e_problem} reading {RELAY_EVENTS_LOG}")
    else:
        print(f"--- last {len(events)} supervisor events ---")
        for event in events:
            print(json.dumps(event, sort_keys=True))
        if malformed:
            print(f"note: skipped {malformed} malformed supervisor event line(s)")
    last = LAST_SIGNAL_NUMBER
    if last is None:
        for event in reversed(events):
            if event.get("event") == "process-wide-shutdown":
                n = event.get("signal_number")
                if isinstance(n, int):
                    last = n
                    break
    label = signal_name(last) if isinstance(last, int) else 'none'
    source = "this process" if LAST_SIGNAL_NUMBER is not None else ("audit log" if last is not None else "unknown")
    print(f"launcher/process-wide signal: {label} ({source})")
    if incomplete:
        print("diagnostics incomplete: some audit files could not be read; "
              "run as root through authorized maintenance access (the /data/diag tree is root-owned 0700)")
        return 1
    return 0


def begin_shutdown() -> None:
    """Stamp the start of the global shutdown deadline (first call wins)."""
    global SHUTDOWN_STARTED_AT
    if SHUTDOWN_STARTED_AT is None:
        SHUTDOWN_STARTED_AT = time.monotonic()


def _shutdown_clamp(seconds: float, floor: float = 0.0) -> float:
    """Bound a stop-path wait or sleep by the time left in the shutdown budget.

    Outside a shutdown (STOP unset or no stamp) the requested value is returned
    unchanged. During one, the result is min(seconds, remaining) but never
    below `floor`, so a spent budget turns graceful waits into immediate
    escalation instead of extra delay.
    """
    if not STOP or SHUTDOWN_STARTED_AT is None:
        return seconds
    remaining = SHUTDOWN_BUDGET_SECONDS - (time.monotonic() - SHUTDOWN_STARTED_AT)
    return max(floor, min(seconds, remaining))


def _signal_group(process: subprocess.Popen[bytes], sig: int) -> bool:
    """Signal a child's process group; never raise out of terminate().

    Children are started with start_new_session=True, so the child pid is also
    its process group id. The launcher never signals its own group, a
    non-positive pid, or a non-integer pid (pid 0 means the caller's group).
    Callers keep the leader unreaped until after the sweep, so its pid (and
    therefore the pgid) cannot be reused by an unrelated process.
    ProcessLookupError means the group is already gone. Returns True when the
    signal was delivered to an existing group. Other OSError subclasses are
    logged and the stop continues.
    """
    pid = process.pid
    if not isinstance(pid, int) or pid <= 0:
        log(f"refusing to signal invalid process group id {pid!r}")
        return False
    if pid == os.getpgrp():
        log("refusing to signal the launcher's own process group")
        return False
    try:
        os.killpg(pid, sig)
        return True
    except ProcessLookupError:
        return False
    except OSError as exc:
        log(f"process group signal {signal_name(sig)} failed ({type(exc).__name__})")
        return False


def _killpg_logged(pid: int, sig: int, label: str) -> bool:
    """os.killpg that never raises: the cron and relay stop paths use it.

    Same handling as T3Supervisor._killpg. ProcessLookupError means the group
    is already gone. Any other OSError (for example PermissionError) is logged
    and reported as not delivered, so the stop continues to its bounded wait
    and SIGKILL escalation instead of aborting the launcher's finally chain.
    """
    try:
        os.killpg(pid, sig)
        return True
    except ProcessLookupError:
        return False
    except OSError as exc:
        log(f"{label} {signal_name(sig)} failed ({type(exc).__name__}); continuing stop")
        return False


def _wait_leader_exit(process: subprocess.Popen[bytes], timeout: float) -> bool:
    """Wait until the leader exits without reaping it. True once it has exited.

    waitid with WNOWAIT leaves the exited leader as a zombie, which keeps its
    pid, and so its pgid, reserved until process.wait() reaps it.
    """
    deadline = time.monotonic() + timeout
    while True:
        try:
            if os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None:
                return True
        except ChildProcessError:
            # Not our child any more (already reaped); nothing left to pin.
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def _leader_exited(process: subprocess.Popen[bytes]) -> bool:
    """True once the leader exited, without reaping it when it is our child.

    waitid with WNOWAIT leaves an exited leader as a zombie, keeping its pid
    and therefore its process-group id reserved for the crash sweep.
    """
    try:
        pid = process.pid
        if not isinstance(pid, int) or pid <= 0:
            return process.poll() is not None
        return os.waitid(os.P_PID, pid,
                         os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
    except ChildProcessError:
        # Already reaped (or not our child): fall back to the Popen status.
        # When nothing here observed the exit, Popen.poll() reports a made-up
        # status 0 for the vanished child. Remember that so the log never
        # claims an exit code that was not observed.
        observed = process.returncode is not None
        exited = process.poll() is not None
        if exited and not observed:
            process._exit_status_unobserved = True
        return exited


def _exit_status_text(process: subprocess.Popen[bytes]) -> str:
    """Exit status for log lines: the code, or 'status unobserved'."""
    if getattr(process, "_exit_status_unobserved", False) is True:
        return "status unobserved"
    return str(process.returncode)


def _sweep_crashed_group(process: subprocess.Popen[bytes], label: str) -> bool:
    """Reap a process group whose leader exited before stop() was called.

    A crash/self-exit leaves the group untracked by terminate(), so surviving
    descendants would otherwise hold sockets while a replacement starts. Use
    the same discipline as terminate(): group SIGTERM, descendant grace, group
    SIGKILL, then a bounded reap. _leader_exited kept the leader unreaped, so
    the pgid stays reserved until the sweep. Returns False and logs
    abandonment when the leader cannot be reaped within the bound; it never
    claims that an unverified group exited.
    """
    delivered = _signal_group(process, signal.SIGTERM)
    if delivered:
        # Only an actually delivered TERM needs the descendant grace. A
        # vanished/refused group has nothing to wait for.
        time.sleep(_shutdown_clamp(DESCENDANT_TERM_GRACE_SECONDS))
    _signal_group(process, signal.SIGKILL)
    try:
        process.wait(timeout=_shutdown_clamp(POST_KILL_WAIT_SECONDS, SHUTDOWN_REAP_FLOOR_SECONDS))
        return True
    except subprocess.TimeoutExpired:
        log(f"{label}: process group not reaped after SIGKILL; abandoning it")
        return False


def terminate(children: list[subprocess.Popen[bytes]]) -> None:
    """Stop each child's process group: SIGTERM, bounded waits, then sweep.

    The group SIGTERM already reaches descendants together with the leader. If
    the leader exits, descendants get DESCENDANT_TERM_GRACE_SECONDS to finish a
    clean shutdown before the group SIGKILL sweep. The sweep runs while the
    leader is still an unreaped zombie, so the pgid cannot be reused first.

    A child is tracked while its leader has not been reaped (returncode is
    None), not while it is alive. Popen.poll() would reap a leader that already
    exited, drop it from the list and leave its surviving process group
    unsignalled. An exited but unreaped leader stays tracked: its zombie pid
    pins the pgid for the same TERM, grace, KILL and bounded-reap discipline.
    A leader that is already reaped (returncode set) is skipped, because its
    pgid may have been reused and cannot be signalled safely.
    """
    tracked = [process for process in children if process.returncode is None]
    for process in tracked:
        _signal_group(process, signal.SIGTERM)
    for process in tracked:
        if _wait_leader_exit(process, _shutdown_clamp(TERM_LEADER_WAIT_SECONDS)):
            time.sleep(_shutdown_clamp(DESCENDANT_TERM_GRACE_SECONDS))
        _signal_group(process, signal.SIGKILL)
        try:
            process.wait(timeout=_shutdown_clamp(POST_KILL_WAIT_SECONDS, SHUTDOWN_REAP_FLOOR_SECONDS))
        except subprocess.TimeoutExpired:
            log("process did not exit after SIGKILL; abandoning it")


class T3Supervisor:
    """An optional T3 failure must not take down the recovery shell or tunnel.

    Process-group contract: T3 is started with start_new_session=True so the
    direct child is the process-group leader. Signals and waits apply to that
    direct child and its same-process-group descendants. Descendants that
    detach via setsid()/setpgrp() (new session/process group) are out of scope:
    they are not signalled and not reaped by this supervisor.
    """

    def __init__(self, options: dict[str, str], env: dict[str, str]):
        self.enabled = options.get("T3_AUTOSTART") == "true"
        self.host = "0.0.0.0" if options.get("T3_NETWORK") == "true" else "127.0.0.1"
        local_bin = "/data/home/.local/bin"
        path = env.get("PATH", "/usr/local/bin:/usr/bin:/bin")
        self.env = {**{k: v for k, v in env.items() if not k.startswith("ORCH_T3_")},
                    "PATH": ":".join([local_bin, *(p for p in path.split(":") if p != local_bin and path)])}
        # Explicit T3-only route. The shared shell remains native/standalone.
        # Orch still verifies per-request native metadata and logical binding;
        # these settings select the verifier but do not assert an identity.
        if self.enabled and options.get("ORCH_T3_NATIVE_VERIFY_ENABLE") == "true":
            try:
                from orch_watch_runtime import bindings
                mapping = bindings(options.get("ORCH_T3_PROVIDER_BINDINGS", ""))
            except (ImportError, ValueError, TypeError):
                log("T3 native verifier configuration invalid; refusing T3 startup")
                self.enabled = False
            else:
                self.env.update(ORCH_T3_API_ORIGIN=f"http://127.0.0.1:{T3_PORT}",
                                ORCH_T3_LOCAL_AUTH="1", ORCH_T3_PROVIDER_BINDINGS=mapping)
        self.process = None
        self.retry_at = 0.0
        self.maintenance_stopped = False
        self.stop_requested_at: float | None = None
        self.kill_sent = False

    def _maintenance_held(self) -> bool:
        """Return True when a trusted root-owned maintenance marker is present.

        Root-owned /data is not writable by the agent user. A missing marker
        means no hold. A root-owned marker (including a malformed one) means
        hold. A marker owned by any other uid is ignored (logged) because it
        does not satisfy the root-ownership contract. Any inspection error is
        treated as a hold (fail-safe).
        """
        try:
            st = T3_STOP_FILE.lstat()
        except FileNotFoundError:
            return False
        except OSError:
            return True
        if st.st_uid != T3_STOP_MARKER_OWNER_UID:
            log(f"T3 maintenance marker ignored: not root-owned (uid {st.st_uid})")
            return False
        return True

    def _killpg(self, pid: int, sig: int, label: str) -> bool:
        """Signal a supervised process group; never raise out of tick/stop.

        ProcessLookupError means the group is already gone. Other OSError
        subclasses (for example PermissionError) are logged and reported as
        not delivered so callers keep tracking the process.
        """
        try:
            os.killpg(pid, sig)
            return True
        except ProcessLookupError:
            return False
        except OSError as exc:
            log(f"T3 {label} failed ({type(exc).__name__}); process still tracked")
            return False

    def request_stop(self, now: float) -> None:
        """Send SIGTERM to the T3 process group once; do not block.

        `now` is the monotonic tick timestamp used as the grace-period clock.
        """
        if self.process is None or self.stop_requested_at is not None:
            return
        p = self.process
        self.stop_requested_at = now
        self._killpg(p.pid, signal.SIGTERM, "SIGTERM")

    def _drain_stop(self, now: float) -> bool:
        """Reap or escalate a requested stop. Returns True while still stopping."""
        p = self.process
        if p is None:
            self.stop_requested_at = None
            self.kill_sent = False
            return False
        # _leader_exited observes the exit without reaping, so the zombie
        # leader keeps the pgid reserved until _finish_stop has swept it.
        if _leader_exited(p):
            self._finish_stop(p)
            return False
        if self.stop_requested_at is None:
            return False
        if not self.kill_sent and now - self.stop_requested_at >= T3_SHUTDOWN_SECONDS:
            log("T3 shutdown grace expired; killing process group")
            self._killpg(p.pid, signal.SIGKILL, "SIGKILL")
            self.kill_sent = True
        if self.kill_sent:
            # Non-blocking check: SIGKILL'd processes exit promptly; look again next tick.
            if _leader_exited(p):
                self._finish_stop(p)
                return False
        return True

    def _finish_stop(self, p: subprocess.Popen[bytes]) -> None:
        """Sweep the group of an exited, still unreaped leader, then reap it.

        A leader that exits on SIGTERM must not let TERM-ignoring same-group
        descendants outlive the stop. While the zombie leader is unreaped
        (returncode None) its pgid cannot be recycled, so the group SIGKILL is
        safe. A leader whose status was already collected (returncode set)
        no longer pins the pgid and is not signalled.
        """
        if p.returncode is None:
            if not self.kill_sent:
                # Descendants already got the group SIGTERM at request time;
                # give a clean flush the same short grace as terminate().
                time.sleep(_shutdown_clamp(DESCENDANT_TERM_GRACE_SECONDS))
            self._killpg(p.pid, signal.SIGKILL, "SIGKILL")
            try:
                p.wait(timeout=_shutdown_clamp(T3_SIGKILL_WAIT_SECONDS, SHUTDOWN_REAP_FLOOR_SECONDS))
            except subprocess.TimeoutExpired:
                log("T3 leader not reaped after group sweep; abandoning it")
        self.process = None
        self.stop_requested_at = None
        self.kill_sent = False

    def tick(self, now: float) -> None:
        if not self.enabled:
            return
        held = self._maintenance_held()
        if held:
            if not self.maintenance_stopped:
                log("T3 maintenance hold requested; stopping supervised process")
            self.maintenance_stopped = True
            if self.process is not None and self.stop_requested_at is None:
                self.request_stop(now)
            self._drain_stop(now)
            return
        if self.maintenance_stopped:
            log("T3 maintenance hold cleared; resuming supervision")
            self.maintenance_stopped = False
            # Keep stop_requested_at/kill_sent: a stop that is still draining
            # must keep escalating to SIGKILL, and no replacement starts until
            # _drain_stop has completed it.
            self.retry_at = 0.0
        if self.process is not None:
            if self.stop_requested_at is not None:
                if self._drain_stop(now):
                    return
            else:
                if not _leader_exited(self.process):
                    return
                # Crash/self-exit: sweep same-group survivors (TERM grace, then
                # SIGKILL) while the leader is still unreaped, as the tunnel and
                # Orch Web workers do, before any replacement starts.
                reaped = _sweep_crashed_group(self.process, "T3")
                code = _exit_status_text(self.process)
                self.process = None
                outcome = "swept" if reaped else "abandoned"
                log(f"T3 exited ({code}); process group {outcome}; retry in {T3_RETRY_SECONDS}s")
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

    def stop(self) -> None:
        if self.process is None:
            return
        p = self.process
        # Monotonic clock is the single grace-period source for both tick and
        # final-stop paths so deadline accounting is consistent.
        now = time.monotonic()
        if self.stop_requested_at is None:
            self.stop_requested_at = now
            self._killpg(p.pid, signal.SIGTERM, "SIGTERM")
            timeout = T3_SHUTDOWN_SECONDS
        else:
            timeout = max(0.1, T3_SHUTDOWN_SECONDS - (now - self.stop_requested_at))
        # Observe the leader's exit without reaping it, so its pid (and pgid)
        # stays reserved until the group sweep has been sent.
        if _wait_leader_exit(p, _shutdown_clamp(timeout)):
            # The leader exited on SIGTERM. Same-group descendants may still be
            # running, and only the TERM-grace + SIGKILL sweep reliably ends
            # TERM-ignorers. _finish_stop sweeps while unreaped, then reaps.
            self._finish_stop(p)
            return
        if not self.kill_sent:
            log("T3 shutdown grace expired; killing process group")
            self._killpg(p.pid, signal.SIGKILL, "SIGKILL")
            self.kill_sent = True
        try:
            # Bound the post-SIGKILL reap: a D-state process cannot be reaped
            # even after SIGKILL. Abandon tracking rather than hang launcher
            # shutdown forever; the process remains unreapable until the kernel
            # releases it. The group SIGKILL went out while the leader was
            # still unreaped, so no pid-reuse window exists for it.
            p.wait(timeout=_shutdown_clamp(T3_SIGKILL_WAIT_SECONDS, SHUTDOWN_REAP_FLOOR_SECONDS))
        except subprocess.TimeoutExpired:
            log("T3 did not exit after SIGKILL; abandoning unkillable process")
        self.process = None
        self.stop_requested_at = None
        self.kill_sent = False


class CronSupervisor:
    """An optional cron failure must not take down the shell or tunnel.

    Runs the standard Debian cron in the foreground as root so jobs execute
    as the devshell user from its spool entry. The sanitized crontab is
    (re)installed whenever /data/cron/jobs.crontab changes; an install that
    changes the schedule restarts cron so new jobs apply immediately.
    """

    def __init__(self, options: dict[str, str], env: dict[str, str]):
        self.enabled = options.get("CRON_AUTOSTART") == "true"
        self.env = {k: v for k, v in env.items() if k in CRON_ENV_ALLOW}
        self.process = None
        self.retry_at = 0.0
        self.installed_mtime = None

    def _jobs_mtime(self) -> float | None:
        try:
            return CRON_JOBS_FILE.stat().st_mtime_ns
        except OSError:
            return None

    def tick(self, now: float) -> None:
        if not self.enabled:
            return
        mtime = self._jobs_mtime()
        if mtime != self.installed_mtime:
            if install_cron_jobs(CRON_JOBS_FILE, os.environ):
                log("cron jobs installed")
                self.installed_mtime = mtime
                if self.process is not None:
                    # Apply the new schedule immediately; ordinary schedules
                    # fire at their next matching minute after this restart.
                    self.stop()
                    self.retry_at = now
        if self.process is not None:
            code = self.process.poll()
            if code is None:
                return
            log(f"cron exited ({code}); retry in {CRON_RETRY_SECONDS}s")
            self.process = None
            self.retry_at = now + CRON_RETRY_SECONDS
        if now < self.retry_at:
            return
        self.retry_at = now + CRON_RETRY_SECONDS
        try:
            self.process = subprocess.Popen(
                [CRON_BIN, "-f"], env=self.env, cwd="/",
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True,
            )
            log("cron started (devshell jobs from /data/cron/jobs.crontab)")
        except OSError as exc:
            log(f"cron launch failed ({type(exc).__name__}); retry scheduled")

    def stop(self) -> None:
        if self.process is None:
            return
        p = self.process
        _killpg_logged(p.pid, signal.SIGTERM, "cron")
        try:
            p.wait(timeout=_shutdown_clamp(TERM_LEADER_WAIT_SECONDS))
        except subprocess.TimeoutExpired:
            _killpg_logged(p.pid, signal.SIGKILL, "cron")
            try:
                p.wait(timeout=_shutdown_clamp(POST_KILL_WAIT_SECONDS, SHUTDOWN_REAP_FLOOR_SECONDS))
            except subprocess.TimeoutExpired:
                log("cron did not exit after SIGKILL; abandoning it")
        self.process = None


class OrchWebSupervisor:
    """Independent optional web worker; failure never terminates T3 or MCP."""

    def __init__(self, options: dict[str, str], env: dict[str, str]):
        self.enabled = options.get("ORCH_WEB_AUTOSTART") == "true"
        self.env = {k: v for k, v in env.items() if k not in {
            "ORCH_WEB_PASSWORD", "ORCH_WEB_TAILSCALE_PEER", "ORCH_WEB_TAILSCALE_LOGINS"}}
        # The imported helper is part of the immutable image, not mutable
        # workspace code. Validate optional configuration here so the operator
        # sees an explicit, redacted diagnostic even with worker output muted.
        from orch_web_runtime import parse_tailnet
        try:
            peer, logins = parse_tailnet(options.get("ORCH_WEB_TAILSCALE_PEER", ""),
                                         options.get("ORCH_WEB_TAILSCALE_LOGINS", ""))
        except ValueError:
            if self.enabled:
                log("Orch Web: invalid or incomplete Tailscale configuration; HA Ingress only")
            peer, logins = None, frozenset()
        self.env["ORCH_WEB_TAILSCALE_PEER"] = peer or ""
        self.env["ORCH_WEB_TAILSCALE_LOGINS"] = ",".join(sorted(logins))
        self.process = None
        self.retry_at = 0.0
        self.release_id = None

    def tick(self, now: float) -> None:
        if not self.enabled:
            return
        from orch_web_runtime import active_release_id, release_interpreter
        try:
            selected = active_release_id()
        except (OSError, ValueError):
            selected = None
        if self.process is not None:
            if _leader_exited(self.process):
                reaped = _sweep_crashed_group(self.process, "Orch Web")
                code = _exit_status_text(self.process)
                self.process = None
                outcome = "swept" if reaped else "abandoned"
                log(f"Orch Web exited ({code}); process group {outcome} before restart")
                self.retry_at = now + ORCH_WEB_RETRY_SECONDS
            elif selected == self.release_id:
                return
            else:
                # Activation (including rollback) restarts only this worker.
                self.stop()
                self.retry_at = now
                log("Orch Web: activated release changed")
        if now < self.retry_at:
            return
        self.retry_at = now + ORCH_WEB_RETRY_SECONDS
        if selected is None:
            log("Orch Web: no valid activated release; retry scheduled")
            return
        try:
            interpreter = release_interpreter(selected)
            self.process = subprocess.Popen(
                ["/usr/sbin/gosu", "devshell", interpreter, "-I", "-B",
                 "/usr/local/bin/orch_web_runtime.py"],
                cwd="/", env={**self.env, "ORCH_WEB_RELEASE": selected}, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            self.release_id = selected
            log("Orch Web started")
        except (OSError, ValueError) as exc:
            log(f"Orch Web launch failed ({type(exc).__name__}); retry scheduled")

    def stop(self) -> None:
        if self.process is None:
            return
        terminate([self.process])
        self.process = None
        self.release_id = None



class OrchWatchSupervisor:
    """Opt-in independent watcher, restarted on release/credential change."""

    def __init__(self, options, env):
        self.enabled = options.get("ORCH_T3_WAKE_ENABLE") == "true" and options.get("T3_AUTOSTART") == "true"
        self.env = {k: v for k, v in env.items() if k in {"HOME", "PATH", "USER", "LOGNAME", "LANG", "LC_ALL", "TZ", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR"}}
        for key in ("ORCH_T3_WAKE_ENVIRONMENT_ID", "ORCH_T3_PROVIDER_BINDINGS"):
            self.env[key] = options.get(key, "")
        self.env["ORCH_T3_WAKE_ENABLE"] = "1" if self.enabled else "0"
        self.env["ORCH_T3_ROUTINE_WAKE_ENABLE"] = "1" if self.enabled and options.get("ORCH_T3_ROUTINE_WAKE_ENABLE") == "true" else "0"
        self.process = None
        self.retry_at = 0.0
        self.release_id = None
        self.started_at = None
        self.backoff = ORCH_WATCH_RETRY_SECONDS
        self.failures = 0

    def tick(self, now, t3):
        from orch_web_runtime import active_release_id
        if not self.enabled or t3.maintenance_stopped or t3._maintenance_held() or t3.process is None or _leader_exited(t3.process):
            self.stop()
            return
        try:
            selected = active_release_id()
        except (OSError, ValueError):
            selected = None
        if self.process is not None:
            if _leader_exited(self.process):
                _sweep_crashed_group(self.process, "Orch Watch")
                uptime = now - self.started_at if self.started_at is not None else None
                self.process = None
                self.started_at = None
                self.backoff = self._next_backoff(uptime)
                self.retry_at = now + self.backoff
                log(f"Orch Watch exited; restart in {self.backoff}s (bounded backoff)")
            elif selected is not None and selected == self.release_id:
                return
            else:
                # A release change (including rollback) recycles only this
                # worker and starts the next one immediately and fresh.
                self.stop()
                self.retry_at = now
        if selected is None or now < self.retry_at:
            return
        self.retry_at = now + self.backoff
        try:
            self.process = subprocess.Popen(["/usr/sbin/gosu", "devshell", "/data/home/.local/bin/orch", "t3-watch", "--supervised"], cwd="/", env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            self.started_at = now
            self.release_id = selected
            log("Orch Watch worker started (delivery still gated by Orch)")
        except OSError as exc:
            self.backoff = self._next_backoff(None)
            self.retry_at = now + self.backoff
            log(f"Orch Watch launch failed ({type(exc).__name__}); retry in {self.backoff}s")

    def _next_backoff(self, uptime):
        if uptime is not None and uptime >= ORCH_WATCH_BACKOFF_RESET_SECONDS:
            self.failures = 0
        delay = min(ORCH_WATCH_RETRY_SECONDS * (2 ** min(self.failures, 5)), ORCH_WATCH_MAX_BACKOFF_SECONDS)
        self.failures = min(self.failures + 1, 5)
        return delay

    def stop(self):
        if self.process is not None:
            terminate([self.process])
        self.process = None
        self.release_id = None
        self.started_at = None
        self.backoff = ORCH_WATCH_RETRY_SECONDS
        self.failures = 0


TUNNEL_RETRY_SECONDS = 15


class TunnelSupervisor:
    """Outbound tunnel is recovery-adjacent; keep shell up and retry on failure."""

    def __init__(self, env: dict[str, str], *, user: str = "tunnel", args: tuple[str, ...] = ()):
        self.env = env
        self.user = user
        self.args = args
        self.process = None
        self.retry_at = 0.0

    def tick(self, now: float) -> None:
        if self.process is not None:
            if not _leader_exited(self.process):
                return
            reaped = _sweep_crashed_group(self.process, "tunnel-client")
            code = _exit_status_text(self.process)
            self.process = None
            outcome = "swept" if reaped else "abandoned"
            log(f"tunnel-client exited ({code}); process group {outcome} before restart "
                f"in {TUNNEL_RETRY_SECONDS}s")
            self.retry_at = now + TUNNEL_RETRY_SECONDS
        if now < self.retry_at:
            return
        self.retry_at = now + TUNNEL_RETRY_SECONDS
        try:
            # Own session/process group so stop() can signal tunnel-client and
            # any descendants without touching the launcher's group.
            self.process = subprocess.Popen(
                ["gosu", self.user, "/usr/local/bin/tunnel-client", "run", *self.args],
                env=self.env, cwd="/", start_new_session=True,
            )
            log("starting outbound MCP tunnel")
        except OSError as exc:
            log(f"tunnel-client launch failed ({type(exc).__name__}); retry scheduled")

    def stop(self) -> None:
        if self.process is None:
            return
        terminate([self.process])
        self.process = None


ORCH_MCP_RETRY_SECONDS = 15


class OrchMcpSupervisor:
    """Optional native Orch Streamable HTTP endpoint for the independent tunnel."""

    def __init__(self, enabled: bool, env: dict[str, str]):
        self.enabled = enabled
        self.env = env
        self.process = None
        self.retry_at = 0.0
        self.release_id = None

    def tick(self, now: float) -> None:
        if not self.enabled:
            return
        from orch_web_runtime import active_release_id
        try:
            selected = active_release_id()
        except (OSError, ValueError):
            selected = None
        if self.process is not None:
            if _leader_exited(self.process):
                _sweep_crashed_group(self.process, "orch-mcp")
                code = _exit_status_text(self.process)
                self.process = None
                self.release_id = None
                log(f"Orch MCP endpoint exited ({code}); retry scheduled")
                self.retry_at = now + ORCH_MCP_RETRY_SECONDS
            elif selected == self.release_id:
                return
            else:
                self.stop()
                self.retry_at = now
                log("Orch MCP endpoint: activated release changed")
        if now < self.retry_at:
            return
        self.retry_at = now + ORCH_MCP_RETRY_SECONDS
        if selected is None:
            log("Orch MCP endpoint: no valid activated release; retry scheduled")
            return
        try:
            self.process = subprocess.Popen(
                ["gosu", "devshell", "/data/home/.local/bin/orch", "mcp",
                 "--unix-socket", "/data/orch-mcp/orch.sock", "--socket-group", "orch-mcp"],
                env=self.env, cwd="/", start_new_session=True,
            )
            self.release_id = selected
            log("starting optional native Orch MCP endpoint")
        except OSError as exc:
            log(f"Orch MCP endpoint launch failed ({type(exc).__name__}); retry scheduled")

    def stop(self) -> None:
        if self.process is not None:
            terminate([self.process])
            self.process = None
            self.release_id = None


class RelayShellSupervisor:
    """Relay-shell is supervised independently; its death is not fatal.

    The launcher keeps tunnel, T3, cron and web running across relay-shell
    runtime exits, restarting the shell with bounded exponential backoff
    (reset after sustained uptime). The event log distinguishes three exit
    kinds: (a) relay-shell crashed or was signaled externally, (b)
    supervisor-requested stop, and (c) process-wide shutdown (the launcher
    itself received SIGTERM/SIGINT and sets STOP).
    """

    def __init__(self, env: dict[str, str]):
        self.env = env
        self.process = None
        self.started_at = None
        self.ready = False
        self.ready_at = None
        self.startup_stop_deadline = None
        self.startup_timed_out = False
        self.stop_requested = False
        self.retry_at = 0.0
        self.backoff = RELAY_RETRY_SECONDS
        self.failures = 0
        self.listener_note = None

    def _listener_verified(self) -> bool:
        """Port open AND held by the child's own session. Only a verified
        listener may mark the relay ready; an unverified one is logged (once
        per distinct reason) and leaves the startup timeout running."""
        if not is_listening():
            self.listener_note = None
            return False
        owned, why = supervised_listener_ownership(PORT, self.process.pid)
        if owned:
            self.listener_note = None
            return True
        if why != self.listener_note:
            self.listener_note = why
            log(f"relay-shell not ready: {why}")
        return False

    def spawn_command(self) -> list[str]:
        return [*relay_wrapper_command(), "--", "gosu", "devshell", "relay-shell"]

    def spawn_env(self) -> dict[str, str]:
        # Belt and braces: shell env is sanitized upstream, but relay-shell
        # must never see tunnel or control-plane credentials even if callers
        # hand us a wider dict.
        denied = {
            "SUPERVISOR_TOKEN", "HASSIO_TOKEN", "GH_TOKEN", "GITHUB_TOKEN",
            "CONTROL_PLANE_API_KEY", "CONTROL_PLANE_TUNNEL_ID",
            "ORCH_WEB_PASSWORD", "ORCH_WEB_TAILSCALE_PEER",
            "ORCH_WEB_TAILSCALE_LOGINS",
        }
        env = {k: v for k, v in self.env.items() if k not in denied}
        env["RELAY_SIGNAL_PROVENANCE"] = str(RELAY_SIGNAL_PROVENANCE_FILE)
        return env

    def tick(self, now: float) -> None:
        if self.stop_requested:
            return
        if self.process is not None:
            code = self.process.poll()
            if code is None:
                if self.startup_timed_out:
                    # Do not block the shared supervisor waiting for termination.
                    # The wrapper gets its normal child-shutdown grace first.
                    if self.startup_stop_deadline is not None and now >= self.startup_stop_deadline:
                        _killpg_logged(self.process.pid, signal.SIGKILL, "relay-shell")
                        self.startup_stop_deadline = None
                        append_relay_event({"event": "startup-stop-escalated", "pid": self.process.pid})
                    return
                if not self.ready:
                    if self._listener_verified():
                        self.ready = True
                        self.ready_at = now
                        append_relay_event({"event": "ready", "pid": self.process.pid})
                        log("relay-shell ready (MCP endpoint listening)")
                    elif self.started_at is not None and now - self.started_at >= RELAY_START_TIMEOUT_SECONDS:
                        self.startup_timed_out = True
                        self.startup_stop_deadline = now + RELAY_STOP_GRACE_SECONDS + 5
                        append_relay_event({"event": "startup-timeout", "pid": self.process.pid,
                                            "uptime_seconds": now - self.started_at})
                        log("relay-shell startup readiness timeout; recycling without stopping other children")
                        try:
                            self.process.send_signal(signal.SIGTERM)
                        except ProcessLookupError:
                            pass
                        except OSError as exc:
                            log(f"relay-shell SIGTERM failed ({type(exc).__name__}); KILL deadline stays armed")
                return
            self._on_exit(now, code)
        if now < self.retry_at:
            return
        try:
            self.process = subprocess.Popen(
                self.spawn_command(), cwd="/data/workspace", env=self.spawn_env(),
                stdin=subprocess.DEVNULL, start_new_session=True,
            )
            self.started_at = now
            self.ready_at = None
            self.listener_note = None
            self.startup_timed_out = False
            self.startup_stop_deadline = None
            self.retry_at = now + self.backoff
            append_relay_event({
                "event": "spawn", "pid": self.process.pid, "backoff_seconds": self.backoff})
            log(f"relay-shell started (supervised; backoff {self.backoff}s)")
        except OSError as exc:
            self.process = None
            self.backoff = self._next_backoff(None)
            self.retry_at = now + self.backoff
            append_relay_event({"event": "launch-failed", "error_type": type(exc).__name__})
            log(f"relay-shell launch failed ({type(exc).__name__}); retry scheduled")

    def _next_backoff(self, ready_uptime: float | None) -> int:
        if ready_uptime is not None and ready_uptime >= RELAY_BACKOFF_RESET_SECONDS:
            self.failures = 0
        delay = min(RELAY_RETRY_SECONDS * (2 ** min(self.failures, 5)), RELAY_MAX_BACKOFF_SECONDS)
        self.failures = min(self.failures + 1, 5)
        return delay

    def _on_exit(self, now: float, code: int) -> None:
        pid = self.process.pid
        started = self.started_at
        ready = self.ready
        ready_uptime = now - self.ready_at if self.ready_at is not None else None
        startup_timed_out = self.startup_timed_out
        self.process = None
        self.ready = False
        self.ready_at = None
        self.startup_timed_out = False
        self.startup_stop_deadline = None
        uptime = now - started if started is not None else None
        delay = self._next_backoff(ready_uptime)
        self.backoff = delay
        self.retry_at = now + delay
        if self.stop_requested:
            append_relay_event({
                "event": "supervisor-stop", "pid": pid, "exit_code": code,
                "uptime_seconds": uptime})
            log(f"relay-shell stopped (supervisor request; exit {code})")
            return
        ended_unix = time.time()
        started_unix = ended_unix - uptime if uptime is not None else None
        if startup_timed_out:
            record = build_relay_outage_record(
                pid=pid, exit_code=code if code >= 0 else None,
                signal_number=-code if code < 0 else None,
                started_at_unix=started_unix, ended_at_unix=ended_unix,
                supervisor_request=True, startup_timeout=True, retry_in_seconds=delay)
            append_relay_event({"event": "startup-timeout-exit", "pid": pid,
                                "exit_code": code, "retry_in_seconds": delay})
            write_relay_outage_record(record)
            log(f"relay-shell startup timeout resolved (exit {code}); retry in {delay}s")
        elif code < 0:
            signo = -code
            provenance = read_signal_provenance()
            # Ignore stale provenance from a previous wrapper/process lifetime.
            started_unix_for_guard = ended_unix - uptime if uptime is not None else None
            if provenance and (
                provenance.get("wrapper_pid") != pid
                or provenance.get("signal_number") != signo
                or (isinstance(started_unix_for_guard, (int, float))
                    and isinstance(provenance.get("received_at_unix"), (int, float))
                    and provenance["received_at_unix"] < started_unix_for_guard - 2)
            ):
                provenance = None
            record = build_relay_outage_record(
                pid=pid, signal_number=signo, provenance=provenance,
                started_at_unix=started_unix, ended_at_unix=ended_unix,
                supervisor_request=False, ready=ready, retry_in_seconds=delay)
            append_relay_event({"event": "external-signal", **{
                key: record[key] for key in (
                    "pid", "signal_number", "signal", "sender_pid", "sender_uid",
                    "si_code", "siginfo_available", "retry_in_seconds")}})
            write_relay_outage_record(record)
            log(
                f"relay-shell killed by {record['signal']} (signal {signo}); "
                f"sender pid={record['sender_pid']} uid={record['sender_uid']}; "
                f"other children keep running; restart in {delay}s")
        else:
            record = build_relay_outage_record(
                pid=pid, exit_code=code, started_at_unix=started_unix,
                ended_at_unix=ended_unix, supervisor_request=False, ready=ready,
                retry_in_seconds=delay)
            append_relay_event({"event": "crash", **{
                key: record[key] for key in (
                    "pid", "exit_code", "retry_in_seconds")}})
            write_relay_outage_record(record)
            log(f"relay-shell exited ({code}); other children keep running; retry in {delay}s")

    def stop(self) -> None:
        self.stop_requested = True
        if self.process is None:
            return
        p = self.process
        _killpg_logged(p.pid, signal.SIGTERM, "relay-shell")
        try:
            p.wait(timeout=_shutdown_clamp(RELAY_STOP_GRACE_SECONDS + 5))
        except subprocess.TimeoutExpired:
            _killpg_logged(p.pid, signal.SIGKILL, "relay-shell")
            try:
                p.wait(timeout=_shutdown_clamp(POST_KILL_WAIT_SECONDS, SHUTDOWN_REAP_FLOOR_SECONDS))
            except subprocess.TimeoutExpired:
                log("relay-shell did not exit after SIGKILL; abandoning it")
        code = p.returncode if isinstance(p.returncode, int) else None
        self.process = None
        self.ready = False
        self.ready_at = None
        append_relay_event({"event": "supervisor-stop", "pid": p.pid, "exit_code": code})
        log(f"relay-shell stopped (supervisor request; exit {code})")


def on_signal(signum: int, _frame: object) -> None:
    global STOP, LAST_SIGNAL_NUMBER, SHUTDOWN_STARTED_AT
    if not STOP:
        # First signal of this run: the global shutdown deadline starts at
        # arrival, not when the main loop notices it.
        SHUTDOWN_STARTED_AT = time.monotonic()
    STOP = True
    LAST_SIGNAL_NUMBER = signum


def main() -> int:
    global SHUTDOWN_STARTED_AT
    SHUTDOWN_STARTED_AT = None
    options = read_options()
    os.umask(0o077)
    setup_folders()
    if ensure_relay_diag_dir():
        log("relay-shell diagnostics: /data/diag (events, outage record, signal provenance)")
    else:
        log("relay-shell diagnostics unavailable; supervision continues without audit log")
    shell_env, tunnel_env, orch_tunnel_env = environments(options)
    children: list[subprocess.Popen[bytes]] = []
    t3 = T3Supervisor(options, shell_env)
    web = OrchWebSupervisor(options, shell_env)
    watch = OrchWatchSupervisor(options, shell_env)
    tunnel = TunnelSupervisor(tunnel_env)
    orch_mcp = OrchMcpSupervisor(orch_tunnel_env is not None, shell_env)
    orch_tunnel = (None if orch_tunnel_env is None else
                   TunnelSupervisor(orch_tunnel_env, user="orch-tunnel"))
    cron = CronSupervisor(options, shell_env)
    relay = RelayShellSupervisor(shell_env)
    try:
        log("checking MCP server configuration")
        subprocess.run(["gosu", "devshell", "relay-shell", "--check-config"],
                       cwd="/data/workspace", env=shell_env, check=True, timeout=30)
        log("starting shell MCP on loopback (supervised)")
        relay.tick(time.monotonic())
        deadline = time.monotonic() + 10.0
        while not STOP and not relay.ready and time.monotonic() < deadline:
            relay.tick(time.monotonic())
            time.sleep(0.1)
        if not relay.ready:
            # A shell that is not (yet) up no longer aborts the launcher:
            # supervision keeps retrying with backoff while the tunnel,
            # T3, cron and web continue independently.
            log("relay-shell not ready at startup; supervision keeps retrying")
        log("workspace: /data/workspace; gh credentials: /data/home/.config/gh")
        while not STOP:
            now = time.monotonic()
            t3.tick(now)
            watch.tick(now, t3)
            web.tick(now)
            orch_mcp.tick(now)
            if orch_tunnel is not None:
                orch_tunnel.tick(now)
            tunnel.tick(now)
            cron.tick(now)
            relay.tick(now)
            time.sleep(0.5)
        if LAST_SIGNAL_NUMBER is not None:
            append_relay_event({
                "event": "process-wide-shutdown",
                "signal_number": LAST_SIGNAL_NUMBER,
                "signal": signal_name(LAST_SIGNAL_NUMBER),
            })
            log(f"launcher received {signal_name(LAST_SIGNAL_NUMBER)}; shutting down")
        return 0
    finally:
        if STOP:
            # Covers STOP set without on_signal; keeps an earlier stamp.
            begin_shutdown()
        try:
            if orch_tunnel is not None:
                orch_tunnel.stop()
        finally:
            try:
                orch_mcp.stop()
            finally:
                try:
                    tunnel.stop()
                finally:
                    try:
                        web.stop()
                    finally:
                        try:
                            watch.stop()
                        finally:
                            try:
                                t3.stop()
                            finally:
                                try:
                                    cron.stop()
                                finally:
                                    try:
                                        relay.stop()
                                    finally:
                                        terminate(children)


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--prepare-devshell-home":
        prepare_devshell_home(Path(sys.argv[2]), Path(sys.argv[3]))
        sys.exit(0)
    if len(sys.argv) == 4 and sys.argv[1] == "--relay-listener-owner":
        print(json.dumps(listener_ownership(int(sys.argv[2]), int(sys.argv[3]))))
        sys.exit(0)
    if len(sys.argv) >= 2 and sys.argv[1] == "--relay-wrapper":
        args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
        sys.exit(relay_wrapper_main(args))
    if len(sys.argv) >= 2 and sys.argv[1] == "--relay-diagnostics":
        sys.exit(print_relay_diagnostics())
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    try:
        sys.exit(main())
    except (RuntimeError, OSError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired) as exc:
        log(f"startup failed: {exc}")
        sys.exit(1)
