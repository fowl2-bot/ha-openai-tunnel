from pathlib import Path
import sqlite3
import tempfile
import threading
import subprocess
import sys
import time
import unittest
from unittest.mock import MagicMock, patch

import backup_hook as hook
import start as app


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / "state.sqlite"
        with sqlite3.connect(self.db) as db:
            for table in (*hook.TERMINAL, "orchestration_v2_thread_launch_workflows", "workflow_runs"):
                db.execute(f"CREATE TABLE {table}(status TEXT)")
            db.execute("CREATE TABLE projection_thread_sessions(active_turn_id TEXT)")

    def test_idle_and_busy(self):
        self.assertTrue(hook.t3_idle(self.db))
        with sqlite3.connect(self.db) as db:
            db.execute("INSERT INTO orchestration_v2_projection_runs VALUES ('running')")
        self.assertFalse(hook.t3_idle(self.db))
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE orchestration_v2_projection_runs SET status='completed'")
        self.assertTrue(hook.t3_idle(self.db))
        with sqlite3.connect(self.db) as db:
            db.execute("INSERT INTO projection_thread_sessions VALUES ('active')")
        self.assertFalse(hook.t3_idle(self.db))

    def test_unknown_schema_and_status(self):
        self.assertFalse(hook.t3_idle(self.root / "absent.sqlite"))
        with sqlite3.connect(self.db) as db:
            db.execute("INSERT INTO workflow_runs VALUES ('future-unknown-status')")
        self.assertFalse(hook.t3_idle(self.db))

    def test_size_estimate_excludes_disposable_files(self):
        (self.root / "keep").write_bytes(b"keep")
        before = hook.estimate_selected_bytes(self.root)
        cache = self.root / "workspace/v851se-yocto-cache/sstate-cache"
        cache.mkdir(parents=True)
        baseline = hook.estimate_selected_bytes(self.root)
        (cache / "big").write_bytes(b"x" * 10000)
        self.assertEqual(hook.estimate_selected_bytes(self.root), baseline)
        (self.root / "workspace/unique").write_bytes(b"x" * 10000)
        self.assertGreater(hook.estimate_selected_bytes(self.root), baseline)
        self.assertGreaterEqual(baseline, before)

    def test_dynamic_free_space_boundary(self):
        size = hook.estimate_selected_bytes(self.root)
        required = hook.required_free_bytes(size)
        with patch.object(hook.shutil, "disk_usage") as disk:
            disk.return_value.free = required
            self.assertEqual(hook.check_space(self.root), size)
            disk.return_value.free = required - 1
            with self.assertRaisesRegex(RuntimeError, "free disk space"):
                hook.check_space(self.root)

    def test_large_backup_has_no_fixed_limit(self):
        size = 32 * hook.GIB
        with patch.object(hook, "estimate_selected_bytes", return_value=size), \
             patch.object(hook.shutil, "disk_usage") as disk:
            disk.return_value.free = 64 * hook.GIB
            self.assertEqual(hook.check_space(self.root), size)
            disk.return_value.free = 32 * hook.GIB
            with self.assertRaisesRegex(RuntimeError, "free disk space"):
                hook.check_space(self.root)

    def test_small_backup_needs_less_than_old_minimum(self):
        size = hook.estimate_selected_bytes(self.root)
        with patch.object(hook.shutil, "disk_usage") as disk:
            disk.return_value.free = 10 * hook.GIB
            self.assertEqual(hook.check_space(self.root), size)


    def test_timeout_and_busy_cleanup(self):
        control = self.root / "control"
        with self.assertRaises(RuntimeError):
            hook.prepare(control, timeout=0)
        self.assertFalse((control / "hold").exists())

    def test_prepare_then_post(self):
        control = self.root / "control"
        errors = []
        def pre():
            try:
                hook.prepare(control, timeout=2)
            except Exception as exc:
                errors.append(exc)
        t = threading.Thread(target=pre)
        t.start()
        deadline = time.monotonic() + 1
        while hook.request_state(control) is None and time.monotonic() < deadline:
            time.sleep(.01)
        token, _ = hook.request_state(control)
        self.assertTrue(hook.acknowledge(control, token, "paused"))
        t.join(3)
        self.assertFalse(t.is_alive())
        self.assertEqual(errors, [])
        with self.assertRaises(FileExistsError):
            hook.prepare(control)
        self.assertEqual(hook.request_state(control), (token,"ready"))
        hook.native_post(control)
        hook.native_post(control)
        self.assertIsNone(hook.request_state(control))

    def test_insufficient_space_releases_paused_hold(self):
        control = self.root / "control"
        errors = []

        def pre():
            try:
                hook.prepare(control, timeout=2,
                             validate=lambda: hook.check_space(self.root))
            except Exception as exc:
                errors.append(exc)

        with patch.object(hook.shutil, "disk_usage") as disk:
            disk.return_value.free = 0
            thread = threading.Thread(target=pre)
            thread.start()
            deadline = time.monotonic() + 1
            while hook.request_state(control) is None and time.monotonic() < deadline:
                time.sleep(.01)
            token, _ = hook.request_state(control)
            self.assertTrue(hook.acknowledge(control, token, "paused"))
            thread.join(3)
            self.assertFalse(thread.is_alive())
            self.assertEqual(len(errors), 1)
            self.assertIn("free disk space", str(errors[0]))
            self.assertIsNone(hook.request_state(control))

    def test_old_generation_cannot_release_or_ack_new(self):
        control=self.root/"control"
        control.mkdir()
        with hook.state_lock(control):
            hook.write_state(control,"old","ready")
        self.assertTrue(hook.release(control,"old"))
        with hook.state_lock(control):
            hook.write_state(control,"new","pending")
        self.assertFalse(hook.release(control,"old"))
        self.assertFalse(hook.acknowledge(control,"old","paused"))
        with self.assertRaises(RuntimeError):
            hook.native_post(control)
        self.assertEqual(hook.request_state(control),("new","pending"))
        self.assertTrue(hook.acknowledge(control,"new","paused"))
        with self.assertRaises(RuntimeError):
            hook.native_post(control)
        with hook.state_lock(control):
            hook.write_state(control,"new","ready")
        # A post invocation that captured old's token cannot release new.
        self.assertFalse(hook.release(control,"old"))
        self.assertEqual(hook.request_state(control),("new","ready"))
        hook.native_post(control)

    def test_busy_no_stop(self):
        t3 = app.T3Supervisor({"T3_AUTOSTART": "true"}, {})
        t3.process = MagicMock(pid=123)
        t3.process.poll.return_value = None
        relay = MagicMock(pid=19)
        relay.poll.return_value = None
        with patch.object(hook, "devshell_idle", return_value=True), patch.object(t3, "t3_is_idle", return_value=False), patch.object(hook, "Pause") as pause:
            self.assertFalse(t3.pause_for_backup(relay))
            pause.assert_not_called()

    def test_admission_race_refuses_and_resumes(self):
        t3 = app.T3Supervisor({"T3_AUTOSTART": "true"}, {})
        t3.process = MagicMock(pid=123)
        t3.process.poll.return_value = None
        relay = MagicMock(pid=19)
        relay.poll.return_value = None
        with patch.object(hook, "devshell_idle", return_value=True), patch.object(t3, "t3_is_idle", side_effect=[True, False]), patch.object(hook, "all_writers_paused", return_value=True), patch.object(hook, "Pause") as pause:
            self.assertFalse(t3.pause_for_backup(relay))
            pause.return_value.resume.assert_called_once()
            self.assertIsNone(t3.backup_pause)

    def test_candidate_patterns_match_supervisor_paths(self):
        base = Path("/data/apps/data/2bd78627_dev_shell_mcp")
        config = Path(__file__).with_name("config.yaml")
        patterns = [line.strip()[3:-1] for line in config.read_text().splitlines() if line.strip().startswith('- "')]
        self.assertEqual({p.split("/",1)[1] for p in patterns},hook.EXCLUDED_DIRS)
        def excluded(relative):
            path = base / relative
            # Supervisor's archive walker tests directories before recursion.
            return any(parent.match(pattern) for parent in (path, *path.parents)
                       for pattern in patterns)
        for directory in hook.EXCLUDED_DIRS:
            self.assertTrue(excluded(directory + "/nested/file"), directory)
        for relative in ("workspace/project/untracked", "workspace/v851se-yocto-cache/config-backups/config",
                         "workspace/v851se-yocto-cache/downloads/source",
                         "workspace/git-remotes/foo.git/objects/pack/a.pack",
                         "workspace/meta-orchestrator-state/control-plane.sqlite",
                         "workspace/meta-orchestrator-state/worktrees/dirty/source",
                         "home/.t3/worktrees/project", "home/.t3/scratch/unpublished",
                         "home/.t3/userdata/statev2.sqlite-wal",
                         "home/.t3/userdata/attachments/file", "home/.local/bin/t3",
                         "home/.cargo/config.toml", "home/.cargo/credentials.toml",
                         "home/.rustup/settings.toml", "home/.cache/unique.patch",
                         "tunnel-home/config", "audit/relay-shell.jsonl"):
            self.assertFalse(excluded(relative), relative)

    def test_hold_prevents_autostart(self):
        control = self.root / "control"
        control.mkdir()
        with hook.state_lock(control):
            hook.write_state(control,"test","pending")
        t3 = app.T3Supervisor({"T3_AUTOSTART": "true"}, {})
        relay = MagicMock(pid=19)
        with patch.object(hook, "CONTROL", control), patch.object(t3, "pause_for_backup", return_value=True) as pause:
            self.assertTrue(t3.backup_tick(relay))
            self.assertTrue(t3.backup_tick(relay))
            pause.assert_called_once_with(relay)
            self.assertEqual(hook.request_state(control), ("test","paused"))
            hook.release(control,"test")
            self.assertFalse(t3.backup_tick(relay))

    def test_real_pause_and_resume(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        pause = hook.Pause()
        try:
            self.assertTrue(pause.stop(child.pid, time.monotonic()+2))
            self.assertTrue(hook.process_stopped(child.pid))
            pause.resume()
            until = time.monotonic()+2
            while hook.process_stopped(child.pid) and time.monotonic()<until:
                time.sleep(.01)
            self.assertFalse(hook.process_stopped(child.pid))
        finally:
            pause.resume()
            child.terminate()
            child.wait(timeout=5)

    def test_tree_includes_separate_sessions(self):
        self.assertEqual(hook.descendants(10, {10:(10001,1,100),20:(10001,10,200),30:(10001,20,300),40:(10001,1,400)}), {10,20,30})

    def test_partial_freeze_resumes(self):
        t3 = app.T3Supervisor({}, {})
        relay = MagicMock(pid=19)
        relay.poll.return_value = None
        with patch.object(hook, "devshell_idle", return_value=True), patch.object(hook, "Pause") as pause:
            pause.return_value.stop.return_value = False
            self.assertFalse(t3.pause_for_backup(relay))
            pause.return_value.resume.assert_called_once()


if __name__ == "__main__":
    unittest.main()
