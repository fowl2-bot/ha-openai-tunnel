"""Watcher selection tests without requiring tmux or Windows."""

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
            '    if [[ "${2:-}" = -F ]]; then printf "workspace\\ncarplay\\nverification\\n"; fi\n'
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

    def call(self, session="--select", mode="readonly", action="watch", input_text=""):
        return subprocess.run(
            ["bash", str(WATCH), session, mode, action],
            input=input_text,
            text=True,
            capture_output=True,
            env=self.env,
            timeout=6,
        )

    def test_list(self):
        outcome = self.call(action="list")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertIn("1) workspace", outcome.stdout)
        self.assertIn("2) carplay", outcome.stdout)
        self.assertIn("3) verification", outcome.stdout)
        self.assertNotIn("ATTACH", outcome.stdout)

    def test_picker_readonly(self):
        outcome = self.call(input_text="2\n")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertIn("ATTACH attach-session -r -t =carplay", outcome.stdout)

    def test_named_writable(self):
        outcome = self.call(session="verification", mode="writable")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertIn("ATTACH attach-session -t =verification", outcome.stdout)

    def test_cancel(self):
        outcome = self.call(input_text="q\n")
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertNotIn("ATTACH", outcome.stdout)

    def test_nonexistent_session(self):
        outcome = self.call(session="missing")
        self.assertEqual(outcome.returncode, 1)
        self.assertIn("Run watch-wsl.cmd -List", outcome.stderr)

    def test_no_sessions(self):
        self.env["EMPTY_SESSIONS"] = "1"
        outcome = self.call(action="list")
        self.assertEqual(outcome.returncode, 1)
        self.assertIn("No tmux sessions found", outcome.stderr)


if __name__ == "__main__":
    unittest.main()
