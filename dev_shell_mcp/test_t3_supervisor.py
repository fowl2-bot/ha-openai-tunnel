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

def _mock_leader_wait(process, timeout):
    """Mock stand-in for _wait_leader_exit: a MagicMock pid cannot be waitid'd,
    so observe the exit through the mocked wait() with the same timeout."""
    try:
        process.wait(timeout=timeout)
        return True
    except subprocess.TimeoutExpired:
        return False

class T3Tests(unittest.TestCase):
    def options(self, **kwargs):
        with tempfile.TemporaryDirectory() as d, patch.object(app, "OPTIONS_FILE", Path(d) / "absent"), patch.dict(os.environ, {"CONTROL_PLANE_TUNNEL_ID":"id", "CONTROL_PLANE_API_KEY":"key", **kwargs}, clear=True):
            return app.read_options()

    def test_native_verifier_is_explicit_and_t3_scoped(self):
        import json
        mapping = '{"opencode":{"instance":"opencode","driver":"opencode"}}'
        opts = self.options(T3_AUTOSTART="true", ORCH_T3_PROVIDER_BINDINGS=mapping)
        inherited = {"PATH":"/usr/bin", "ORCH_T3_PROVIDER_BINDINGS":"wrong", "ORCH_T3_TOKEN_FILE":"fixture"}
        self.assertEqual(opts["ORCH_T3_NATIVE_VERIFY_ENABLE"], "false")
        self.assertFalse(any(k.startswith("ORCH_T3_") for k in app.T3Supervisor(opts, inherited).env))
        t3 = app.T3Supervisor({**opts, "ORCH_T3_NATIVE_VERIFY_ENABLE":"true"}, inherited)
        self.assertTrue(t3.enabled)
        self.assertEqual(t3.env["ORCH_T3_API_ORIGIN"], "http://127.0.0.1:3773")
        self.assertEqual(t3.env["ORCH_T3_LOCAL_AUTH"], "1")
        self.assertEqual(json.loads(t3.env["ORCH_T3_PROVIDER_BINDINGS"]), json.loads(mapping))
        self.assertNotIn("ORCH_T3_TOKEN_FILE", t3.env)
        self.assertEqual(inherited["ORCH_T3_PROVIDER_BINDINGS"], "wrong")

    def test_native_verifier_invalid_mapping_does_not_start_t3(self):
        for value in ("", "{", '{"opencode":{}}'):
            with self.subTest(value=value):
                opts = self.options(T3_AUTOSTART="true", ORCH_T3_NATIVE_VERIFY_ENABLE="true",
                                    ORCH_T3_PROVIDER_BINDINGS=value)
                t3 = app.T3Supervisor(opts, {})
                self.assertFalse(t3.enabled)
                self.assertNotIn("ORCH_T3_API_ORIGIN", t3.env)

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
        with patch.object(app.os, "killpg") as kill, patch.object(app, "_wait_leader_exit", side_effect=_mock_leader_wait):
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
        with patch.object(app.os, "killpg") as kill, patch.object(app, "_wait_leader_exit", side_effect=_mock_leader_wait):
            t3.stop()
            self.assertEqual(kill.call_args_list, [
                unittest.mock.call(12345, app.signal.SIGTERM),
                unittest.mock.call(12345, app.signal.SIGKILL),
            ])
            self.assertEqual(proc.wait.call_args_list, [
                unittest.mock.call(timeout=60),
                unittest.mock.call(timeout=app.T3_SIGKILL_WAIT_SECONDS),
            ])
            self.assertIsNone(t3.process)

    def test_maintenance_hold_persists_and_resume_restarts(self):
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "stop"
            opts = self.options(T3_AUTOSTART="true")
            t3 = app.T3Supervisor(opts, {})
            proc = MagicMock(pid=12345)
            proc.poll.return_value = None
            with patch.object(app, "T3_STOP_FILE", marker), patch.object(app, "T3_STOP_MARKER_OWNER_UID", os.geteuid()), patch.object(app.subprocess, "Popen", return_value=proc) as launch, patch.object(app.os, "killpg") as kill:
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
            with patch.object(app, "T3_STOP_FILE", marker), patch.object(app, "T3_STOP_MARKER_OWNER_UID", os.geteuid()), patch.object(app.subprocess, "Popen", return_value=proc), patch.object(app.os, "killpg") as kill:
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
            with patch.object(app, "T3_STOP_FILE", marker), patch.object(app, "T3_STOP_MARKER_OWNER_UID", os.geteuid()):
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
            shell, tunnel, _ = app.environments(self.options())
        self.assertNotIn("CONTROL_PLANE_API_KEY", shell)
        self.assertNotIn("SUPERVISOR_TOKEN", shell)
        self.assertEqual(shell["RELAY_SHELL_HTTP_HOST"], "127.0.0.1")
        self.assertEqual(app.T3Supervisor(self.options(), shell).env["PATH"], shell["PATH"])
        self.assertEqual(app.T3Supervisor(self.options(), shell).env["PATH"].split(":").count("/data/home/.local/bin"), 1)
        self.assertNotIn("CONTROL_PLANE_API_KEY", app.T3Supervisor(self.options(), shell).env)

    def test_marker_not_root_owned_is_ignored(self):
        # Gap #700: only root-owned markers are honoured; a user-writable/non-root
        # marker is ignored (logged) so it cannot force a maintenance hold.
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "stop"
            marker.touch()
            opts = self.options(T3_AUTOSTART="true")
            proc = MagicMock()
            proc.poll.return_value = None
            with patch.object(app, "T3_STOP_FILE", marker), patch.object(app, "T3_STOP_MARKER_OWNER_UID", 0), patch.object(app.subprocess, "Popen", return_value=proc) as launch:
                t3 = app.T3Supervisor(opts, {})
                t3.tick(0)
                launch.assert_called_once()
                self.assertFalse(t3.maintenance_stopped)

    def test_killpg_permission_error_is_logged_and_tracked(self):
        # Gap #700: PermissionError/other OSError from killpg must not escape the
        # tick/stop path; supervisor logs and keeps tracking.
        t3 = app.T3Supervisor(self.options(T3_AUTOSTART="true"), {})
        proc = MagicMock(pid=12345)
        proc.poll.return_value = None
        t3.process = proc
        with patch.object(app.os, "killpg", side_effect=PermissionError("denied")) as kill:
            t3.request_stop(10.0)  # must not raise
            kill.assert_called_once_with(12345, app.signal.SIGTERM)
        self.assertIs(t3.process, proc)
        self.assertEqual(t3.stop_requested_at, 10.0)
        # Escalation also handles OSError without propagating.
        with patch.object(app.os, "killpg", side_effect=OSError("boom")) as kill:
            still = t3._drain_stop(10.0 + app.T3_SHUTDOWN_SECONDS)
            kill.assert_called_once_with(12345, app.signal.SIGKILL)
        self.assertTrue(still)
        self.assertTrue(t3.kill_sent)
        self.assertIs(t3.process, proc)

    def test_stop_bounds_post_sigkill_wait(self):
        # Gap #700: final stop() must not wait() unbounded after SIGKILL (D-state).
        t3 = app.T3Supervisor(self.options(T3_AUTOSTART="true"), {})
        proc = MagicMock(pid=12345)
        proc.wait.side_effect = [subprocess.TimeoutExpired("t3", 60), subprocess.TimeoutExpired("t3", 5)]
        t3.process = proc
        with patch.object(app.os, "killpg"), patch.object(app, "_wait_leader_exit", side_effect=_mock_leader_wait):
            t3.stop()  # must not hang
        self.assertEqual(proc.wait.call_args_list, [
            unittest.mock.call(timeout=60),
            unittest.mock.call(timeout=app.T3_SIGKILL_WAIT_SECONDS),
        ])
        self.assertIsNone(t3.process)

    def test_stop_uses_monotonic_clock_for_grace(self):
        # Gap #700: stop() uses a single monotonic clock source for grace accounting.
        t3 = app.T3Supervisor(self.options(T3_AUTOSTART="true"), {})
        proc = MagicMock(pid=12345)
        t3.process = proc
        t3.stop_requested_at = 100.0
        t3.kill_sent = False
        with patch.object(app.time, "monotonic", return_value=130.0), patch.object(app.os, "killpg") as kill, patch.object(app, "_wait_leader_exit", side_effect=_mock_leader_wait):
            t3.stop()
        kill.assert_not_called()  # 30s elapsed < 60s grace
        proc.wait.assert_called_once_with(timeout=30.0)

    def test_real_subprocess_sigkill_escalation_zombie_reap_and_permissionerror(self):
        # Gap #700 real subprocess (no mocked Popen): TERM-ignoring process
        # requires SIGKILL escalation; supervisor reaps it (no zombie).
        # PermissionError from killpg is handled and does not escape.
        import time as _time
        opts = self.options(T3_AUTOSTART="true")
        t3 = app.T3Supervisor(opts, {})
        proc = subprocess.Popen(
            ["sh", "-c", "trap '' TERM; while :; do sleep 0.1; done"],
            start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        t3.process = proc
        t3.stop_requested_at = 0.0
        t3.kill_sent = False
        try:
            with patch.object(app.os, "killpg", side_effect=PermissionError("denied")) as kill:
                t3._drain_stop(app.T3_SHUTDOWN_SECONDS + 1.0)
                kill.assert_called_once_with(proc.pid, app.signal.SIGKILL)
            self.assertIsNotNone(t3.process)
            self.assertTrue(t3.kill_sent)
            # Real escalation/reap.
            t3.kill_sent = False
            t3.stop_requested_at = _time.monotonic() - app.T3_SHUTDOWN_SECONDS - 1
            deadline = _time.monotonic() + 5
            while t3.process is not None and _time.monotonic() < deadline:
                t3._drain_stop(_time.monotonic())
                _time.sleep(0.05)
            self.assertIsNone(t3.process)
            proc.wait(timeout=5)  # already reaped; confirms no hang
            # waitpid proves no zombie remains (raises ChildProcessError if reaped).
            try:
                pid, _ = os.waitpid(proc.pid, os.WNOHANG)
                reaped = pid == proc.pid
            except ChildProcessError:
                reaped = True
            self.assertTrue(reaped)
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, app.signal.SIGKILL)
                except OSError:
                    pass
                proc.wait(timeout=5)

    def test_real_subprocess_detached_grandchild_out_of_scope(self):
        # Gap #700 contract (real subprocess): only the direct child's process
        # group is signalled/reaped. A setsid() grandchild is out of scope.
        import sys, time as _time
        opts = self.options(T3_AUTOSTART="true")
        t3 = app.T3Supervisor(opts, {})
        with tempfile.TemporaryDirectory() as d:
            pidfile = Path(d) / "grandchild.pid"
            py = sys.executable
            script = (
                "import os,time; os.setsid(); "
                f"open({str(pidfile)!r},'w').write(str(os.getpid())); time.sleep(60)"
            )
            q = "'" + script.replace("'", "'\"'\"'") + "'"
            proc = subprocess.Popen(
                ["sh", "-c", f"{py} -c {q} & trap '' TERM; while :; do sleep 0.1; done"],
                start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            t3.process = proc
            gpid = None
            try:
                deadline = _time.monotonic() + 5
                while not pidfile.exists() and _time.monotonic() < deadline:
                    _time.sleep(0.05)
                self.assertTrue(pidfile.exists(), "detached grandchild did not start")
                gpid = int(pidfile.read_text().strip())
                # grandchild must be in a different session/process group.
                self.assertNotEqual(os.getpgid(gpid), proc.pid)
                t3.stop_requested_at = _time.monotonic() - app.T3_SHUTDOWN_SECONDS - 1
                t3.kill_sent = False
                deadline = _time.monotonic() + 5
                while t3.process is not None and _time.monotonic() < deadline:
                    t3._drain_stop(_time.monotonic())
                    _time.sleep(0.05)
                self.assertIsNone(t3.process)
                proc.wait(timeout=5)
                # Detached grandchild survives (out of scope) — contract documented.
                os.kill(gpid, 0)
            finally:
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, app.signal.SIGKILL)
                    except OSError:
                        pass
                    proc.wait(timeout=5)
                if gpid is not None:
                    try:
                        os.kill(gpid, app.signal.SIGKILL)
                    except OSError:
                        pass
                    try:
                        os.waitpid(gpid, 0)
                    except (ChildProcessError, OSError):
                        pass

if __name__ == "__main__":
    unittest.main()
