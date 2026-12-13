"""Focused tests for dev_shell_mcp.start.environments."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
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
        "ORCH_TUNNEL_AUTOSTART": "false",
        "ORCH_TUNNEL_ID": "",
        "ORCH_TUNNEL_API_KEY": "",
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
            shell, tunnel, _ = START.environments(options())
        self.assertEqual(
            shell["PATH"],
            f"{LOCAL_BIN}:/usr/local/bin:/usr/bin:/bin",
        )

    def test_preserves_existing_path_entries(self):
        path = "/custom/bin:/usr/local/bin:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, _, _ = START.environments(options())
        self.assertEqual(shell["PATH"], f"{LOCAL_BIN}:{path}")

    def test_avoids_duplicate_when_already_present(self):
        path = f"/usr/local/bin:{LOCAL_BIN}:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, _, _ = START.environments(options())
        self.assertEqual(shell["PATH"].split(":").count(LOCAL_BIN), 1)
        self.assertTrue(shell["PATH"].startswith(f"{LOCAL_BIN}:"))

    def test_avoids_duplicate_when_already_first(self):
        path = f"{LOCAL_BIN}:/usr/local/bin:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, _, _ = START.environments(options())
        self.assertEqual(shell["PATH"], path)

    def test_tunnel_path_unchanged(self):
        path = "/usr/local/bin:/usr/bin:/bin"
        with mock.patch.dict(os.environ, self.env(PATH=path), clear=True):
            shell, tunnel, _ = START.environments(options())
        self.assertEqual(tunnel["PATH"], path)
        self.assertNotEqual(shell["PATH"], tunnel["PATH"])

    def test_watcher_configuration_is_not_inherited_by_shared_children(self):
        with mock.patch.dict(os.environ, self.env(ORCH_T3_PROVIDER_BINDINGS="{fixture}",
                             ORCH_T3_WAKE_ENABLE="true", ORCH_T3_ROUTINE_WAKE_ENABLE="1", ORCH_T3_API_ORIGIN="fixture",
                             ORCH_T3_TOKEN_FILE="fixture", ORCH_T3_LOCAL_AUTH="1",
                             ORCH_T3_INDEX_FILE="fixture"), clear=True):
            shell, tunnel, _ = START.environments(options())
        for env in (shell, tunnel):
            self.assertFalse(any(k.startswith("ORCH_T3_") for k in env))

    def test_tunnel_keeps_credential_isolation(self):
        with mock.patch.dict(os.environ, self.env(), clear=True):
            shell, tunnel, _ = START.environments(options())
        self.assertNotIn("CONTROL_PLANE_API_KEY", shell)
        self.assertNotIn("CONTROL_PLANE_TUNNEL_ID", shell)
        self.assertEqual(tunnel["CONTROL_PLANE_API_KEY"], "key")
        self.assertEqual(tunnel["CONTROL_PLANE_TUNNEL_ID"], "id")
        self.assertIsNone(START.environments(options())[2])

    def test_optional_orch_tunnel_has_separate_identity_and_unix_socket_url(self):
        configured = {**options(), "ORCH_TUNNEL_AUTOSTART": "true",
                      "ORCH_TUNNEL_ID": "orch-id", "ORCH_TUNNEL_API_KEY": "orch-key"}
        with mock.patch.dict(os.environ, self.env(ORCH_TUNNEL_API_KEY="host-secret",
                                                  ORCH_TUNNEL_ID="host-id"), clear=True):
            shell, tunnel, orch_tunnel = START.environments(configured)
        self.assertIsNotNone(orch_tunnel)
        self.assertNotIn("ORCH_TUNNEL_API_KEY", shell)
        self.assertEqual(tunnel["CONTROL_PLANE_API_KEY"], "key")
        self.assertEqual(orch_tunnel["CONTROL_PLANE_TUNNEL_ID"], "orch-id")
        self.assertEqual(orch_tunnel["CONTROL_PLANE_API_KEY"], "orch-key")
        self.assertEqual(orch_tunnel["HOME"], "/data/orch-tunnel-home")
        self.assertEqual(orch_tunnel["MCP_SERVER_URL"],
                         "channel=main,url=http://orch-mcp/mcp,unix-socket=/data/orch-mcp/orch.sock")

    def test_orch_tunnel_requires_both_credentials_only_when_enabled(self):
        content = {"CONTROL_PLANE_TUNNEL_ID": "shell", "CONTROL_PLANE_API_KEY": "shell-key",
                   "ORCH_TUNNEL_AUTOSTART": "true"}
        with mock.patch.object(START, "OPTIONS_FILE", Path("/tmp/nonexistent-devshell-options")), \
             mock.patch.dict(os.environ, content, clear=True):
            with self.assertRaisesRegex(RuntimeError, "ORCH_TUNNEL_ID and ORCH_TUNNEL_API_KEY"):
                START.read_options()


class OrchTunnelCredentialNormalizationTests(unittest.TestCase):
    def _read_env(self, content):
        with mock.patch.object(START, "OPTIONS_FILE", Path("/tmp/nonexistent-devshell-options")), \
             mock.patch.dict(os.environ, content, clear=True):
            return START.read_options()

    def _read_file(self, content):
        with tempfile.TemporaryDirectory() as td:
            options = Path(td) / "options.json"
            options.write_text(json.dumps(content), encoding="utf-8")
            with mock.patch.object(START, "OPTIONS_FILE", options):
                return START.read_options()

    def test_absent_credentials_disabled_default(self):
        # Upgrade/prior option set: no ORCH_TUNNEL_* keys at all.
        opts = self._read_env({
            "CONTROL_PLANE_TUNNEL_ID": "shell",
            "CONTROL_PLANE_API_KEY": "shell-key",
        })
        self.assertEqual(opts["ORCH_TUNNEL_AUTOSTART"], "false")
        self.assertEqual(opts["ORCH_TUNNEL_ID"], "")
        self.assertEqual(opts["ORCH_TUNNEL_API_KEY"], "")

    def test_null_credentials_disabled_via_options_file(self):
        opts = self._read_file({
            "CONTROL_PLANE_TUNNEL_ID": "shell",
            "CONTROL_PLANE_API_KEY": "shell-key",
            "ORCH_TUNNEL_AUTOSTART": False,
            "ORCH_TUNNEL_ID": None,
            "ORCH_TUNNEL_API_KEY": None,
        })
        self.assertEqual(opts["ORCH_TUNNEL_AUTOSTART"], "false")
        self.assertEqual(opts["ORCH_TUNNEL_ID"], "")
        self.assertEqual(opts["ORCH_TUNNEL_API_KEY"], "")

    def test_empty_credentials_disabled(self):
        opts = self._read_env({
            "CONTROL_PLANE_TUNNEL_ID": "shell",
            "CONTROL_PLANE_API_KEY": "shell-key",
            "ORCH_TUNNEL_AUTOSTART": "false",
            "ORCH_TUNNEL_ID": "",
            "ORCH_TUNNEL_API_KEY": "",
        })
        self.assertEqual(opts["ORCH_TUNNEL_ID"], "")
        self.assertEqual(opts["ORCH_TUNNEL_API_KEY"], "")

    def test_missing_credentials_enabled_fails(self):
        with self.assertRaisesRegex(RuntimeError, "ORCH_TUNNEL_ID and ORCH_TUNNEL_API_KEY"):
            self._read_env({
                "CONTROL_PLANE_TUNNEL_ID": "shell",
                "CONTROL_PLANE_API_KEY": "shell-key",
                "ORCH_TUNNEL_AUTOSTART": "true",
            })

    def test_null_credentials_enabled_fails(self):
        with self.assertRaisesRegex(RuntimeError, "ORCH_TUNNEL_ID and ORCH_TUNNEL_API_KEY"):
            self._read_file({
                "CONTROL_PLANE_TUNNEL_ID": "shell",
                "CONTROL_PLANE_API_KEY": "shell-key",
                "ORCH_TUNNEL_AUTOSTART": True,
                "ORCH_TUNNEL_ID": None,
                "ORCH_TUNNEL_API_KEY": None,
            })

    def test_empty_credentials_enabled_fails(self):
        with self.assertRaisesRegex(RuntimeError, "ORCH_TUNNEL_ID and ORCH_TUNNEL_API_KEY"):
            self._read_env({
                "CONTROL_PLANE_TUNNEL_ID": "shell",
                "CONTROL_PLANE_API_KEY": "shell-key",
                "ORCH_TUNNEL_AUTOSTART": "true",
                "ORCH_TUNNEL_ID": "",
                "ORCH_TUNNEL_API_KEY": "",
            })

    def test_valid_credentials_disabled_preserved(self):
        opts = self._read_env({
            "CONTROL_PLANE_TUNNEL_ID": "shell",
            "CONTROL_PLANE_API_KEY": "shell-key",
            "ORCH_TUNNEL_AUTOSTART": "false",
            "ORCH_TUNNEL_ID": " orch-id ",
            "ORCH_TUNNEL_API_KEY": " orch-key ",
        })
        self.assertEqual(opts["ORCH_TUNNEL_AUTOSTART"], "false")
        self.assertEqual(opts["ORCH_TUNNEL_ID"], "orch-id")
        self.assertEqual(opts["ORCH_TUNNEL_API_KEY"], "orch-key")

    def test_valid_credentials_enabled_preserved(self):
        opts = self._read_env({
            "CONTROL_PLANE_TUNNEL_ID": "shell",
            "CONTROL_PLANE_API_KEY": "shell-key",
            "ORCH_TUNNEL_AUTOSTART": "true",
            "ORCH_TUNNEL_ID": "orch-id",
            "ORCH_TUNNEL_API_KEY": "orch-key",
        })
        self.assertEqual(opts["ORCH_TUNNEL_AUTOSTART"], "true")
        self.assertEqual(opts["ORCH_TUNNEL_ID"], "orch-id")
        self.assertEqual(opts["ORCH_TUNNEL_API_KEY"], "orch-key")

    def test_control_plane_credentials_unchanged(self):
        opts = self._read_env({
            "CONTROL_PLANE_TUNNEL_ID": " shell-id ",
            "CONTROL_PLANE_API_KEY": " shell-key ",
            "ORCH_TUNNEL_AUTOSTART": "false",
            "ORCH_TUNNEL_ID": None if False else "",
            "ORCH_TUNNEL_API_KEY": "",
        })
        self.assertEqual(opts["CONTROL_PLANE_TUNNEL_ID"], "shell-id")
        self.assertEqual(opts["CONTROL_PLANE_API_KEY"], "shell-key")


class DevShellManifestTests(unittest.TestCase):
    def _manifest(self):
        try:
            import yaml
        except ModuleNotFoundError as exc:
            self.skipTest(f"PyYAML unavailable: {exc}")
        manifest = Path(__file__).with_name("config.yaml")
        return yaml.safe_load(manifest.read_text(encoding="utf-8"))

    def test_optional_orch_tunnel_defaults_are_empty_strings(self):
        manifest = self._manifest()
        options = manifest["options"]
        schema = manifest["schema"]
        self.assertFalse(options["ORCH_TUNNEL_AUTOSTART"])
        self.assertEqual(options["ORCH_TUNNEL_ID"], "")
        self.assertEqual(options["ORCH_TUNNEL_API_KEY"], "")
        self.assertIsInstance(options["ORCH_TUNNEL_ID"], str)
        self.assertIsInstance(options["ORCH_TUNNEL_API_KEY"], str)
        self.assertEqual(schema["ORCH_TUNNEL_ID"], "str?")
        self.assertEqual(schema["ORCH_TUNNEL_API_KEY"], "password?")

    def test_control_plane_credentials_remain_required(self):
        manifest = self._manifest()
        self.assertIsNone(manifest["options"]["CONTROL_PLANE_TUNNEL_ID"])
        self.assertEqual(manifest["schema"]["CONTROL_PLANE_TUNNEL_ID"], "str")
        self.assertEqual(manifest["schema"]["CONTROL_PLANE_API_KEY"], "password")
        self.assertNotIn("CONTROL_PLANE_API_KEY", manifest["options"])


class OptionalSupervisorTests(unittest.TestCase):
    def test_tunnel_supervisor_uses_requested_user_and_args(self):
        supervisor = START.TunnelSupervisor({"safe": "env"}, user="orch-tunnel",
                                            args=("--mcp.server-url=channel=main,url=http://orch-mcp/mcp,unix-socket=/data/orch-mcp/orch.sock",))
        popen = mock.Mock()
        with mock.patch.object(START.subprocess, "Popen", return_value=popen) as launch:
            supervisor.tick(100)
        self.assertEqual(launch.call_args.args[0][1], "orch-tunnel")
        self.assertIn("--mcp.server-url=channel=main,url=http://orch-mcp/mcp,unix-socket=/data/orch-mcp/orch.sock",
                      launch.call_args.args[0])

    def test_orch_mcp_supervisor_does_not_start_when_disabled(self):
        supervisor = START.OrchMcpSupervisor(False, {"safe": "env"})
        with mock.patch.object(START.subprocess, "Popen") as launch:
            supervisor.tick(100)
        launch.assert_not_called()

    def test_orch_mcp_supervisor_restarts_only_on_release_change(self):
        selected = ["a" * 64]
        runtime = types.SimpleNamespace(active_release_id=lambda: selected[0])
        process = mock.Mock(pid=0, poll=lambda: None, returncode=None)
        supervisor = START.OrchMcpSupervisor(True, {"safe": "env"})
        with mock.patch.dict(START.sys.modules, {"orch_web_runtime": runtime}), \
             mock.patch.object(START.subprocess, "Popen", return_value=process) as launch, \
             mock.patch.object(START, "terminate") as stop:
            supervisor.tick(100)
            supervisor.tick(101)
            self.assertEqual(launch.call_count, 1)
            selected[0] = "b" * 64
            supervisor.tick(102)
        self.assertEqual(launch.call_count, 2)
        stop.assert_called_once_with([process])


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
             mock.patch.object(start, "environments", return_value=({}, {}, None)), \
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
        self.assertEqual(stages["t3"], [START.T3_SHUTDOWN_SECONDS, START.DESCENDANT_TERM_GRACE_SECONDS,
                                        START.T3_SIGKILL_WAIT_SECONDS])
        self.assertEqual(stages["cron"], [START.TERM_LEADER_WAIT_SECONDS, START.POST_KILL_WAIT_SECONDS])
        self.assertEqual(stages["relay"],
                         [START.RELAY_STOP_GRACE_SECONDS + 5, START.POST_KILL_WAIT_SECONDS])
        self.assertEqual(stages["children"], [])

    def test_sigkill_wait_constants_are_equal(self):
        """Ensure T3_SIGKILL_WAIT_SECONDS equals POST_KILL_WAIT_SECONDS."""
        self.assertEqual(START.T3_SIGKILL_WAIT_SECONDS, START.POST_KILL_WAIT_SECONDS,
                         "T3_SIGKILL_WAIT_SECONDS must equal POST_KILL_WAIT_SECONDS")

    def test_plain_stage_sum_is_119s_and_leaves_no_room_for_in_flight_tick_work(self):
        stages = self.stop_waits_in_finally_order()
        total = sum(sum(waits) for waits in stages.values())
        # tunnel, web and T3 each include DESCENDANT_TERM_GRACE_SECONDS (2s): 115 + 2 + 2 + 2.
        self.assertEqual(total, 121)
        import yaml
        config = yaml.safe_load(Path(__file__).with_name("config.yaml").read_text())
        self.assertEqual(config["timeout"], 120)
        # The 119s chain starts only after the tick that was running when the
        # signal arrived has finished (PEP 475 resumes interrupted waits). The
        # in-flight tail alone is larger than the 1s of headroom, so the
        # per-stage waits alone cannot prove the 120s budget; the global
        # deadline (ShutdownDeadlineTests) does.
        in_flight_tail = (START.DESCENDANT_TERM_GRACE_SECONDS + START.POST_KILL_WAIT_SECONDS  # T3 sweep
                          + (START.TERM_LEADER_WAIT_SECONDS + START.DESCENDANT_TERM_GRACE_SECONDS
                             + START.POST_KILL_WAIT_SECONDS)  # web release-change stop
                          + (START.DESCENDANT_TERM_GRACE_SECONDS + START.POST_KILL_WAIT_SECONDS)  # tunnel sweep
                          + 15 + (START.TERM_LEADER_WAIT_SECONDS + START.POST_KILL_WAIT_SECONDS)  # cron install + stop
                          + 0.5)  # loop sleep
        self.assertGreater(total + in_flight_tail, config["timeout"])
        self.assertLess(START.SHUTDOWN_BUDGET_SECONDS + 6 * START.SHUTDOWN_REAP_FLOOR_SECONDS,
                        config["timeout"])
        self.assertLess(START.SHUTDOWN_BUDGET_SECONDS, total)


class _VirtualClock:
    """Fake time module: sleeps and bounded waits advance a virtual clock."""

    def __init__(self, start=1000.0):
        self.now = start

    def monotonic(self):
        return self.now

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class ShutdownDeadlineTests(unittest.TestCase):
    """The 120s HA stop timeout holds even when a tick is in flight at SIGTERM."""

    class Hung:
        """Ignores TERM and KILL: every wait() burns its full timeout."""

        def __init__(self, clock, pid, exited=False):
            self.clock, self.pid, self.exited = clock, pid, exited
            self.returncode = None

        def poll(self):
            return None

        def wait(self, timeout=None):
            if timeout is None:
                raise AssertionError("unbounded wait on the shutdown path")
            self.clock.now += timeout
            raise subprocess.TimeoutExpired("hung", timeout)

    def _scenario(self, deadline_enabled):
        """SIGTERM arrives at the start of a worst-case loop iteration.

        The in-flight iteration (t3, web, tunnel, cron, relay ticks and the
        0.5s sleep) runs to completion, then main()'s finally chain runs on
        replacement processes that also ignore TERM and KILL. Returns
        (elapsed virtual seconds, {pid: set(signals)}, final processes).
        """
        clock = _VirtualClock()
        signals = {}
        next_pid = iter(range(5000, 6000))
        opts = {"T3_AUTOSTART": "true", "ORCH_WEB_AUTOSTART": "true", "CRON_AUTOSTART": "true"}
        fake_web_runtime = types.SimpleNamespace(
            parse_tailnet=lambda peer, logins: (None, frozenset()),
            active_release_id=lambda: "release-b",
            release_interpreter=lambda release: "/bin/python",
        )

        def hung(exited=False):
            return self.Hung(clock, next(next_pid), exited)

        def killpg(pid, sig):
            signals.setdefault(pid, set()).add(sig)

        def leader_exits_late(process, timeout):
            # Worst case for a group: the leader exits only at the end of its
            # wait, so the descendant grace and the reap still follow.
            clock.now += timeout
            return True

        def install(*args, **kwargs):
            clock.now += 15  # crontab install runs to its 15s timeout
            return True

        with mock.patch.object(START, "time", clock), \
             mock.patch.object(START, "STOP", False), \
             mock.patch.object(START, "SHUTDOWN_STARTED_AT", None), \
             mock.patch.dict(sys.modules, {"orch_web_runtime": fake_web_runtime}), \
             mock.patch.object(START.os, "killpg", side_effect=killpg), \
             mock.patch.object(START, "_wait_leader_exit", side_effect=leader_exits_late), \
             mock.patch.object(START, "_leader_exited",
                               side_effect=lambda process: getattr(process, "exited", False)), \
             mock.patch.object(START, "install_cron_jobs", side_effect=install), \
             mock.patch.object(START.subprocess, "Popen", side_effect=lambda *a, **k: hung()), \
             mock.patch.object(START.T3Supervisor, "_maintenance_held", return_value=True), \
             mock.patch.object(START.CronSupervisor, "_jobs_mtime", return_value=42), \
             mock.patch.object(START, "append_relay_event"), \
             mock.patch.object(START, "log"):
            if not deadline_enabled:
                clamp_patch = mock.patch.object(
                    START, "_shutdown_clamp", side_effect=lambda seconds, floor=0.0: seconds)
                clamp_patch.start()
                self.addCleanup(clamp_patch.stop)
            t3 = START.T3Supervisor(opts, {})
            web = START.OrchWebSupervisor(opts, {})
            tunnel = START.TunnelSupervisor({})
            cron = START.CronSupervisor(opts, {})
            relay = START.RelayShellSupervisor({})
            # State in flight when SIGTERM lands:
            t3.process = hung(exited=True)      # maintenance stop: leader exited, sweep
            t3.stop_requested_at = clock.now
            web.process = hung()                # activated release changed: stop+restart
            web.release_id = "release-a"
            tunnel.process = hung(exited=True)  # crash sweep
            cron.process = hung()               # jobs changed: install + restart
            cron.installed_mtime = None
            relay.process = hung()
            relay.ready = True

            started = clock.now
            START.on_signal(15, None)
            self.assertTrue(START.STOP)
            now = clock.now
            t3.tick(now)
            web.tick(now)
            tunnel.tick(now)
            cron.tick(now)
            relay.tick(now)
            clock.sleep(0.5)

            # main()'s finally chain, on processes that ignore TERM and KILL.
            final = {"tunnel": hung(), "web": hung(), "t3": hung(), "cron": hung(),
                     "relay": hung()}
            tunnel.process, web.process, t3.process = final["tunnel"], final["web"], final["t3"]
            cron.process, relay.process = final["cron"], final["relay"]
            t3.stop_requested_at = None
            t3.kill_sent = False
            for sup in (tunnel, web, t3, cron, relay):
                sup.stop()
            START.terminate([])
            elapsed = clock.now - started
        return elapsed, signals, final

    def test_in_flight_tick_plus_stop_chain_fits_ha_timeout(self):
        elapsed, signals, final = self._scenario(deadline_enabled=True)
        self.assertLess(elapsed, 120, f"stop took {elapsed}s of virtual time")
        self.assertLessEqual(
            elapsed, START.SHUTDOWN_BUDGET_SECONDS + 6 * START.SHUTDOWN_REAP_FLOOR_SECONDS)
        # Nothing is skipped: every process still got TERM and then KILL.
        for name, process in final.items():
            self.assertEqual(signals.get(process.pid), {START.signal.SIGTERM, START.signal.SIGKILL},
                             f"{name} was not TERMed and KILLed")

    def test_same_scenario_without_the_deadline_overruns_ha_timeout(self):
        elapsed, _, _ = self._scenario(deadline_enabled=False)
        self.assertGreater(elapsed, 120)

    def test_clamp_is_inert_outside_a_shutdown(self):
        clock = _VirtualClock()
        with mock.patch.object(START, "time", clock), \
             mock.patch.object(START, "STOP", False), \
             mock.patch.object(START, "SHUTDOWN_STARTED_AT", None):
            self.assertEqual(START._shutdown_clamp(60), 60)
            # A stale stamp from an earlier run must not clamp when STOP is unset.
            with mock.patch.object(START, "SHUTDOWN_STARTED_AT", clock.now - 1000):
                self.assertEqual(START._shutdown_clamp(60), 60)

    def test_clamp_limits_to_remaining_budget_with_floor(self):
        clock = _VirtualClock()
        with mock.patch.object(START, "time", clock), \
             mock.patch.object(START, "STOP", True), \
             mock.patch.object(START, "SHUTDOWN_STARTED_AT", clock.now):
            self.assertEqual(START._shutdown_clamp(5), 5)
            clock.now += START.SHUTDOWN_BUDGET_SECONDS - 3
            self.assertAlmostEqual(START._shutdown_clamp(60), 3)
            clock.now += 10
            self.assertEqual(START._shutdown_clamp(5), 0.0)
            self.assertEqual(START._shutdown_clamp(5, floor=0.2), 0.2)

    def test_on_signal_stamps_only_the_first_signal(self):
        clock = _VirtualClock()
        with mock.patch.object(START, "time", clock), \
             mock.patch.object(START, "STOP", False), \
             mock.patch.object(START, "LAST_SIGNAL_NUMBER", None), \
             mock.patch.object(START, "SHUTDOWN_STARTED_AT", None):
            START.on_signal(15, None)
            first = START.SHUTDOWN_STARTED_AT
            clock.now += 30
            START.on_signal(2, None)
            self.assertEqual(START.SHUTDOWN_STARTED_AT, first)


class T3MaintenanceEscalationTests(unittest.TestCase):
    """Hold clear must not forget a stop that is still draining (finding 1)."""

    def test_hold_clear_keeps_sigkill_escalation_and_defers_restart(self):
        with tempfile.TemporaryDirectory() as d:
            marker = Path(d) / "stop"
            t3 = START.T3Supervisor({"T3_AUTOSTART": "true"}, {})
            proc = mock.MagicMock(pid=12345)
            proc.poll.return_value = None
            with mock.patch.object(START, "T3_STOP_FILE", marker), \
                 mock.patch.object(START, "T3_STOP_MARKER_OWNER_UID", os.geteuid()), \
                 mock.patch.object(START.subprocess, "Popen", return_value=proc) as launch, \
                 mock.patch.object(START.os, "killpg") as kill, \
                 mock.patch.object(START, "log"):
                t3.tick(0)
                self.assertEqual(launch.call_count, 1)
                marker.touch()
                t3.tick(1)  # hold: SIGTERM requested, T3 ignores it
                self.assertEqual(t3.stop_requested_at, 1)
                marker.unlink()
                t3.tick(2)  # hold cleared while the stop is still draining
                self.assertFalse(t3.maintenance_stopped)
                self.assertEqual(t3.stop_requested_at, 1, "stop clock was reset by hold clear")
                self.assertIs(t3.process, proc)
                self.assertEqual(launch.call_count, 1, "restarted before the stop completed")
                t3.tick(1 + START.T3_SHUTDOWN_SECONDS)  # grace expires: escalate
                self.assertEqual(kill.call_args_list, [
                    mock.call(12345, START.signal.SIGTERM),
                    mock.call(12345, START.signal.SIGKILL),
                ])
                self.assertEqual(launch.call_count, 1)
                proc.poll.return_value = -9  # SIGKILL reaped
                t3.tick(2 + START.T3_SHUTDOWN_SECONDS)
                self.assertEqual(launch.call_count, 2, "no restart after the stop completed")
                self.assertIsNone(t3.stop_requested_at)
                self.assertFalse(t3.kill_sent)


class CronRelayKillpgErrorTests(unittest.TestCase):
    """cron and relay stop paths survive non-ProcessLookup OSError (finding 4)."""

    def _proc(self, wait_timeouts):
        proc = mock.MagicMock(pid=12345)
        proc.returncode = None
        proc.poll.return_value = None
        proc.wait.side_effect = [subprocess.TimeoutExpired("p", 1)] * wait_timeouts + [0] * 2
        return proc

    def test_cron_stop_survives_permission_error_and_still_escalates(self):
        cron = START.CronSupervisor({"CRON_AUTOSTART": "true"}, {})
        cron.process = self._proc(wait_timeouts=2)
        with mock.patch.object(START.os, "killpg", side_effect=PermissionError("denied")) as kill, \
             mock.patch.object(START, "log") as log:
            cron.stop()
        self.assertEqual([c.args[1] for c in kill.call_args_list],
                         [START.signal.SIGTERM, START.signal.SIGKILL])
        self.assertIsNone(cron.process)
        self.assertTrue(any("PermissionError" in str(c) for c in log.call_args_list))

    def test_relay_stop_survives_permission_error_and_still_escalates(self):
        relay = START.RelayShellSupervisor({})
        relay.process = self._proc(wait_timeouts=2)
        with mock.patch.object(START.os, "killpg", side_effect=PermissionError("denied")) as kill, \
             mock.patch.object(START, "append_relay_event"), \
             mock.patch.object(START, "log") as log:
            relay.stop()
        self.assertEqual([c.args[1] for c in kill.call_args_list],
                         [START.signal.SIGTERM, START.signal.SIGKILL])
        self.assertIsNone(relay.process)
        self.assertTrue(relay.stop_requested)
        self.assertTrue(any("PermissionError" in str(c) for c in log.call_args_list))

    def test_relay_tick_startup_kill_deadline_survives_permission_error(self):
        relay = START.RelayShellSupervisor({})
        relay.process = self._proc(wait_timeouts=0)
        relay.startup_timed_out = True
        relay.startup_stop_deadline = 5.0
        with mock.patch.object(START.os, "killpg", side_effect=PermissionError("denied")) as kill, \
             mock.patch.object(START, "append_relay_event") as event, \
             mock.patch.object(START, "log"):
            relay.tick(10.0)
        kill.assert_called_once_with(12345, START.signal.SIGKILL)
        self.assertIsNone(relay.startup_stop_deadline)
        event.assert_called_once()

    def test_relay_tick_startup_timeout_survives_send_signal_permission_error(self):
        relay = START.RelayShellSupervisor({})
        relay.process = self._proc(wait_timeouts=0)
        relay.process.send_signal.side_effect = PermissionError("denied")
        relay.started_at = 0.0
        with mock.patch.object(START, "is_listening", return_value=False), \
             mock.patch.object(START, "append_relay_event"), \
             mock.patch.object(START, "log") as log:
            relay.tick(float(START.RELAY_START_TIMEOUT_SECONDS))
        self.assertTrue(relay.startup_timed_out)
        self.assertIsNotNone(relay.startup_stop_deadline)
        self.assertTrue(any("PermissionError" in str(c) for c in log.call_args_list))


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

    # Leader waits (or exits 0) while a same-group grandchild ignores SIGTERM.
    # The subshell signals READYFILE strictly after `trap '' TERM` is installed
    # so callers cannot race SIGTERM against trap setup.
    SLEEPER_TREE = (
        "(trap '' TERM; : > READYFILE; exec sleep 60) & "
        "echo $! > PIDFILE.tmp && mv PIDFILE.tmp PIDFILE; wait"
    )
    EXITED_LEADER_SLEEPER_TREE = (
        "(trap '' TERM; : > READYFILE; exec sleep 60) & "
        "echo $! > PIDFILE.tmp && mv PIDFILE.tmp PIDFILE; exit 0"
    )

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.pidfile = Path(self._tmp.name) / "grandchild.pid"
        self.readyfile = Path(self._tmp.name) / "grandchild.ready"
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
        """Start a session-leading sh tree; return (leader, grandchild_pid).

        Fixture scripts must write the grandchild PID to PIDFILE and create
        READYFILE strictly after all signal traps/setup are installed.
        """
        import time
        self.assertIn("READYFILE", script, "fixture must signal READYFILE after setup")
        self.pidfile.unlink(missing_ok=True)
        self.readyfile.unlink(missing_ok=True)
        script = (script
                  .replace("PIDFILE", str(self.pidfile))
                  .replace("READYFILE", str(self.readyfile)))
        leader = subprocess.Popen(
            ["sh", "-c", script], start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.spawned.append(leader)
        deadline = time.monotonic() + 5
        pid_text = ""
        while time.monotonic() < deadline:
            if self.readyfile.exists() and self.pidfile.exists():
                pid_text = self.pidfile.read_text().strip()
                if pid_text:
                    break
            time.sleep(0.01)
        self.assertTrue(self.readyfile.exists(), "fixture did not signal readiness")
        self.assertTrue(self.pidfile.exists(), "grandchild did not start")
        self.assertTrue(pid_text, "grandchild pidfile was empty")
        grandchild = int(pid_text)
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
        leader, grandchild = self.spawn_tree(
            "(: > READYFILE; exec sleep 60) & "
            "echo $! > PIDFILE.tmp && mv PIDFILE.tmp PIDFILE; wait")
        tunnel = START.TunnelSupervisor({})
        tunnel.process = leader
        with mock.patch.object(START, "log"):
            tunnel.stop()
        self.assertIsNone(tunnel.process)
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")

    def test_tunnel_stop_sweeps_grandchild_that_ignores_term(self):
        # The leader exits on SIGTERM, but the grandchild ignores it. Only the
        # post-exit group sweep can reap it.
        leader, grandchild = self.spawn_tree(self.SLEEPER_TREE)
        tunnel = START.TunnelSupervisor({})
        tunnel.process = leader
        with mock.patch.object(START, "log"):
            tunnel.stop()
        self.assertTrue(_pid_gone(grandchild), "grandchild survived stop")

    def test_tunnel_leader_ignoring_sigterm_is_group_killed_within_bound(self):
        import time
        leader, grandchild = self.spawn_tree(
            "trap '' TERM; sleep 60 & "
            "echo $! > PIDFILE.tmp && mv PIDFILE.tmp PIDFILE; : > READYFILE; "
            "while :; do sleep 0.1; done")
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
            "trap '' TERM; sleep 60 & "
            "echo $! > PIDFILE.tmp && mv PIDFILE.tmp PIDFILE; : > READYFILE; "
            "while :; do sleep 0.1; done")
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

    def test_descendant_that_handles_term_finishes_cleanup_within_grace(self):
        # (a) The grandchild needs 0.5s to finish its TERM cleanup after the
        # leader has already exited. A SIGKILL sent right after the leader exit
        # would cut that cleanup short, so the marker would be missing.
        marker = Path(self._tmp.name) / "clean.marker"
        script = ("(trap 'sleep 0.5; echo clean > MARK; exit 0' TERM; : > READYFILE; "
                  "while :; do sleep 0.1; done) & "
                  "echo $! > PIDFILE.tmp && mv PIDFILE.tmp PIDFILE; wait")
        script = script.replace("MARK", str(marker))
        leader, grandchild = self.spawn_tree(script)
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
        leader, grandchild = self.spawn_tree(self.SLEEPER_TREE)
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
            "trap 'exit 0' TERM; sleep 60 & "
            "echo $! > PIDFILE.tmp && mv PIDFILE.tmp PIDFILE; : > READYFILE; wait")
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
        leader, grandchild = self.spawn_tree(self.SLEEPER_TREE)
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
        leader, grandchild = self.spawn_tree(self.SLEEPER_TREE)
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
        leader, grandchild = self.spawn_tree(self.SLEEPER_TREE)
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

    def test_t3_crash_sweeps_group_before_restart(self):
        # #719 item 1: a T3 leader that exits between ticks must have its
        # TERM-ignoring grandchild swept before the replacement starts.
        import signal as _signal
        import time
        leader, grandchild = self.spawn_tree(self.SLEEPER_TREE)
        os.kill(leader.pid, _signal.SIGKILL)
        self.assertTrue(_wait_exited_unreaped(leader.pid), "leader was already reaped")
        t3 = START.T3Supervisor({"T3_AUTOSTART": "true"}, {})
        t3.process = leader
        spawned = []
        replacement = mock.Mock(pid=4446)

        def checking_popen(*args, **kwargs):
            spawned.append(_pid_gone(grandchild))
            return replacement

        with mock.patch.object(START.subprocess, "Popen", side_effect=checking_popen), \
             mock.patch.object(START, "log") as log:
            now = time.monotonic()
            t3.tick(now)
            self.assertTrue(_pid_gone(grandchild), "grandchild survived the T3 crash sweep")
            self.assertIsNone(t3.process)
            self.assertIsNotNone(leader.returncode, "crash sweep left the leader unreaped")
            t3.tick(now + START.T3_RETRY_SECONDS)
            self.assertIs(t3.process, replacement)
        self.assertEqual(spawned, [True])
        self.assertTrue(any("process group swept" in str(c) for c in log.call_args_list))

    def test_t3_stop_sweeps_group_while_leader_unreaped(self):
        # #719 item 2: the T3 stop sweep must run before the leader is reaped,
        # so its pgid cannot be recycled while the SIGKILL is in flight.
        import signal as _signal
        leader, grandchild = self.spawn_tree(self.SLEEPER_TREE)
        t3 = START.T3Supervisor({"T3_AUTOSTART": "true"}, {})
        t3.process = leader
        real_killpg = os.killpg
        unreaped_at_sweep = []

        def recording(pgid, sig):
            if sig == _signal.SIGKILL:
                info = os.waitid(os.P_PID, leader.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                unreaped_at_sweep.append(info is not None)
            return real_killpg(pgid, sig)

        with mock.patch.object(START.os, "killpg", side_effect=recording), \
             mock.patch.object(START, "log"):
            t3.stop()
        self.assertIsNone(t3.process)
        self.assertEqual(unreaped_at_sweep, [True])
        self.assertTrue(_pid_gone(grandchild), "grandchild survived T3 stop")

    def _assert_stop_sweeps_leader_exited_before_tick(self, supervisor_factory):
        # Regression for the leader that exits between supervisor ticks and is
        # then stopped. The exited leader is an unreaped zombie, so terminate()
        # must still treat it as tracked and sweep the TERM-ignoring grandchild.
        import signal as _signal
        import time
        leader, grandchild = self.spawn_tree(self.EXITED_LEADER_SLEEPER_TREE)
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

    # T3 maintenance/stop paths: the leader exits on SIGTERM but a same-group
    # grandchild ignores it (finding 3). Real processes, real killpg.
    def _t3_with_ignoring_grandchild(self):
        leader, grandchild = self.spawn_tree(self.SLEEPER_TREE)

        def reap_grandchild():
            try:
                os.kill(grandchild, 9)
            except OSError:
                pass
        self.addCleanup(reap_grandchild)
        t3 = START.T3Supervisor({"T3_AUTOSTART": "true"}, {})
        t3.process = leader
        return t3, leader, grandchild

    def test_t3_maintenance_stop_sweeps_term_ignoring_grandchild_after_leader_exit(self):
        import signal as _signal
        t3, leader, grandchild = self._t3_with_ignoring_grandchild()
        marker = Path(self._tmp.name) / "t3-maintenance.stop"
        marker.touch()
        sent = []
        grandchild_alive_before_sigkill = []
        real_killpg = os.killpg

        def recording(pgid, sig):
            if sig == _signal.SIGKILL:
                # Observe right before SIGKILL (after SIGTERM and descendant
                # grace): works deterministically whether tick(1.0) or tick(2.0)
                # observes the leader's exit and runs _finish_stop().
                grandchild_alive_before_sigkill.append(_pid_alive(grandchild))
            sent.append(sig)
            return real_killpg(pgid, sig)

        with mock.patch.object(START, "T3_STOP_FILE", marker), \
             mock.patch.object(START, "T3_STOP_MARKER_OWNER_UID", os.geteuid()), \
             mock.patch.object(START, "DESCENDANT_TERM_GRACE_SECONDS", 0.2), \
             mock.patch.object(START.subprocess, "Popen") as launch, \
             mock.patch.object(START.os, "killpg", side_effect=recording), \
             mock.patch.object(START, "log"):
            t3.tick(1.0)  # hold: group SIGTERM; the leader exits, the grandchild ignores it
            if t3.process is not None:
                self.assertTrue(_wait_exited_unreaped(leader.pid), "leader did not exit on TERM")
                self.assertTrue(_pid_alive(grandchild), "grandchild should survive SIGTERM")
            t3.tick(2.0)
            launch.assert_not_called()  # still held
        self.assertTrue(_pid_gone(grandchild), "T3 stop left the TERM-ignoring grandchild running")
        self.assertEqual(grandchild_alive_before_sigkill, [True],
                         "grandchild should survive SIGTERM until SIGKILL sweep")
        self.assertIsNone(t3.process)
        self.assertIsNone(t3.stop_requested_at)
        self.assertFalse(t3.kill_sent)
        self.assertEqual(sent, [_signal.SIGTERM, _signal.SIGKILL])
        self.assertEqual(leader.returncode, -_signal.SIGTERM)  # real status, reaped by the sweep

    def test_t3_final_stop_sweeps_term_ignoring_grandchild_after_leader_exit(self):
        import signal as _signal
        t3, leader, grandchild = self._t3_with_ignoring_grandchild()
        with mock.patch.object(START, "DESCENDANT_TERM_GRACE_SECONDS", 0.2), \
             mock.patch.object(START, "log"):
            t3.stop()
        self.assertTrue(_pid_gone(grandchild), "T3 stop left the TERM-ignoring grandchild running")
        self.assertIsNone(t3.process)
        self.assertEqual(leader.returncode, -_signal.SIGTERM)

    def test_terminate_tracks_exited_unreaped_leader_directly(self):
        # terminate() itself, not only the supervisors, must keep the leader.
        import signal as _signal
        leader, grandchild = self.spawn_tree(self.EXITED_LEADER_SLEEPER_TREE)
        self.assertTrue(_wait_exited_unreaped(leader.pid), "leader did not exit")
        with mock.patch.object(START, "log"):
            START.terminate([leader])
        self.assertTrue(_pid_gone(grandchild), "grandchild survived terminate()")
        self.assertEqual(leader.returncode, 0)

    def test_terminate_skips_leader_that_is_already_reaped(self):
        # Unchanged behaviour: once the leader is reaped its pgid may be reused,
        # so terminate() must not signal it (and must not wait).
        import time
        leader, grandchild = self.spawn_tree(self.EXITED_LEADER_SLEEPER_TREE)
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
