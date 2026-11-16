"""Native WSL launcher lock regression tests (no tunnel or tmux installation required)."""

import fcntl
import os
import shutil
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path


LAUNCHER = Path(__file__).resolve().parents[1] / "wslc/start-wsl.sh"


class NativeWslLockTests(unittest.TestCase):
    def test_tmux_does_not_inherit_tunnel_lock_or_credentials(self):
        if not shutil.which("flock"):
            self.skipTest("flock is unavailable")

        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            state = home / ".local/share/dev-shell-mcp-native"
            bindir = state / "bin"
            bindir.mkdir(parents=True)
            fakebin = home / "fakebin"
            fakebin.mkdir()

            def stub(path, script):
                path.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + script)
                path.chmod(0o700)

            stub(
                fakebin / "tmux",
                """
if [[ -n "${CONTROL_PLANE_API_KEY:-}" || -n "${CONTROL_PLANE_TUNNEL_ID:-}" ]]; then
  echo 'tmux must not receive tunnel credentials' >&2
  exit 42
fi
case " $* " in
    *" has-session "*) [[ -f "$HOME/tmux-session" ]] ;;
    *" new-session "*)
        touch "$HOME/tmux-session"
        # Deliberately leave a daemon running, as a real tmux server does.
        nohup sleep 8 </dev/null >/dev/null 2>&1 &
        echo "$!" >> "$HOME/tmux-child-pids"
        ;;
    *" set-environment "*) ;;
    *" list-sessions "*) printf '$0\n' ;;
    *) echo "Unexpected tmux arguments: $*" >&2; exit 1 ;;
esac
""",
            )
            stub(bindir / "tmux-mcp-rs", "exit 0\n")
            stub(
                bindir / "tunnel-client-runtime",
                '[[ "${MCP_COMMAND:-}" == "tmux-mcp-launch" ]]\n',
            )

            env = os.environ.copy()
            env.update(
                HOME=str(home),
                PATH=f"{fakebin}:" + env["PATH"],
                CONTROL_PLANE_API_KEY="test-key",
                CONTROL_PLANE_TUNNEL_ID="test-id",
                DEV_SHELL_WSL_COMPAT_SCRIPT=str(LAUNCHER.parent / "mcp-legacy-stdio.py"),
            )

            # Simulate an old orphaned flock held by a persistent tmux daemon.
            legacy_lock = state / "tunnel.lock"
            legacy_fd = legacy_lock.open("a+b")
            fcntl.flock(legacy_fd, fcntl.LOCK_EX)
            try:
                for _ in range(2):
                    result = subprocess.run(
                        ["bash", str(LAUNCHER)],
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=20,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

                # A genuine concurrent tunnel still must be rejected.
                with (state / "tunnel-v2.lock").open("a+b") as active:
                    fcntl.flock(active, fcntl.LOCK_EX)
                    try:
                        blocked = subprocess.run(
                            ["bash", str(LAUNCHER)],
                            env=env,
                            capture_output=True,
                            text=True,
                            timeout=20,
                            check=False,
                        )
                        self.assertNotEqual(blocked.returncode, 0)
                        self.assertIn("already running", blocked.stderr)
                    finally:
                        fcntl.flock(active, fcntl.LOCK_UN)

                # A persistent daemon must not retain the *new* tunnel lock.
                self.assertEqual(
                    subprocess.run(
                        ["flock", "-n", str(state / "tunnel-v2.lock"), "true"],
                        check=False,
                    ).returncode,
                    0,
                )
            finally:
                fcntl.flock(legacy_fd, fcntl.LOCK_UN)
                legacy_fd.close()
                pids = home / "tmux-child-pids"
                if pids.exists():
                    for pid in pids.read_text().splitlines():
                        try:
                            os.kill(int(pid), signal.SIGTERM)
                        except ProcessLookupError:
                            pass


if __name__ == "__main__":
    unittest.main()
