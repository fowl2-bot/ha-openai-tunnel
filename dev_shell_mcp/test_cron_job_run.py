"""Unit tests for the cron-job-run bounded logging wrapper."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

WRAPPER = Path(__file__).with_name("cron-job-run")


class CronJobRunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log_dir = Path(self.tmp.name) / "log"
        self.env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "DEV_SHELL_CRON_LOG_DIR": str(self.log_dir),
        }

    def run_wrapper(self, name, *command, max_bytes=None):
        env = dict(self.env)
        if max_bytes is not None:
            env["DEV_SHELL_CRON_LOG_MAX_BYTES"] = str(max_bytes)
        return subprocess.run(
            ["/bin/sh", str(WRAPPER), name, *command],
            env=env, capture_output=True, text=True, timeout=120,
        )

    def log(self, name):
        return self.log_dir / f"{name}.log"

    def test_missing_name_rejected(self):
        proc = subprocess.run(["/bin/sh", str(WRAPPER)],
                              env=self.env, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 64)
        self.assertIn("missing job name", proc.stderr)

    def test_invalid_name_rejected(self):
        proc = self.run_wrapper("bad name", "/bin/true")
        self.assertEqual(proc.returncode, 64)
        self.assertIn("invalid job name", proc.stderr)
        self.assertFalse(self.log("bad name").exists())

    def test_success_logs_output_and_exit_status(self):
        proc = self.run_wrapper("ok", "/bin/sh", "-c", "echo hello; exit 0")
        self.assertEqual(proc.returncode, 0)
        content = self.log("ok").read_text()
        self.assertIn("hello", content)
        self.assertIn("start", content)
        self.assertIn("] exit 0", content)

    def test_exit_code_propagated(self):
        proc = self.run_wrapper("failing", "/bin/sh", "-c", "exit 7")
        self.assertEqual(proc.returncode, 7)
        self.assertIn("] exit 7", self.log("failing").read_text())

    def test_stderr_captured(self):
        proc = self.run_wrapper("noisy", "/bin/sh", "-c", "echo boom >&2; exit 3")
        self.assertEqual(proc.returncode, 3)
        content = self.log("noisy").read_text()
        self.assertIn("boom", content)
        self.assertIn("] exit 3", content)

    def test_chatty_job_log_bounded_within_cap_for_single_run(self):
        # Regression: a single run previously wrote ~3 MiB against a
        # 256 KiB cap because the bound was applied only between runs.
        cap = 262144
        proc = self.run_wrapper(
            "chatty", "/bin/sh", "-c",
            "dd if=/dev/zero bs=1024 count=3072 2>/dev/null",
            max_bytes=cap)
        self.assertEqual(proc.returncode, 0)
        size = self.log("chatty").stat().st_size
        self.assertLessEqual(size, cap)
        self.assertGreater(size, cap // 2)
        self.assertIn("output truncated: per-run cap reached",
                      self.log("chatty").read_text(errors="replace"))

    def test_chatty_failing_job_not_killed_and_status_recorded(self):
        cap = 65536
        proc = self.run_wrapper(
            "chatty-fail", "/bin/sh", "-c",
            "i=0; while [ \"$i\" -lt 20000 ]; do "
            "echo '0123456789012345678901234567890123456789'; "
            "i=$((i+1)); done; exit 9",
            max_bytes=cap)
        self.assertEqual(proc.returncode, 9)
        content = self.log("chatty-fail").read_text(errors="replace")
        self.assertIn("] exit 9", content)
        self.assertIn("output truncated: per-run cap reached", content)
        self.assertLessEqual(self.log("chatty-fail").stat().st_size, cap)

    def test_small_output_preserved_byte_for_byte(self):
        payload = "data with % and spaces\n"
        self.run_wrapper("exact", "/bin/sh", "-c",
                         f"printf '%s' '{payload.strip()}'")
        content = self.log("exact").read_text()
        self.assertIn(payload.strip(), content)
        self.assertNotIn("truncated", content)

    def test_rotation_between_runs(self):
        cap = 1024
        log = self.log("rot")
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("x" * 2048)
        proc = self.run_wrapper("rot", "/bin/sh", "-c", "echo fresh",
                                max_bytes=cap)
        self.assertEqual(proc.returncode, 0)
        rotated = self.log_dir / "rot.log.1"
        self.assertTrue(rotated.exists())
        self.assertEqual(rotated.stat().st_size, 2048)
        self.assertIn("fresh", log.read_text())
        self.assertLessEqual(log.stat().st_size, cap)

    def test_log_file_total_never_exceeds_cap_when_starting_partial(self):
        cap = 4096
        log = self.log("partial")
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("y" * 3000)
        self.run_wrapper("partial", "/bin/sh", "-c",
                         "dd if=/dev/zero bs=1024 count=64 2>/dev/null",
                         max_bytes=cap)
        self.assertLessEqual(log.stat().st_size, cap)


if __name__ == "__main__":
    unittest.main()
