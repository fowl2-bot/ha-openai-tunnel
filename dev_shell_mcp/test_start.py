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
        with mock.patch.object(START.os, "killpg"), \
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
        self.assertEqual(stages["tunnel"], [5, START.POST_KILL_WAIT_SECONDS])
        self.assertEqual(stages["web"], [5, START.POST_KILL_WAIT_SECONDS])
        self.assertEqual(stages["t3"], [START.T3_SHUTDOWN_SECONDS, START.T3_SIGKILL_WAIT_SECONDS])
        self.assertEqual(stages["cron"], [5, START.POST_KILL_WAIT_SECONDS])
        self.assertEqual(stages["relay"],
                         [START.RELAY_STOP_GRACE_SECONDS + 5, START.POST_KILL_WAIT_SECONDS])
        self.assertEqual(stages["children"], [])

    def test_sequential_worst_case_fits_ha_stop_timeout(self):
        import yaml
        config = yaml.safe_load(Path(__file__).with_name("config.yaml").read_text())
        ha_timeout = config["timeout"]
        self.assertEqual(ha_timeout, 120)
        stages = self.stop_waits_in_finally_order()
        # 0.5s is the main-loop sleep before the stop path starts.
        worst = sum(sum(waits) for waits in stages.values()) + 0.5
        self.assertEqual(sum(sum(waits) for waits in stages.values()), 115)
        self.assertLess(worst, ha_timeout, "shutdown budget no longer fits the HA stop timeout")


if __name__ == "__main__":
    unittest.main()
