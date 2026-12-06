import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location("dev_shell_start", Path(__file__).with_name("start.py"))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)

class T3Tests(unittest.TestCase):
    def options(self, **kwargs):
        with tempfile.TemporaryDirectory() as d, patch.object(app, "OPTIONS_FILE", Path(d) / "absent"), patch.dict(os.environ, {"CONTROL_PLANE_TUNNEL_ID":"id", "CONTROL_PLANE_API_KEY":"key", **kwargs}, clear=True):
            return app.read_options()

    def test_default_disabled(self):
        opts = self.options()
        self.assertEqual(opts["T3_AUTOSTART"], "false")
        with patch.object(app.subprocess, "Popen") as popen:
            app.T3Supervisor(opts, {}).tick(0)
            popen.assert_not_called()

    def test_explicit_network_opt_in(self):
        with self.assertRaises(RuntimeError):
            self.options(T3_NETWORK="true")
        opts = self.options(T3_AUTOSTART="true", T3_NETWORK="true")
        self.assertEqual(app.T3Supervisor(opts, {}).host, "0.0.0.0")

    def test_crash_restart_when_no_maintenance_marker(self):
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "absent-stop"
            opts = self.options(T3_AUTOSTART="true")
            proc, proc2 = MagicMock(), MagicMock()
            proc.poll.return_value = 7
            with patch.object(app, "T3_STOP_FILE", marker), patch.object(app.subprocess, "Popen", side_effect=[proc, proc2]) as popen:
                t3 = app.T3Supervisor(opts, {})
                t3.tick(0)
                self.assertEqual(popen.call_count, 1)
                t3.tick(1)  # crash observed
                self.assertIsNone(t3.process)
                t3.tick(1 + app.T3_RETRY_SECONDS)
                self.assertEqual(popen.call_count, 2)

    def test_start_and_retry_without_affecting_shell(self):
        opts = self.options(T3_AUTOSTART="true")
        first, second = MagicMock(), MagicMock()
        first.poll.side_effect = [None, 1]
        with patch.object(app.subprocess, "Popen", side_effect=[first, second]) as popen:
            t3 = app.T3Supervisor(opts, {"HOME":"/data/home"})
            t3.tick(0)
            args, kw = popen.call_args
            self.assertEqual(args[0], ["/usr/sbin/gosu","devshell",app.T3_BIN,"serve","--host","127.0.0.1","--port","3773","--base-dir","/data/home/.t3"])
            self.assertEqual(kw["stdout"], subprocess.DEVNULL)
            self.assertTrue(kw["start_new_session"])
            t3.tick(1)
            t3.tick(2)
            t3.tick(16)
            self.assertEqual(popen.call_count, 1)
            t3.tick(17)
            self.assertEqual(popen.call_count, 2)

    def test_missing_cli_retry(self):
        t3 = app.T3Supervisor(self.options(T3_AUTOSTART="true"), {})
        with patch.object(app.subprocess, "Popen", side_effect=FileNotFoundError) as p:
            t3.tick(0)
            t3.tick(1)
            t3.tick(15)
            self.assertEqual(p.call_count, 2)

    def test_shutdown(self):
        t3 = app.T3Supervisor(self.options(T3_AUTOSTART="true"), {})
        t3.process = MagicMock(pid=12345)
        with patch.object(app.os, "killpg") as kill:
            proc = t3.process
            t3.stop()
            kill.assert_called_once_with(12345, app.signal.SIGTERM)
            proc.wait.assert_called_once_with(timeout=60)
            self.assertIsNone(t3.process)

    def test_shutdown_escalates_only_after_grace(self):
        t3 = app.T3Supervisor(self.options(T3_AUTOSTART="true"), {})
        proc = MagicMock(pid=12345)
        proc.wait.side_effect = [subprocess.TimeoutExpired("t3", 60), 0]
        t3.process = proc
        with patch.object(app.os, "killpg") as kill:
            t3.stop()
            self.assertEqual(kill.call_args_list, [
                unittest.mock.call(12345, app.signal.SIGTERM),
                unittest.mock.call(12345, app.signal.SIGKILL),
            ])
            self.assertEqual(proc.wait.call_args_list, [unittest.mock.call(timeout=60), unittest.mock.call()])
            self.assertIsNone(t3.process)

    def test_maintenance_hold_persists_and_resume_restarts(self):
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "stop"
            opts = self.options(T3_AUTOSTART="true")
            t3 = app.T3Supervisor(opts, {})
            proc = MagicMock(pid=12345)
            proc.poll.return_value = None
            with patch.object(app, "T3_STOP_FILE", marker), patch.object(app.subprocess, "Popen", return_value=proc) as launch, patch.object(app.os, "killpg") as kill:
                t3.tick(0)
                self.assertEqual(launch.call_count, 1)
                marker.touch()
                t3.tick(1)  # non-blocking: request stop only
                kill.assert_called_once_with(12345, app.signal.SIGTERM)
                proc.wait.assert_not_called()
                self.assertIsNotNone(t3.process)
                proc.poll.return_value = 0
                t3.tick(2)
                self.assertIsNone(t3.process)
                t3.tick(100)
                self.assertEqual(launch.call_count, 1)
                # A new supervisor after a container restart also respects the hold.
                fresh = app.T3Supervisor(opts, {})
                fresh.tick(0)
                self.assertEqual(launch.call_count, 1)
                marker.unlink()
                t3.tick(101)
                self.assertEqual(launch.call_count, 2)

    def test_maintenance_stop_is_nonblocking_and_cleans_process_group(self):
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "stop"
            opts = self.options(T3_AUTOSTART="true")
            t3 = app.T3Supervisor(opts, {})
            proc = MagicMock(pid=12345)
            proc.poll.return_value = None
            with patch.object(app, "T3_STOP_FILE", marker), patch.object(app.subprocess, "Popen", return_value=proc), patch.object(app.os, "killpg") as kill:
                t3.tick(0)  # start normally
                self.assertEqual(proc.pid, 12345)
                marker.touch()
                t3.tick(1)  # maintenance hold: request stop only (non-blocking)
                kill.assert_called_once_with(12345, app.signal.SIGTERM)
                proc.wait.assert_not_called()
                self.assertIsNotNone(t3.process)
                self.assertTrue(t3.maintenance_stopped)
                # grace expires -> SIGKILL process group, still non-blocking
                t3.tick(1 + app.T3_SHUTDOWN_SECONDS)
                self.assertEqual(kill.call_args_list, [
                    unittest.mock.call(12345, app.signal.SIGTERM),
                    unittest.mock.call(12345, app.signal.SIGKILL),
                ])
                proc.wait.assert_not_called()
                self.assertIsNotNone(t3.process)
                # no double-kill on repeated ticks
                t3.tick(2 + app.T3_SHUTDOWN_SECONDS)
                self.assertEqual(len(kill.call_args_list), 2)
                proc.poll.return_value = -9
                t3.tick(3 + app.T3_SHUTDOWN_SECONDS)
                self.assertIsNone(t3.process)

    def test_maintenance_marker_inspection_error_holds(self):
        t3 = app.T3Supervisor(self.options(T3_AUTOSTART="true"), {})
        marker = MagicMock()
        marker.lstat.side_effect = PermissionError("unavailable")
        with patch.object(app, "T3_STOP_FILE", marker), patch.object(app.subprocess, "Popen") as launch:
            t3.tick(0)
            launch.assert_not_called()
            self.assertTrue(t3.maintenance_stopped)

    def test_maintenance_hold_real_subprocess_no_regression(self):
        # Real subprocess + real marker file (no mocked Popen/killpg):
        # PR #304 hold pauses, never restarts while held, resumes after clear.
        import time
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "t3-maintenance.stop"
            opts = self.options(T3_AUTOSTART="true")
            t3 = app.T3Supervisor(opts, {})
            with patch.object(app, "T3_STOP_FILE", marker):
                t3.tick(0.0)
                self.assertIsNotNone(t3.process)  # real subprocess spawned
                pid = t3.process.pid
                time.sleep(0.1)
                marker.touch()  # persistent operator hold
                t3.tick(1.0)
                self.assertTrue(t3.maintenance_stopped)
                t3.tick(2.0)
                self.assertIsNone(t3.process)
                t3.tick(app.T3_SHUTDOWN_SECONDS + 100.0)
                self.assertIsNone(t3.process)  # no restart while held
                marker.unlink()
                t3.tick(app.T3_SHUTDOWN_SECONDS + 200.0)
                self.assertFalse(t3.maintenance_stopped)
                self.assertIsNotNone(t3.process)  # real subprocess resumed
                self.assertNotEqual(t3.process.pid, pid)
            if t3.process is not None:
                try:
                    t3.stop()
                except Exception:
                    pass

    def test_no_tunnel_credentials_in_t3_env(self):
        with patch.dict(os.environ, {"CONTROL_PLANE_API_KEY":"secret","SUPERVISOR_TOKEN":"secret"}, clear=True):
            shell, tunnel = app.environments(self.options())
        self.assertNotIn("CONTROL_PLANE_API_KEY", shell)
        self.assertNotIn("SUPERVISOR_TOKEN", shell)
        self.assertEqual(shell["RELAY_SHELL_HTTP_HOST"], "127.0.0.1")
        self.assertEqual(app.T3Supervisor(self.options(), shell).env["PATH"], shell["PATH"])
        self.assertEqual(app.T3Supervisor(self.options(), shell).env["PATH"].split(":").count("/data/home/.local/bin"), 1)
        self.assertNotIn("CONTROL_PLANE_API_KEY", app.T3Supervisor(self.options(), shell).env)

if __name__ == "__main__":
    unittest.main()
