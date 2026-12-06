"""Focused tests for dev_shell_mcp.start.environments."""

import importlib.util
import os
from pathlib import Path
import subprocess
import unittest
from unittest import mock


def load_start():
    spec = importlib.util.spec_from_file_location(
        "dev_shell_start", Path(__file__).with_name("start.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


START = load_start()
LOCAL_BIN = "/data/home/.local/bin"


def options():
    return {
        "CONTROL_PLANE_TUNNEL_ID": "id",
        "CONTROL_PLANE_API_KEY": "key",
        "LOG_LEVEL": "info",
        "LOG_FORMAT": "struct-text",
    }


class EnvironmentsTests(unittest.TestCase):
    def env(self, **extra):
        base = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "LANG": "C.UTF-8",
        }
        base.update(extra)
        return base

    def test_prepends_local_bin_to_shell_path(self):
        with mock.patch.dict(os.environ, self.env(), clear=True):
            shell, tunnel = START.environments(options())
        self.assertEqual(
            shell["PATH"],
            f"{LOCAL_BIN}:/usr/local/bin:/usr/bin:/bin",
        )

    def test_preserves_existing_path_entries(self):
        path = "/custom/bin:/usr/local/bin:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, _ = START.environments(options())
        self.assertEqual(shell["PATH"], f"{LOCAL_BIN}:{path}")

    def test_avoids_duplicate_when_already_present(self):
        path = f"/usr/local/bin:{LOCAL_BIN}:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, _ = START.environments(options())
        self.assertEqual(shell["PATH"].split(":").count(LOCAL_BIN), 1)
        self.assertTrue(shell["PATH"].startswith(f"{LOCAL_BIN}:"))

    def test_avoids_duplicate_when_already_first(self):
        path = f"{LOCAL_BIN}:/usr/local/bin:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, _ = START.environments(options())
        self.assertEqual(shell["PATH"], path)

    def test_tunnel_path_unchanged(self):
        path = "/usr/local/bin:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, tunnel = START.environments(options())
        self.assertEqual(tunnel["PATH"], path)
        self.assertNotEqual(shell["PATH"], tunnel["PATH"])

    def test_tunnel_keeps_credential_isolation(self):
        with mock.patch.dict(os.environ, self.env(), clear=True):
            shell, tunnel = START.environments(options())
        self.assertNotIn("CONTROL_PLANE_API_KEY", shell)
        self.assertNotIn("CONTROL_PLANE_TUNNEL_ID", shell)
        self.assertEqual(tunnel["CONTROL_PLANE_API_KEY"], "key")
        self.assertEqual(tunnel["CONTROL_PLANE_TUNNEL_ID"], "id")


class SetupFoldersTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp(prefix="devshell-start-test-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def test_trusted_dir_rejects_symlink(self):
        target = self.tmp / "real"
        target.mkdir()
        link = self.tmp / "home"
        link.symlink_to(target)
        with self.assertRaises(RuntimeError):
            START._trusted_dir(link, os.getuid(), os.getgid(), 0o700)

    def test_seed_skips_existing_user_interpreter(self):
        image = self.tmp / "image-python"
        user = self.tmp / "user-python"
        image.mkdir()
        user.mkdir()
        (image / "cpython-3.14.10-linux-x86_64-gnu").mkdir()
        (image / "cpython-3.14.10-linux-x86_64-gnu" / "bin").mkdir()
        existing = user / "cpython-3.14.10-linux-x86_64-gnu"
        existing.mkdir()
        marker = existing / "user-installed"
        marker.write_text("keep")
        START.seed_baked_uv_pythons(image, user)
        self.assertEqual(marker.read_text(), "keep")

    def test_seed_cleans_interrupted_temp(self):
        image = self.tmp / "image-python"
        user = self.tmp / "user-python"
        image.mkdir()
        user.mkdir()
        (image / "cpython-3.14.10-linux-x86_64-gnu").mkdir()
        stale = user / ".tmp-seed-123-cpython-3.14.10-linux-x86_64-gnu"
        stale.mkdir()
        (stale / "partial").write_text("bad")
        START.seed_baked_uv_pythons(image, user)
        self.assertFalse(stale.exists())
        self.assertTrue((user / "cpython-3.14.10-linux-x86_64-gnu").exists())

    def test_seed_remaps_minor_symlink(self):
        image = self.tmp / "image-python"
        user = self.tmp / "user-python"
        image.mkdir()
        user.mkdir()
        real = image / "cpython-3.14.10-linux-x86_64-gnu"
        real.mkdir()
        (image / "cpython-3.14-linux-x86_64-gnu").symlink_to(real)
        START.seed_baked_uv_pythons(image, user)
        link = user / "cpython-3.14-linux-x86_64-gnu"
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), str(user / "cpython-3.14.10-linux-x86_64-gnu"))

    def test_seed_does_not_follow_user_symlink_target(self):
        image = self.tmp / "image-python"
        user = self.tmp / "user-python"
        protected = self.tmp / "protected"
        image.mkdir()
        user.mkdir()
        protected.mkdir()
        (protected / "secret").write_text("secret")
        (image / "cpython-3.14.10-linux-x86_64-gnu").mkdir()
        # Malicious pre-existing symlink at target name pointing to protected dir.
        (user / "cpython-3.14.10-linux-x86_64-gnu").symlink_to(protected)
        START.seed_baked_uv_pythons(image, user)
        self.assertEqual((protected / "secret").read_text(), "secret")
        self.assertTrue((user / "cpython-3.14.10-linux-x86_64-gnu").is_symlink())


    def test_prepare_devshell_home_rejects_symlinked_home(self):
        start = load_start()
        fake_data = self.tmp / "data"
        (fake_data / "home").mkdir(parents=True)
        real = self.tmp / "real"
        real.mkdir()
        home = fake_data / "home"
        # replace home with symlink
        home.rmdir()
        home.symlink_to(real)
        with mock.patch.object(start, "DATA_DIR", fake_data):
            with self.assertRaises(RuntimeError):
                start.prepare_devshell_home(self.tmp / "image", fake_data / "home/.local/share/uv/python")

    def test_prepare_devshell_home_rejects_symlinked_descendant(self):
        start = load_start()
        fake_data = self.tmp / "data"
        home = fake_data / "home"
        (home / ".local/share/uv").mkdir(parents=True)
        target = self.tmp / "escape"
        target.mkdir()
        (home / ".local/share/uv/python").symlink_to(target)
        image = self.tmp / "image"
        image.mkdir()
        with mock.patch.object(start, "DATA_DIR", fake_data):
            with self.assertRaises(RuntimeError):
                start.prepare_devshell_home(image, home / ".local/share/uv/python")

    def test_sanitized_helper_env_excludes_secrets(self):
        start = load_start()
        secret_env = {
            "PATH": "/bad",
            "CONTROL_PLANE_API_KEY": "secret-key",
            "CONTROL_PLANE_TUNNEL_ID": "secret-id",
            "SUPERVISOR_TOKEN": "sup",
            "HASSIO_TOKEN": "hass",
            "GH_TOKEN": "gh",
            "LANG": "C.UTF-8",
        }
        with mock.patch.dict(os.environ, secret_env, clear=True):
            env = start._sanitized_helper_env()
        self.assertNotIn("CONTROL_PLANE_API_KEY", env)
        self.assertNotIn("CONTROL_PLANE_TUNNEL_ID", env)
        self.assertNotIn("SUPERVISOR_TOKEN", env)
        self.assertNotIn("HASSIO_TOKEN", env)
        self.assertNotIn("GH_TOKEN", env)
        self.assertEqual(env["HOME"], "/data/home")
        self.assertIn("/opt/devshell/bin", env["PATH"])

    def test_setup_folders_root_passes_sanitized_env(self):
        start = load_start()
        fake_data = self.tmp / "data"
        fake_data.mkdir()
        calls = []
        def fake_run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            class R: returncode = 0
            return R()
        with mock.patch.object(start, "DATA_DIR", fake_data), \
             mock.patch.object(start, "OPTIONS_FILE", fake_data / "options.json"), \
             mock.patch.object(start, "os") as fake_os, \
             mock.patch.object(start.subprocess, "run", side_effect=fake_run), \
             mock.patch.object(start, "_trusted_dir"), \
             mock.patch.object(start, "_sanitized_helper_env", return_value={"PATH": "/safe", "HOME": "/data/home"}):
            fake_os.geteuid.return_value = 0
            fake_os.lstat.return_value.st_mode = 0o040700
            fake_os.open.return_value = 3
            fake_os.O_RDONLY = os.O_RDONLY
            fake_os.O_DIRECTORY = os.O_DIRECTORY
            fake_os.O_NOFOLLOW = os.O_NOFOLLOW
            fake_os.path.abspath = os.path.abspath
            fake_os.fchown = mock.Mock()
            fake_os.fchmod = mock.Mock()
            fake_os.close = mock.Mock()
            fake_os.chmod = mock.Mock()
            fake_os.chown = mock.Mock()

            def fake_lstat(path):
                st = mock.Mock()
                # home is a pre-existing directory; the cron jobs file is
                # created by setup_folders as a regular file.
                st.st_mode = 0o040700 if str(path).endswith("home") else 0o100644
                return st

            fake_os.lstat.side_effect = fake_lstat
            # make home exist as dir not symlink
            (fake_data / "home").mkdir(exist_ok=True)
            (fake_data / "cron" / "locks").mkdir(parents=True, exist_ok=True)
            (fake_data / "cron" / "log").mkdir(parents=True, exist_ok=True)
            start.setup_folders()
        self.assertTrue(calls)
        cmd, kwargs = calls[0]
        self.assertEqual(kwargs.get("env"), {"PATH": "/safe", "HOME": "/data/home"})
        self.assertIn("--prepare-devshell-home", cmd)


