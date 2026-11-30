"""Native Supervisor hot-backup hooks. No backup format or file copying.

Root-only transient handshake with the existing T3 supervisor.
Never resume a paused T3 based on a timer: an archive may still be running.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
import fcntl
import os
from pathlib import Path
import signal
import shutil
import sqlite3
import sys
import time
import uuid

CONTROL = Path("/run/dev-shell-backup")
DB = Path("/data/home/.t3/userdata/statev2.sqlite")
DATA = Path("/data")
DEV_UID = 10001
GIB = 1024**3
# Supervisor exports a locally built image to a temporary tar, then writes
# it into the outer backup. No Docker socket is exposed to this app, so
# budget conservatively for two copies of an estimated image export.
IMAGE_EXPORT_ALLOWANCE = 2 * GIB
FREE_SPACE_RESERVE = GIB
# Kept identical to the manifest by a unit test. Directory exclusions avoid
# the Supervisor Path.match() recursive-glob pitfall.
EXCLUDED_DIRS = frozenset({
    "workspace/v851se-yocto-cache/sstate-cache",
    "home/.rustup/toolchains",
    "home/.rustup/downloads",
    "home/.rustup/tmp",
    "home/.cargo/registry/cache",
    "home/.cargo/registry/src",
    "home/.cargo/registry/index",
    "home/.cache/uv",
    "home/.t3/caches",
})
# v0.1.12 schema. Unknown schema/status is a refusal, not an idle result.
TERMINAL = {
    "orchestration_v2_projection_runs": ("completed", "failed", "cancelled", "interrupted"),
    "orchestration_v2_projection_run_attempts": ("completed", "failed", "cancelled", "interrupted"),
    "orchestration_v2_projection_provider_turns": ("completed", "failed", "cancelled", "interrupted"),
    "orchestration_v2_projection_runtime_requests": ("resolved", "cancelled"),
}


def t3_idle(db: Path = DB) -> bool:
    try:
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
            conn.execute("BEGIN")
            for table, statuses in TERMINAL.items():
                placeholders = ",".join("?" for _ in statuses)
                if conn.execute(
                    f"SELECT 1 FROM {table} WHERE status IS NULL OR status NOT IN ({placeholders}) LIMIT 1",
                    statuses,
                ).fetchone():
                    return False
            # Additional launch/workflow or legacy active session state is not
            # understood by this hook; reject rather than interrupt it.
            for table in ("orchestration_v2_thread_launch_workflows", "workflow_runs"):
                if conn.execute(f"SELECT 1 FROM {table} WHERE status IS NULL OR status NOT IN ('completed','failed','cancelled','interrupted') LIMIT 1").fetchone():
                    return False
            if conn.execute("SELECT 1 FROM projection_thread_sessions WHERE active_turn_id IS NOT NULL LIMIT 1").fetchone():
                return False
        return True
    except (OSError, sqlite3.Error, ValueError):
        return False


def estimate_selected_bytes(data: Path = DATA) -> int:
    """Estimate the uncompressed selected tar data, without reading contents."""
    size = 0

    def walk_error(exc):
        raise exc

    for root, dirs, files in os.walk(data, followlinks=False, onerror=walk_error):
        parent = Path(root)
        dirs[:] = [name for name in dirs
                   if (parent / name).relative_to(data).as_posix() not in EXCLUDED_DIRS]
        for name in dirs + files:
            path = parent / name
            if path.relative_to(data).as_posix() in EXCLUDED_DIRS:
                continue
            info = path.lstat()
            size += ((info.st_size + 511) // 512 + 2) * 512
    return size


def required_free_bytes(selected_bytes: int) -> int:
    # Pinned SecureTar streams the inner tar into the outer backup, so
    # only the local image export needs a second on-disk copy. Allow 10%
    # for tar/encryption/compression overhead and keep 1 GiB unallocated.
    peak = selected_bytes + 2 * IMAGE_EXPORT_ALLOWANCE
    return peak + (peak + 9) // 10 + FREE_SPACE_RESERVE


def check_space(data: Path = DATA) -> int:
    """Refuse only when the estimated peak footprint cannot fit."""
    size = estimate_selected_bytes(data)
    required = required_free_bytes(size)
    # Refresh free space after walking the tree. No assumed compression
    # ratio; this is a guardrail, not a reservation of Supervisor storage.
    available = shutil.disk_usage(data).free
    if available < required:
        raise RuntimeError(
            f"insufficient free disk space for native backup: "
            f"estimated requirement {required / GIB:.2f} GiB, "
            f"available {available / GIB:.2f} GiB"
        )
    return size


def process_stopped(pid: int, proc: Path = Path("/proc")) -> bool:
    """Confirm all dispatcher threads have reached the Linux group stop."""
    try:
        tasks = list((proc / str(pid) / "task").iterdir())
        return bool(tasks) and all(
            next(line.split()[1] for line in (task / "status").read_text().splitlines()
                 if line.startswith("State:")) == "T"
            for task in tasks
        )
    except (OSError, StopIteration, IndexError):
        return False


def process_tree(proc: Path = Path("/proc")) -> dict[int, tuple[int, int, int]]:
    """PID -> (real UID, parent PID, start time). Exiting processes are harmless."""
    tree = {}
    for p in proc.iterdir():
        if not p.name.isdecimal():
            continue
        try:
            uid = int(next(line.split()[1] for line in (p / "status").read_text().splitlines() if line.startswith("Uid:")))
            fields = (p / "stat").read_text().rsplit(")", 1)[1].split()
            if fields[0] != "Z":
                tree[int(p.name)] = (uid, int(fields[1]), int(fields[19]))
        except (FileNotFoundError, ProcessLookupError):
            continue
    return tree


def descendants(root: int, tree: dict[int, tuple[int, int, int]]) -> set[int]:
    result = {root}
    while True:
        children = {pid for pid, (_, parent, _) in tree.items() if parent in result}
        if children <= result:
            return result
        result |= children


class Pause:
    """Bounded, reversible Linux process-tree pause using PID file descriptors.

    The container owns these processes. Never signal arbitrary shell jobs or
    previously stopped processes, and never signal a recycled numeric PID.
    Freeze parents before children, then repeat the inventory until stable.
    """
    def __init__(self):
        self.fds: dict[int, int] = {}
        self.identities: dict[int, tuple[int, int, int]] = {}

    def stop(self, pid: int, deadline: float,
             expected: tuple[int, int, int] | None = None) -> bool:
        if pid in self.fds:
            return self.matches(pid) and process_stopped(pid)
        expected = expected if expected is not None else process_tree().get(pid)
        if expected is None or process_stopped(pid):
            return False
        fd = os.pidfd_open(pid)
        try:
            # Bind the descriptor to the process observed in the inventory.
            # Do not signal a PID that was recycled after that inventory.
            if process_tree().get(pid) != expected:
                os.close(fd)
                return False
            signal.pidfd_send_signal(fd, signal.SIGSTOP)
        except BaseException:
            os.close(fd)
            raise
        self.fds[pid] = fd
        self.identities[pid] = expected
        while time.monotonic() < deadline:
            if self.matches(pid) and process_stopped(pid):
                return True
            time.sleep(.025)
        return False

    def matches(self, pid: int) -> bool:
        return pid in self.identities and process_tree().get(pid) == self.identities[pid]

    def tree(self, root: int, deadline: float) -> bool:
        if not self.stop(root, deadline):
            return False
        while time.monotonic() < deadline:
            tree = process_tree()
            if root not in tree:
                return False
            owned = descendants(root, tree)
            if any(tree[pid][0] != DEV_UID for pid in owned):
                return False
            if owned <= self.fds.keys():
                return all(tree[pid] == self.identities[pid] and process_stopped(pid) for pid in owned)
            # Only a child of a confirmed paused parent can be the next stop.
            for pid in sorted(owned - self.fds.keys()):
                if tree[pid][1] in self.fds and not self.stop(pid, deadline, tree[pid]):
                    return False
        return False

    def resume(self) -> None:
        # Children first; parent admission resumes last. Try every process
        # even if an unexpected error occurs, and retain failed descriptors.
        failure = None
        for pid, fd in reversed(list(self.fds.items())):
            try:
                signal.pidfd_send_signal(fd, signal.SIGCONT)
            except ProcessLookupError:
                pass
            except OSError as exc:
                failure = exc
                continue
            os.close(fd)
            del self.fds[pid]
            del self.identities[pid]
        if failure is not None:
            raise failure


def devshell_idle(relay_pid: int, t3_pid: int | None) -> bool:
    tree = process_tree()
    if tree.get(relay_pid, (None,))[0] != DEV_UID:
        return False
    allowed = {relay_pid}
    if t3_pid is not None:
        if tree.get(t3_pid, (None,))[0] != DEV_UID:
            return False
        allowed |= descendants(t3_pid, tree)
    return all(uid != DEV_UID or pid in allowed
               for pid, (uid, _, _) in tree.items())


def all_writers_paused(pause: Pause) -> bool:
    return all(identity[0] != DEV_UID or
               (pause.identities.get(pid) == identity and process_stopped(pid))
               for pid, identity in process_tree().items())


@contextmanager
def state_lock(control: Path):
    control.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(control / "lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def request_state(control: Path = CONTROL) -> tuple[str, str] | None:
    try:
        token, status = (control / "hold").read_text().split()
        if status not in ("pending", "paused", "ready", "busy"):
            raise RuntimeError("invalid backup state")
        return token, status
    except FileNotFoundError:
        return None


def write_state(control: Path, token: str, status: str) -> None:
    # Caller holds state_lock; readers always see the old or new whole record.
    temporary = control / "hold.tmp"
    temporary.write_text(f"{token} {status}\n")
    os.replace(temporary, control / "hold")


def prepare(control: Path = CONTROL, timeout: float = 30, validate=None) -> str:
    token = uuid.uuid4().hex
    try:
        with state_lock(control):
            if request_state(control) is not None:
                raise FileExistsError("backup already active")
            write_state(control, token, "pending")
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            state = request_state(control)
            if state == (token, "paused"):
                if validate is not None:
                    validate()
                with state_lock(control):
                    if request_state(control) != (token, "paused"):
                        raise RuntimeError("backup hold lost during validation")
                    write_state(control, token, "ready")
                return token
            if state != (token, "pending"):
                raise RuntimeError("services busy or not safe to back up")
            time.sleep(.2)
        raise RuntimeError("backup pause not acknowledged")
    except BaseException:
        release(control, token)
        raise


def release(control: Path, token: str) -> bool:
    """Release only the generation owned by the caller, including timeout."""
    with state_lock(control):
        state = request_state(control)
        if state is None or state[0] != token:
            return False
        (control / "hold").unlink()
        return True


def acknowledge(control: Path, token: str, result: str) -> bool:
    if result not in ("paused", "busy"):
        raise ValueError("invalid acknowledgement")
    with state_lock(control):
        if request_state(control) != (token, "pending"):
            return False
        write_state(control, token, result)
        return True


def native_post(control: Path = CONTROL) -> None:
    """Supervisor serializes its native pre/archive/post operation.

    There is no backup ID in the native post-hook interface. Only the
    Supervisor may invoke this entry point, once for a completed pre-hook.
    Explicit recovery and all asynchronous cleanup must use a scoped token.
    """
    state = request_state(control)
    if state is None:
        return
    token, status = state
    if status != "ready":
        raise RuntimeError("refusing post for an unacknowledged backup")
    release(control, token)


def main() -> int:
    os.umask(0o077)
    def interrupted(_signum, _frame):
        raise SystemExit(1)
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        if sys.argv[1:] == ["pre"]:
            prepare(validate=check_space)
        elif sys.argv[1:] == ["post"]:
            native_post()
        elif sys.argv[1:] == ["idle"]:
            return 0 if t3_idle() else 1
        elif len(sys.argv) == 3 and sys.argv[1] == "recover":
            if not release(CONTROL, sys.argv[2]):
                raise RuntimeError("backup generation not found")
        else:
            raise RuntimeError("usage: backup_hook.py pre|post|recover TOKEN")
        return 0
    except (RuntimeError, OSError) as exc:
        print(f"dev-shell backup: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
