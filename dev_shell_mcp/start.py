#!/opt/devshell/venv/bin/python
"""Launch the shell and tunnel, optionally supervising T3 independently."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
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
ORCH_WEB_RETRY_SECONDS = 15
CRON_JOBS_FILE = Path("/data/cron/jobs.crontab")
CRON_LOCKS_DIR = Path("/data/cron/locks")
CRON_RETRY_SECONDS = 15
CRON_WRAPPER = "/usr/local/bin/cron-job-run"
CRON_BIN = "/usr/sbin/cron"
# Cron jobs never inherit the daemon environment; only these variables are
# forwarded into the installed crontab header.
CRON_ENV_ALLOW = frozenset({"PATH", "LANG", "LC_ALL", "TZ"})
CRON_NAME_DIRECTIVE = "# cron-name:"
CRON_OVERLAP_DIRECTIVE = "# cron-overlap:"
CRON_NAME_SAFE = re.compile(r"[A-Za-z0-9._-]{1,64}")
CRON_ENV_LINE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*[ \t]*=")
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
    for key in ("T3_AUTOSTART", "T3_NETWORK", "CRON_AUTOSTART"):
        value = content.get(key, False)
        if isinstance(value, bool):
            options[key] = str(value).lower()
        elif isinstance(value, str) and value.lower() in ("true", "false"):
            options[key] = value.lower()
        else:
            raise RuntimeError(f"{key} must be true or false")
    if options["T3_NETWORK"] == "true" and options["T3_AUTOSTART"] != "true":
        raise RuntimeError("T3_NETWORK requires T3_AUTOSTART")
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
        subprocess.run(["/usr/bin/crontab", "-u", "devshell", tmp],
                       check=True, timeout=15,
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


def environments(options: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    base = {key: value for key, value in os.environ.items() if key not in {
        "SUPERVISOR_TOKEN", "HASSIO_TOKEN", "GH_TOKEN", "GITHUB_TOKEN",
        "CONTROL_PLANE_API_KEY", "CONTROL_PLANE_TUNNEL_ID",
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

    def stop(self) -> None:
        if self.process is None:
            return
        p = self.process
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            p.wait(timeout=T3_SHUTDOWN_SECONDS)
        except subprocess.TimeoutExpired:
            log("T3 shutdown grace expired; killing process group")
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
        self.process = None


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
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait()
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
            code = self.process.poll()
            if code is None:
                if selected == self.release_id:
                    return
                # Activation (including rollback) restarts only this worker.
                self.stop()
                self.retry_at = now
                log("Orch Web: activated release changed")
            else:
                log(f"Orch Web exited ({code}); retry scheduled")
                self.process = None
                self.retry_at = now + ORCH_WEB_RETRY_SECONDS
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



TUNNEL_RETRY_SECONDS = 15


class TunnelSupervisor:
    """Outbound tunnel is recovery-adjacent; keep shell up and retry on failure."""

    def __init__(self, env: dict[str, str]):
        self.env = env
        self.process = None
        self.retry_at = 0.0

    def tick(self, now: float) -> None:
        if self.process is not None:
            code = self.process.poll()
            if code is None:
                return
            log(f"tunnel-client exited ({code}); retry in {TUNNEL_RETRY_SECONDS}s")
            self.process = None
            self.retry_at = now + TUNNEL_RETRY_SECONDS
        if now < self.retry_at:
            return
        self.retry_at = now + TUNNEL_RETRY_SECONDS
        try:
            self.process = subprocess.Popen(
                ["gosu", "tunnel", "/usr/local/bin/tunnel-client", "run"],
                env=self.env, cwd="/",
            )
            log("starting outbound MCP tunnel")
        except OSError as exc:
            log(f"tunnel-client launch failed ({type(exc).__name__}); retry scheduled")

    def stop(self) -> None:
        if self.process is None:
            return
        terminate([self.process])
        self.process = None

def on_signal(_signum: int, _frame: object) -> None:
    global STOP
    STOP = True


def main() -> int:
    options = read_options()
    os.umask(0o077)
    setup_folders()
    shell_env, tunnel_env = environments(options)
    children: list[subprocess.Popen[bytes]] = []
    t3 = T3Supervisor(options, shell_env)
    web = OrchWebSupervisor(options, shell_env)
    tunnel = TunnelSupervisor(tunnel_env)
    cron = CronSupervisor(options, shell_env)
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

        log("workspace: /data/workspace; gh credentials: /data/home/.config/gh")
        while not STOP:
            now = time.monotonic()
            t3.tick(now)
            web.tick(now)
            tunnel.tick(now)
            cron.tick(now)
            for process in children:
                if process.poll() is not None:
                    raise RuntimeError(f"child process exited: {process.returncode}")
            time.sleep(0.5)
        return 0
    finally:
        try:
            tunnel.stop()
        finally:
            try:
                web.stop()
            finally:
                try:
                    t3.stop()
                finally:
                    try:
                        cron.stop()
                    finally:
                        terminate(children)


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--prepare-devshell-home":
        prepare_devshell_home(Path(sys.argv[2]), Path(sys.argv[3]))
        sys.exit(0)
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    try:
        sys.exit(main())
    except (RuntimeError, OSError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired) as exc:
        log(f"startup failed: {exc}")
        sys.exit(1)