class MainCleanupTests(unittest.TestCase):
    def test_early_relay_failure_stops_tunnel(self):
        start = load_start()
        options = {
            "CONTROL_PLANE_TUNNEL_ID": "id",
            "CONTROL_PLANE_API_KEY": "key",
            "LOG_LEVEL": "info",
            "LOG_FORMAT": "struct-text",
            "T3_AUTOSTART": "false",
            "T3_NETWORK": "false",
            "ORCH_WEB_AUTOSTART": "false",
            "ORCH_WEB_TAILSCALE_PEER": "",
            "ORCH_WEB_TAILSCALE_LOGINS": "",
        }
        stopped = []
        class FakeTunnel:
            def __init__(self, env):
                self.env = env
            def stop(self):
                stopped.append("tunnel")
            def tick(self, now):
                pass
        class FakeT3:
            def __init__(self, *a, **k): pass
            def stop(self): stopped.append("t3")
            def tick(self, now): pass
        class FakeWeb:
            def __init__(self, *a, **k): pass
            def stop(self): stopped.append("web")
            def tick(self, now): pass
        with mock.patch.object(start, "read_options", return_value=options), \
             mock.patch.object(start, "setup_folders"), \
             mock.patch.object(start, "environments", return_value=({}, {})), \
             mock.patch.object(start, "TunnelSupervisor", FakeTunnel), \
             mock.patch.object(start, "T3Supervisor", FakeT3), \
             mock.patch.object(start, "OrchWebSupervisor", FakeWeb), \
             mock.patch.object(start.subprocess, "run", side_effect=RuntimeError("relay check failed")), \
             mock.patch.object(start, "terminate") as term:
            with self.assertRaises(RuntimeError):
                start.main()
        self.assertIn("tunnel", stopped)
        term.assert_called()


