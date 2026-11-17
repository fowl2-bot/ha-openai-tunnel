"""WSL Bash watcher tests, without tmux or Windows."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


WATCH = Path(__file__).resolve().parents[1] / "wslc/watch-wsl.sh"


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        bin_path = Path(self.tmp.name) / "bin"
        bin_path.mkdir()
        tmux = bin_path / "tmux"
        tmux.write_text(
            "#!/usr/bin/env bash\n"
            "set -e\n"
            '[[ "$1" = -S ]] && shift 2\n'
            'case "$1" in\n'
            '  list-sessions)\n'
            '    [[ "${EMPTY_SESSIONS:-}" != 1 ]] || exit 1\n'
            '    printf "workspace\\ncarplay\\nverification\\n"\n'
            '    ;;\n'
            '  has-session) [[ "$3" != "=missing" ]] ;;\n'
            '  attach-session) printf "ATTACH %s\\n" "$*";;\n'
            '  *) exit 3;;\n'
            'esac\n'
        )
        tmux.chmod(0o755)
        self.env = {
            **os.environ,
            "HOME": self.tmp.name,
            "PATH": str(bin_path) + os.pathsep + os.environ["PATH"],
        }

    def call(self, session, mode="readonly"):
        return subprocess.run(
            ["bash", str(WATCH), session, mode],
            text=True,
            capture_output=True,
            env=self.env,
            timeout=6,
        )

    def test_dashboard_invokes_installed_binary_in_current_terminal(self):
        binary = Path(self.tmp.name) / ".local/share/dev-shell-mcp-native/bin/tmuxwatch-0.10.3"
        binary.parent.mkdir(parents=True)
        binary.write_text("#!/bin/sh\nprintf 'MOCK tmuxwatch: %s\\n' \"$*\"\n")
        binary.chmod(0o755)
        outcome = self.call("--dashboard")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertIn("MOCK tmuxwatch: --interval 1s", outcome.stdout)
        self.assertNotIn("--tmux", outcome.stdout)
        self.assertIn("--interval 1s", outcome.stdout)
        # tmuxwatch uses the standard TMUX variable to discover our custom socket.
        # Its child process inherits this env, without a wrapper or a new server.
        self.assertEqual(outcome.returncode, 0)

    def test_list(self):
        outcome = self.call("--list")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertEqual(outcome.stdout.splitlines(), ["workspace", "carplay", "verification"])

    def test_named_readonly(self):
        outcome = self.call("carplay")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertIn("ATTACH attach-session -r -t =carplay", outcome.stdout)

    def test_named_writable(self):
        outcome = self.call("verification", mode="writable")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertIn("ATTACH attach-session -t =verification", outcome.stdout)

    def test_nonexistent_session(self):
        outcome = self.call("missing")
        self.assertEqual(outcome.returncode, 1)
        self.assertIn("Run watch-wsl.cmd -List", outcome.stderr)

    def test_no_sessions(self):
        self.env["EMPTY_SESSIONS"] = "1"
        outcome = self.call("--list")
        self.assertEqual(outcome.returncode, 1)
        self.assertIn("No tmux sessions found", outcome.stderr)


if __name__ == "__main__":
    unittest.main()
