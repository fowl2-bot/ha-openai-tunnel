"""Subprocess tests for cooperative DawnHA write locking."""

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


HELPER = Path(__file__).resolve().parents[1] / "dev_shell_mcp/ha-lock"


class HaLockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.lock_file = Path(self.temp.name) / "ha-write.lock"

    def command(self, *args, **kwargs):
        return [sys.executable, "-B", str(HELPER), "--lock-file", str(self.lock_file), *args]

    def run_command(self, *args):
        return subprocess.run(self.command(*args), capture_output=True, text=True, timeout=12)

    def test_status_and_successful_command(self):
        initial = self.run_command("status")
        self.assertEqual(initial.returncode, 0)
        self.assertEqual(initial.stdout.strip(), "unlocked")
        outcome = self.run_command(
            "run", "--session", "media-b71c", "--operation", "update test",
            "--", sys.executable, "-c", "print('ok')"
        )
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        self.assertEqual(outcome.stdout.strip(), "ok")
        self.assertEqual(self.run_command("status").stdout.strip(), "unlocked")
        self.assertEqual(json.loads(self.lock_file.read_text()), {})

    def test_busy_lock_includes_owner_and_timestamp(self):
        ready = Path(self.temp.name) / "ready"
        release = Path(self.temp.name) / "release"
        first = subprocess.Popen(
            self.command(
                "run", "--session", "media-a3f2",
                "--operation", "restart Supervisor app",
                "--", sys.executable, "-c",
                "from pathlib import Path; import time; ready = Path(" + repr(str(ready)) + "); release = Path(" + repr(str(release)) + "); ready.touch(); exec('while not release.exists(): time.sleep(0.02)')",
            ),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            for _ in range(100):
                if ready.exists():
                    break
                if first.poll() is not None:
                    self.fail(f"first lock command exited early: {first.communicate()}")
                time.sleep(0.01)
            else:
                self.fail("first lock command never entered critical section")
            status = self.run_command("status")
            self.assertEqual(status.returncode, 0)
            self.assertIn("locked: session=media-a3f2", status.stdout)
            self.assertIn("since=", status.stdout)
            self.assertIn("operation=restart Supervisor app", status.stdout)
            record = json.loads(self.lock_file.read_text())
            self.assertEqual(record["session"], "media-a3f2")
            self.assertRegex(record["since"], r"\d{4}-\d{2}-\d{2}T")

            second = self.run_command(
                "run", "--session", "media-b71c", "--operation", "parallel op",
                "--", sys.executable, "-c", "print('should not run')"
            )
            self.assertEqual(second.returncode, 75)
            self.assertIn("ha-lock busy", second.stderr)
            self.assertIn("media-a3f2", second.stderr)
            self.assertNotIn("should not run", second.stdout)

            # The helper and ordinary flock(1) contend on the same inode.
            direct_flock = subprocess.run(
                ["flock", "-n", str(self.lock_file), "true"],
                capture_output=True, text=True, timeout=5
            )
            self.assertNotEqual(direct_flock.returncode, 0)
        finally:
            release.touch()
            first.communicate(timeout=5)

    def test_nonzero_exit_code_propagates_and_releases(self):
        result = self.run_command(
            "run", "--session", "ha-failure", "--operation", "failed step",
            "--", sys.executable, "-c", "raise SystemExit(13)"
        )
        self.assertEqual(result.returncode, 13, result.stderr)
        self.assertEqual(self.run_command("status").stdout.strip(), "unlocked")

    def test_stale_metadata_is_not_mistaken_for_locked(self):
        self.lock_file.write_text(json.dumps({
            "session": "old", "since": "2026-11-17T00:00:00+00:00",
            "operation": "old operation"
        }))
        status = self.run_command("status")
        self.assertEqual(status.returncode, 0)
        self.assertIn("unlocked (stale owner information)", status.stdout)
        self.assertIn("session=old", status.stdout)


if __name__ == "__main__":
    unittest.main()