class ShutdownBudgetTests(unittest.TestCase):
    """Worst-case launcher stop must fit the 120s HA add-on stop timeout.

    Each supervisor's real stop() runs against a process that ignores TERM and
    KILL and never exits. Every wait() must carry a timeout; the recorded
    timeouts are the bounded waits on the shutdown path, so an unbounded wait
    or a longer grace period fails these tests.
    """

    class HungProcess:
        def __init__(self, pid, waits):
            self.pid = pid
            self.returncode = None
            self._waits = waits

        def poll(self):
            return None

        def terminate(self):
            pass

        def kill(self):
            pass

        def wait(self, timeout=None):
            if timeout is None:
                raise AssertionError("unbounded wait on the shutdown path")
            self._waits.append(timeout)
            raise subprocess.TimeoutExpired("hung", timeout)

    def stop_waits_in_finally_order(self):
        """Stop each child in main()'s finally order and return waits per stage."""
        opts = {"T3_AUTOSTART": "true", "ORCH_WEB_AUTOSTART": "true"}
        waits = []
        tunnel = START.TunnelSupervisor({})
        web = START.OrchWebSupervisor(opts, {})
        t3 = START.T3Supervisor(opts, {})
        cron = START.CronSupervisor(opts, {})
        relay = START.RelayShellSupervisor({})
        for sup in (tunnel, web, t3, cron, relay):
            sup.process = self.HungProcess(4242, waits)
        relay.ready = True
        stages = {}
        def fake_leader_exit(process, timeout):
            waits.append(timeout)
            return True  # leader exits on TERM, so the descendant grace runs
        with mock.patch.object(START.os, "killpg"), \
             mock.patch.object(START, "_wait_leader_exit", side_effect=fake_leader_exit), \
             mock.patch.object(START.time, "sleep", side_effect=waits.append), \
             mock.patch.object(START, "append_relay_event"), \
             mock.patch.object(START, "log"):
            for name, sup in (("tunnel", tunnel), ("web", web), ("t3", t3),
                              ("cron", cron), ("relay", relay)):
                waits.clear()
                sup.stop()
                stages[name] = list(waits)
            waits.clear()
            START.terminate([])  # main()'s children list is empty
            stages["children"] = list(waits)
        return stages

    def test_stop_waits_are_all_bounded_and_match_constants(self):
        stages = self.stop_waits_in_finally_order()
        group = [START.TERM_LEADER_WAIT_SECONDS, START.DESCENDANT_TERM_GRACE_SECONDS,
                 START.POST_KILL_WAIT_SECONDS]
        self.assertEqual(stages["tunnel"], group)
        self.assertEqual(stages["web"], group)
        self.assertEqual(stages["t3"], [START.T3_SHUTDOWN_SECONDS, START.T3_SIGKILL_WAIT_SECONDS])
        self.assertEqual(stages["cron"], [START.TERM_LEADER_WAIT_SECONDS, START.POST_KILL_WAIT_SECONDS])
        self.assertEqual(stages["relay"],
                         [START.RELAY_STOP_GRACE_SECONDS + 5, START.POST_KILL_WAIT_SECONDS])
        self.assertEqual(stages["children"], [])

    def test_sigkill_wait_constants_are_equal(self):
        """Ensure T3_SIGKILL_WAIT_SECONDS equals POST_KILL_WAIT_SECONDS."""
        self.assertEqual(START.T3_SIGKILL_WAIT_SECONDS, START.POST_KILL_WAIT_SECONDS,
                         "T3_SIGKILL_WAIT_SECONDS must equal POST_KILL_WAIT_SECONDS")

    def test_sequential_worst_case_fits_ha_stop_timeout(self):
        import yaml
        config = yaml.safe_load(Path(__file__).with_name("config.yaml").read_text())
        ha_timeout = config["timeout"]
        self.assertEqual(ha_timeout, 120)
        stages = self.stop_waits_in_finally_order()
        # 0.5s is the main-loop sleep before the stop path starts.
        worst = sum(sum(waits) for waits in stages.values()) + 0.5
        # tunnel and web each include DESCENDANT_TERM_GRACE_SECONDS (2s): 115 + 2 + 2.
        self.assertEqual(sum(sum(waits) for waits in stages.values()), 119)
        self.assertLess(worst, ha_timeout, "shutdown budget no longer fits the HA stop timeout")


def _pid_gone(pid, timeout=5.0):
    """Poll until pid is dead; SIGKILL delivery is asynchronous."""
    import time
    deadline = time.monotonic() + timeout
    while _pid_alive(pid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def _pid_alive(pid):
    """True while pid runs. A zombie (exited, not yet reaped) counts as dead."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        with open(f"/proc/{pid}/stat") as fh:
            state = fh.read().rsplit(")", 1)[1].split()[0]
    except OSError:
        return True
    return state != "Z"


def _wait_exited_unreaped(pid, timeout=5.0):
    """Wait for pid to exit without reaping it, so its pgid stays pinned."""
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None:
                return True
        except ChildProcessError:
            return True
        time.sleep(0.05)
    return False


class GroupStopTests(unittest.TestCase):
    """Real-subprocess checks that tunnel/web stop signals the whole process group."""

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.pidfile = Path(self._tmp.name) / "grandchild.pid"
        self.spawned = []

    def tearDown(self):
        for proc in self.spawned:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, 9)
                except OSError:
                    pass
                proc.wait(timeout=5)
        self._tmp.cleanup()

    def spawn_tree(self, script):
        """Start a session-leading sh tree; return (leader, grandchild_pid)."""
        import time
        script = script.replace("PIDFILE", str(self.pidfile))
        leader = subprocess.Popen(
            ["sh", "-c", script], start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.spawned.append(leader)
        deadline = time.monotonic() + 5
        while not self.pidfile.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(self.pidfile.exists(), "grandchild did not start")
        grandchild = int(self.pidfile.read_text().strip())
        self.assertEqual(os.getpgid(grandchild), leader.pid)
        return leader, grandchild

    def test_tunnel_tick_starts_child_in_its_own_session(self):
        tunnel = START.TunnelSupervisor({})
        with mock.patch.object(START.subprocess, "Popen") as popen, mock.patch.object(START, "log"):
            popen.return_value = mock.Mock(pid=4444)
            tunnel.tick(0.0)
        self.assertTrue(popen.call_args.kwargs.get("start_new_session"))

    def test_tunnel_stop_leaves_no_grandchild_when_descendant_exits_on_term(self):
        # The grandchild dies from the group SIGTERM; no escalation is needed.
        leader, grandchild = self.spawn_tree("sleep 60 & echo $! > PIDFILE; wait")
        tunnel = START.TunnelSupervisor({})
        tunnel.process = leader
        with mock.patch.object(START, "log"):
            tunnel.stop()
        self.assertIsNone(tunnel.process)
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")

    def test_tunnel_stop_sweeps_grandchild_that_ignores_term(self):
        # The leader exits on SIGTERM, but the grandchild ignores it. Only the
        # post-exit group sweep can reap it.
        leader, grandchild = self.spawn_tree(
            "(trap '' TERM; exec sleep 60) & echo $! > PIDFILE; wait")
        tunnel = START.TunnelSupervisor({})
        tunnel.process = leader
        with mock.patch.object(START, "log"):
            tunnel.stop()
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")

    def test_tunnel_leader_ignoring_sigterm_is_group_killed_within_bound(self):
        import time
        leader, grandchild = self.spawn_tree(
            "trap '' TERM; sleep 60 & echo $! > PIDFILE; while :; do sleep 0.1; done")
        tunnel = START.TunnelSupervisor({})
        tunnel.process = leader
        started = time.monotonic()
        with mock.patch.object(START, "log"):
            tunnel.stop()
        elapsed = time.monotonic() - started
        # Tunnel stop budget: 5s grace plus POST_KILL_WAIT_SECONDS.
        self.assertLess(elapsed, 5 + START.POST_KILL_WAIT_SECONDS)
        self.assertGreaterEqual(elapsed, 4.5)
        self.assertEqual(leader.returncode, -9)
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")

    def test_web_leader_ignoring_sigterm_is_group_killed_within_bound(self):
        import time
        leader, grandchild = self.spawn_tree(
            "trap '' TERM; sleep 60 & echo $! > PIDFILE; while :; do sleep 0.1; done")
        web = START.OrchWebSupervisor({"ORCH_WEB_AUTOSTART": "true"}, {})
        web.process = leader
        started = time.monotonic()
        with mock.patch.object(START, "log"):
            web.stop()
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 5 + START.POST_KILL_WAIT_SECONDS)
        self.assertEqual(leader.returncode, -9)
        self.assertIsNone(web.process)
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")

    def _wait_ready(self, path):
        import time
        deadline = time.monotonic() + 5
        while not path.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(path.exists(), f"{path.name} was not created")

    def test_descendant_that_handles_term_finishes_cleanup_within_grace(self):
        # (a) The grandchild needs 0.5s to finish its TERM cleanup after the
        # leader has already exited. A SIGKILL sent right after the leader exit
        # would cut that cleanup short, so the marker would be missing.
        marker = Path(self._tmp.name) / "clean.marker"
        ready = Path(self._tmp.name) / "ready"
        script = ("(trap 'sleep 0.5; echo clean > MARK; exit 0' TERM; touch READY; "
                  "while :; do sleep 0.1; done) & echo $! > PIDFILE; wait")
        script = script.replace("MARK", str(marker)).replace("READY", str(ready))
        leader, grandchild = self.spawn_tree(script)
        self._wait_ready(ready)
        tunnel = START.TunnelSupervisor({})
        tunnel.process = leader
        with mock.patch.object(START, "log"):
            tunnel.stop()
        self.assertTrue(marker.exists(), "grandchild was SIGKILLed before its TERM cleanup")
        self.assertEqual(marker.read_text().strip(), "clean")
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")

    def test_term_ignoring_descendant_is_swept_only_after_grace(self):
        # (b) The grandchild ignores TERM. It must survive the grace window
        # (the sweep waits for it) and then be gone after the SIGKILL sweep.
        import time
        leader, grandchild = self.spawn_tree(
            "(trap '' TERM; exec sleep 60) & echo $! > PIDFILE; wait")
        tunnel = START.TunnelSupervisor({})
        tunnel.process = leader
        started = time.monotonic()
        with mock.patch.object(START, "log"):
            tunnel.stop()
        elapsed = time.monotonic() - started
        self.assertGreaterEqual(elapsed, START.DESCENDANT_TERM_GRACE_SECONDS)
        self.assertLess(elapsed, START.TERM_LEADER_WAIT_SECONDS + START.DESCENDANT_TERM_GRACE_SECONDS
                        + START.POST_KILL_WAIT_SECONDS)
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")

    def test_clean_leader_exit_sends_one_term_and_reports_success(self):
        # (c) A leader that exits 0 on TERM gets exactly one group TERM and the
        # post-grace sweep. Its exit status stays 0 and nothing is logged as failed.
        import signal as _signal
        leader, grandchild = self.spawn_tree(
            "trap 'exit 0' TERM; sleep 60 & echo $! > PIDFILE; wait")
        tunnel = START.TunnelSupervisor({})
        tunnel.process = leader
        real_killpg = os.killpg
        sent = []

        def recording(pgid, sig):
            sent.append(sig)
            return real_killpg(pgid, sig)

        with mock.patch.object(START.os, "killpg", side_effect=recording), \
             mock.patch.object(START, "log") as log:
            tunnel.stop()
        self.assertEqual(sent, [_signal.SIGTERM, _signal.SIGKILL])
        self.assertEqual(leader.returncode, 0)
        self.assertFalse(any("failed" in str(c) or "abandon" in str(c)
                             for c in log.call_args_list))
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")

    def test_group_sweep_runs_before_leader_is_reaped(self):
        # (d) At the SIGKILL sweep the exited leader must still be an unreaped
        # zombie, so its pid and pgid cannot be reused by another process.
        import signal as _signal
        leader, grandchild = self.spawn_tree(
            "(trap '' TERM; exec sleep 60) & echo $! > PIDFILE; wait")
        tunnel = START.TunnelSupervisor({})
        tunnel.process = leader
        real_killpg = os.killpg
        unreaped_at_sweep = []

        def recording(pgid, sig):
            if sig == _signal.SIGKILL:
                info = os.waitid(os.P_PID, leader.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                unreaped_at_sweep.append(info is not None)
            return real_killpg(pgid, sig)

        with mock.patch.object(START.os, "killpg", side_effect=recording), \
             mock.patch.object(START, "log"):
            tunnel.stop()
        self.assertEqual(unreaped_at_sweep, [True])
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")

    def test_tunnel_crash_sweeps_group_before_restart(self):
        # The leader is killed without stop(). The tick that observes the exit
        # must group-sweep the surviving grandchild before the retry restarts.
        import signal as _signal
        import time
        leader, grandchild = self.spawn_tree(
            "(trap '' TERM; exec sleep 60) & echo $! > PIDFILE; wait")
        os.kill(leader.pid, _signal.SIGKILL)
        self.assertTrue(_wait_exited_unreaped(leader.pid), "leader was already reaped")
        tunnel = START.TunnelSupervisor({})
        tunnel.process = leader
        spawned = []
        replacement = mock.Mock(pid=4444)
        real_killpg = os.killpg
        unreaped_at_sweep = []

        def recording_killpg(pgid, sig):
            if sig == _signal.SIGKILL:
                unreaped_at_sweep.append(
                    os.waitid(os.P_PID, leader.pid,
                              os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None)
            return real_killpg(pgid, sig)

        def checking_popen(*args, **kwargs):
            # Restart must only be attempted after the old group is reaped.
            spawned.append(_pid_gone(grandchild))
            return replacement

        with mock.patch.object(START.os, "killpg", side_effect=recording_killpg), \
             mock.patch.object(START.subprocess, "Popen", side_effect=checking_popen), \
             mock.patch.object(START, "log") as log:
            now = time.monotonic()
            tunnel.tick(now)
            self.assertTrue(_pid_gone(grandchild), "grandchild survived the crash sweep")
            self.assertIsNone(tunnel.process)
            tunnel.tick(now + START.TUNNEL_RETRY_SECONDS)
            self.assertIs(tunnel.process, replacement)
        self.assertEqual(unreaped_at_sweep, [True])
        self.assertEqual(spawned, [True])
        self.assertTrue(any("process group swept" in str(c) for c in log.call_args_list))

    def test_web_crash_sweeps_group_before_restart(self):
        import orch_web_runtime
        import signal as _signal
        import time
        leader, grandchild = self.spawn_tree(
            "(trap '' TERM; exec sleep 60) & echo $! > PIDFILE; wait")
        os.kill(leader.pid, _signal.SIGKILL)
        self.assertTrue(_wait_exited_unreaped(leader.pid), "leader was already reaped")
        web = START.OrchWebSupervisor({"ORCH_WEB_AUTOSTART": "true"}, {})
        web.process = leader
        spawned = []
        replacement = mock.Mock(pid=4445)

        def checking_popen(*args, **kwargs):
            spawned.append(_pid_gone(grandchild))
            return replacement

        with mock.patch.object(orch_web_runtime, "active_release_id", return_value="a" * 64), \
             mock.patch.object(orch_web_runtime, "release_interpreter", return_value="/bin/true"), \
             mock.patch.object(START.subprocess, "Popen", side_effect=checking_popen), \
             mock.patch.object(START, "log") as log:
            now = time.monotonic()
            web.tick(now)
            self.assertTrue(_pid_gone(grandchild), "grandchild survived the crash sweep")
            self.assertIsNone(web.process)
            web.tick(now + START.ORCH_WEB_RETRY_SECONDS)
            self.assertIs(web.process, replacement)
        self.assertEqual(spawned, [True])
        self.assertTrue(any("process group swept" in str(c) for c in log.call_args_list))

    def _assert_stop_sweeps_leader_exited_before_tick(self, supervisor_factory):
        # Regression for the leader that exits between supervisor ticks and is
        # then stopped. The exited leader is an unreaped zombie, so terminate()
        # must still treat it as tracked and sweep the TERM-ignoring grandchild.
        import signal as _signal
        import time
        leader, grandchild = self.spawn_tree(
            "(trap '' TERM; exec sleep 60) & echo $! > PIDFILE; exit 0")
        self.assertTrue(_wait_exited_unreaped(leader.pid), "leader did not exit")
        self.assertIsNone(leader.returncode, "leader was reaped before stop()")
        self.assertTrue(_pid_alive(grandchild), "grandchild exited early")
        supervisor = supervisor_factory()
        supervisor.process = leader
        real_killpg = os.killpg
        sent = []
        unreaped_at_sweep = []

        def recording(pgid, sig):
            sent.append(sig)
            if sig == _signal.SIGKILL:
                unreaped_at_sweep.append(
                    os.waitid(os.P_PID, leader.pid,
                              os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None)
            return real_killpg(pgid, sig)

        started = time.monotonic()
        with mock.patch.object(START.os, "killpg", side_effect=recording), \
             mock.patch.object(START, "log") as log:
            supervisor.stop()
        elapsed = time.monotonic() - started
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")
        self.assertIsNone(supervisor.process)
        # (b) Documented bound for one group: leader wait + grace + reap.
        self.assertLess(elapsed, START.TERM_LEADER_WAIT_SECONDS
                        + START.DESCENDANT_TERM_GRACE_SECONDS
                        + START.POST_KILL_WAIT_SECONDS)
        # The TERM-ignoring grandchild is given the descendant grace first.
        self.assertGreaterEqual(elapsed, START.DESCENDANT_TERM_GRACE_SECONDS)
        self.assertEqual(sent, [_signal.SIGTERM, _signal.SIGKILL])
        self.assertEqual(unreaped_at_sweep, [True])
        self.assertEqual(leader.returncode, 0)  # reaped by terminate(), real status
        # (c) stop() observed no exit code and must not claim one.
        self.assertFalse(any("exited (" in str(c) for c in log.call_args_list),
                         log.call_args_list)

    def test_tunnel_stop_sweeps_group_of_leader_that_exited_before_stop(self):
        self._assert_stop_sweeps_leader_exited_before_tick(
            lambda: START.TunnelSupervisor({}))

    def test_web_stop_sweeps_group_of_leader_that_exited_before_stop(self):
        self._assert_stop_sweeps_leader_exited_before_tick(
            lambda: START.OrchWebSupervisor({"ORCH_WEB_AUTOSTART": "true"}, {}))

    def test_terminate_tracks_exited_unreaped_leader_directly(self):
        # terminate() itself, not only the supervisors, must keep the leader.
        import signal as _signal
        leader, grandchild = self.spawn_tree(
            "(trap '' TERM; exec sleep 60) & echo $! > PIDFILE; exit 0")
        self.assertTrue(_wait_exited_unreaped(leader.pid), "leader did not exit")
        with mock.patch.object(START, "log"):
            START.terminate([leader])
        self.assertTrue(_pid_gone(grandchild), "grandchild survived terminate()")
        self.assertEqual(leader.returncode, 0)

    def test_terminate_skips_leader_that_is_already_reaped(self):
        # Unchanged behaviour: once the leader is reaped its pgid may be reused,
        # so terminate() must not signal it (and must not wait).
        import time
        leader, grandchild = self.spawn_tree(
            "(trap '' TERM; exec sleep 60) & echo $! > PIDFILE; exit 0")
        leader.wait(timeout=5)
        self.assertEqual(leader.returncode, 0)
        started = time.monotonic()
        with mock.patch.object(START.os, "killpg") as killpg, \
             mock.patch.object(START, "log"):
            START.terminate([leader])
        self.assertLess(time.monotonic() - started, 1.0)
        killpg.assert_not_called()
        self.assertTrue(_pid_alive(grandchild), "reaped-leader group must be left alone")

    def test_unobserved_exit_status_is_not_logged_as_zero(self):
        # When the leader vanished without us observing its status, Popen.poll()
        # reports 0. The crash log must say so instead of claiming 'exited (0)'.
        proc = mock.Mock(pid=4343, returncode=None)

        def poll():
            proc.returncode = 0  # what Popen invents on ECHILD
            return 0

        proc.poll.side_effect = poll
        with mock.patch.object(START.os, "waitid", side_effect=ChildProcessError):
            self.assertTrue(START._leader_exited(proc))
        self.assertEqual(START._exit_status_text(proc), "status unobserved")

        tunnel = START.TunnelSupervisor({})
        tunnel.process = proc
        with mock.patch.object(START.os, "waitid", side_effect=ChildProcessError), \
             mock.patch.object(START.os, "killpg"), \
             mock.patch.object(START.time, "sleep"), \
             mock.patch.object(START.subprocess, "Popen", side_effect=OSError("no")), \
             mock.patch.object(START, "log") as log:
            tunnel.tick(100.0)
        message = " ".join(str(c) for c in log.call_args_list)
        self.assertIn("status unobserved", message)
        self.assertNotIn("exited (0)", message)

    def test_observed_exit_status_is_logged(self):
        proc = mock.Mock(pid=4343, returncode=3)
        with mock.patch.object(START.os, "waitid", side_effect=ChildProcessError):
            self.assertTrue(START._leader_exited(proc))
        self.assertEqual(START._exit_status_text(proc), "3")

    def test_crashed_group_reap_timeout_logs_abandonment(self):
        proc = mock.Mock(pid=4343)
        proc.wait.side_effect = subprocess.TimeoutExpired(
            "leader", START.POST_KILL_WAIT_SECONDS)
        with mock.patch.object(START.os, "killpg"), \
             mock.patch.object(START.time, "sleep"), \
             mock.patch.object(START, "log") as log:
            self.assertFalse(START._sweep_crashed_group(proc, "tunnel-client"))
        message = " ".join(str(c) for c in log.call_args_list)
        self.assertIn("not reaped after SIGKILL", message)
        self.assertIn("abandoning", message)

    def test_refuses_pid_zero_and_non_integer_groups(self):
        # os.killpg(0, ...) would signal the caller's own group; never let a
        # malformed pid through.
        import signal as _signal
        for pid in (0, -1, "42", mock.Mock()):
            proc = mock.Mock(pid=pid)
            with mock.patch.object(START.os, "killpg") as killpg, \
                 mock.patch.object(START, "log"):
                self.assertFalse(START._signal_group(proc, _signal.SIGTERM))
            killpg.assert_not_called()

    def test_never_signals_launcher_own_group(self):
        proc = mock.Mock(pid=os.getpgrp())
        proc.returncode = None
        proc.poll.return_value = None
        proc.wait.return_value = 0
        with mock.patch.object(START.os, "killpg") as killpg, mock.patch.object(START, "log"):
            START.terminate([proc])
        killpg.assert_not_called()

    def test_group_gone_or_unsignalable_does_not_raise(self):
        proc = mock.Mock(pid=4343)
        proc.returncode = None
        proc.poll.return_value = None
        proc.wait.return_value = 0
        with mock.patch.object(START.os, "killpg", side_effect=ProcessLookupError) as killpg:
            START.terminate([proc])  # group vanished before SIGTERM
        self.assertEqual(killpg.call_count, 2)
        with mock.patch.object(START.os, "killpg", side_effect=PermissionError("denied")), \
             mock.patch.object(START, "log") as log:
            START.terminate([proc])
        self.assertTrue(any("PermissionError" in str(c) for c in log.call_args_list))


class _StuckChild:
    """Fake Popen whose wait() only returns/raises according to its timeout.

    Models a child that SIGKILL cannot reap (e.g. uninterruptible D-state).
    wait() with a timeout raises TimeoutExpired after blocking up to that
    timeout; wait() without a timeout blocks until release() is called, which
    is what an unbounded wait on such a child would do.
    """

    pid = 424242

    def __init__(self):
        import threading
        self._gone = threading.Event()
        self.killed = 0
        self.wait_timeouts = []

    def kill(self):
        self.killed += 1

    def release(self):
        self._gone.set()

    def wait(self, timeout=None):
        self.wait_timeouts.append(timeout)
        if self._gone.wait(timeout):
            return -9
        raise subprocess.TimeoutExpired("stuck-child", timeout)


class RelayChildTerminationTests(unittest.TestCase):
    """Issue #706: the wrapper's post-SIGKILL wait must stay bounded."""

    def _run_bounded(self, func, limit):
        """Run func in a thread; fail (instead of hanging) if it exceeds limit."""
        import threading
        import time
        result = {}

        def target():
            try:
                result["value"] = func()
            except BaseException as exc:  # noqa: BLE001 - surfaced to the test
                result["error"] = exc

        thread = threading.Thread(target=target, daemon=True)
        started = time.monotonic()
        thread.start()
        thread.join(limit)
        result["elapsed"] = time.monotonic() - started
        result["hung"] = thread.is_alive()
        return result

    def test_real_child_that_ignores_sigterm_is_killed_and_reaped(self):
        import signal
        import sys
        import time
        child = subprocess.Popen(
            [sys.executable, "-c",
             "import signal,sys,time;"
             "signal.signal(signal.SIGTERM, signal.SIG_IGN);"
             "print('ready', flush=True);time.sleep(60)"],
            stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: child.poll() is None and (child.kill(), child.wait()))
        self.addCleanup(child.stdout.close)
        self.assertEqual(child.stdout.readline().strip(), "ready")
        child.send_signal(signal.SIGTERM)
        with self.assertRaises(subprocess.TimeoutExpired):
            child.wait(timeout=0.3)  # proves SIGTERM alone does not stop it
        started = time.monotonic()
        with mock.patch.object(START, "log") as log:
            reaped = START._terminate_relay_child(child, "relay wrapper")
        self.assertTrue(reaped)
        self.assertLess(time.monotonic() - started, START.POST_KILL_WAIT_SECONDS)
        self.assertEqual(child.returncode, -signal.SIGKILL)
        log.assert_not_called()

    def test_unkillable_child_wait_is_bounded_and_logs_abandonment(self):
        child = _StuckChild()
        self.addCleanup(child.release)
        with mock.patch.object(START, "POST_KILL_WAIT_SECONDS", 0.3), \
             mock.patch.object(START, "log") as log:
            result = self._run_bounded(
                lambda: START._terminate_relay_child(child, "relay wrapper"), 3)
        self.assertFalse(result["hung"], "post-SIGKILL wait is unbounded")
        self.assertNotIn("error", result)  # TimeoutExpired must not escape
        self.assertIs(result["value"], False)  # never reported as reaped
        self.assertLess(result["elapsed"], 2.0)
        self.assertEqual(child.killed, 1)
        self.assertEqual(child.wait_timeouts, [0.3])
        messages = [str(c.args[0]) for c in log.call_args_list]
        self.assertEqual(
            messages, ["relay wrapper: child did not exit after SIGKILL; abandoning it"])
        self.assertFalse(any("exited" in m for m in messages))

    def test_wrapper_main_uses_bounded_helper_and_still_reraises(self):
        import signal
        child = _StuckChild()
        self.addCleanup(child.release)
        recorder = mock.Mock()
        recorder.signums = (signal.SIGTERM,)
        recorder.pending.return_value = (signal.SIGTERM, {"pid": 1, "signo": signal.SIGTERM})
        with mock.patch.object(START, "SignalProvenanceRecorder", return_value=recorder), \
             mock.patch.object(START.subprocess, "Popen", return_value=child), \
             mock.patch.object(START.os, "kill") as os_kill, \
             mock.patch.object(START, "RELAY_STOP_GRACE_SECONDS", 0.2), \
             mock.patch.object(START, "POST_KILL_WAIT_SECONDS", 0.3), \
             mock.patch.object(START, "log") as log:
            result = self._run_bounded(
                lambda: START.relay_wrapper_main(["relay-shell"]), 3)
        self.assertFalse(result["hung"], "relay_wrapper_main hung after SIGKILL")
        self.assertNotIn("error", result)
        self.assertEqual(result["value"], 128 + signal.SIGTERM)
        os_kill.assert_called_once_with(child.pid, signal.SIGTERM)  # forwarded signal
        self.assertEqual(child.killed, 1)
        self.assertEqual(child.wait_timeouts, [0.2, 0.3])  # grace, then bounded
        recorder.reraise.assert_called_once_with(signal.SIGTERM)
        messages = [str(c.args[0]) for c in log.call_args_list]
        self.assertIn("relay wrapper: child did not exit after SIGKILL; abandoning it", messages)


if __name__ == "__main__":
    unittest.main()
