"""Supervisor startup options, safe status, admin login bootstrap regression tests."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import configure


class ConfigureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name) / "data"
        root.mkdir()
        self.data = root
        self.options = root / "options.json"
        self.status = root / "status/provisioning.json"
        patcher = patch.multiple(configure, DATA=root, OPTIONS=self.options, STATUS=self.status)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_absent_supervisor_options_disabled(self):
        self.assertFalse(configure.enabled())
        self.assertEqual(configure.main(), 0)
        self.assertEqual(json.loads(self.status.read_text()), {"status": "disabled"})

    def test_supervisor_option_controls_provisioning(self):
        self.options.write_text('{"auto_configure": true}')
        self.assertTrue(configure.enabled())
        self.options.write_text('{"auto_configure": false}')
        self.assertFalse(configure.enabled())

    def test_invalid_option_is_rejected(self):
        for value in ('{"auto_configure": "true"}', '{"auto_configure": 1}'):
            self.options.write_text(value)
            with self.assertRaisesRegex(ValueError, "must be boolean"):
                configure.enabled()

    def test_environment_override_explicit(self):
        self.options.write_text('{"auto_configure": false}')
        os.environ["MEDIA_STACK_AUTO_CONFIGURE"] = "true"
        self.assertTrue(configure.enabled())
        os.environ["MEDIA_STACK_AUTO_CONFIGURE"] = "wrong"
        with self.assertRaises(ValueError):
            configure.enabled()

    def test_experimental_sso_provisioning_probes_internal_seerr_and_qbit(self):
        os.environ["MEDIA_STACK_SSO_PROTOTYPE"] = "true"
        expected = tuple((name, 5056 if name == "seerr" else port, path)
                         for name, port, path in configure.SERVICES)
        self.assertEqual(configure.readiness_services(), expected)
        with patch("configure.api_ready", return_value=True) as ready, \
                patch("configure.socket.create_connection") as connect:
            self.assertTrue(configure.services_ready())
        self.assertEqual(ready.call_count, len(expected))
        connect.assert_called_once_with(("127.0.0.1", 8081), timeout=3)

    def test_jellyfin_helper_retries_transient_503_then_succeeds(self):
        from subprocess import CompletedProcess
        with patch("configure.subprocess.run", side_effect=[
            CompletedProcess(["helper"], 1), CompletedProcess(["helper"], 1),
            CompletedProcess(["helper"], 0),
        ]) as call, patch("configure.time.sleep") as sleep:
            configure.ensure_bootstrap_helper("/bin/helper", "viewer")
        self.assertEqual(call.call_count, 3)
        self.assertTrue(all(c.kwargs["timeout"] == 45 and c.kwargs["check"] is False
                            for c in call.call_args_list))
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [2, 4])

    def test_helper_fails_closed_after_bounded_retries(self):
        from subprocess import CompletedProcess
        with patch("configure.subprocess.run", return_value=CompletedProcess(["helper"], 1)) as call, \
             patch("configure.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "failed after 3 attempts"):
                configure.ensure_bootstrap_helper("/bin/helper", "viewer", attempts=3)
        self.assertEqual(call.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_subtitle_onboarding_runs_only_for_explicit_library_policies(self):
        from subprocess import CompletedProcess
        os.environ['MEDIA_STACK_SSO_PROTOTYPE'] = 'true'
        self.options.write_text(json.dumps({
            'auto_configure': True,
            'plugins': ['open-subtitles', 'theintrodb'],
            'intro_libraries': ['TV Shows']}))
        with patch('configure.services_ready', return_value=True), \
             patch('configure.ensure_bootstrap_helper') as helper, \
             patch('configure.subprocess.run', return_value=CompletedProcess([], 0)):
            self.assertEqual(configure.main(), 0)
        args = [c.args[0] for c in helper.call_args_list]
        self.assertEqual(args, ['/bin/media-stack-jellyfin-viewer',
                                '/bin/media-stack-seerr-key',
                                '/bin/media-stack-subtitle-onboarding'])
        self.assertEqual(helper.call_args_list[-1].kwargs['args'], ('--apply',))
        self.assertEqual(helper.call_args_list[-1].kwargs['attempts'], 3)
        self.options.write_text(json.dumps({'auto_configure': True,
                                            'plugins': ['open-subtitles']}))
        with patch('configure.services_ready', return_value=True), \
             patch('configure.ensure_bootstrap_helper') as helper, \
             patch('configure.subprocess.run', return_value=CompletedProcess([], 0)):
            self.assertEqual(configure.main(), 0)
        self.assertEqual(len(helper.call_args_list), 2)

    def test_subtitle_provisioning_failure_prevents_success_status(self):
        from subprocess import CompletedProcess
        os.environ['MEDIA_STACK_SSO_PROTOTYPE'] = 'true'
        self.options.write_text(json.dumps({'auto_configure': True,
             'plugins': ['theintrodb'], 'intro_libraries': ['TV Shows']}))
        def bootstrap(cmd, label, **_):
            if cmd == '/bin/media-stack-subtitle-onboarding':
                raise RuntimeError('Opt-in onboarding rejected')
        with patch('configure.services_ready', return_value=True), \
             patch('configure.ensure_bootstrap_helper', side_effect=bootstrap), \
             patch('configure.subprocess.run', return_value=CompletedProcess([], 0)):
            self.assertEqual(configure.main(), 1)
        self.assertEqual(json.loads(self.status.read_text()), {'status':'failed'})

    def test_normal_provisioning_keeps_original_ports(self):
        self.assertEqual(configure.readiness_services(), configure.SERVICES)
        with patch("configure.api_ready", return_value=True), \
                patch("configure.socket.create_connection") as connect:
            self.assertTrue(configure.services_ready())
        connect.assert_called_once_with(("127.0.0.1", 8080), timeout=3)

    def test_status_atomic_and_no_secret(self):
        configure.status("waiting")
        configure.status("complete")
        self.assertEqual(json.loads(self.status.read_text()), {"status": "complete"})
        self.assertEqual(self.status.stat().st_mode & 0o777, 0o644)
        self.assertEqual(list(self.status.parent.iterdir()), [self.status])

    def test_status_symlink_refused(self):
        outside = self.data / "outside"
        outside.write_text("leave alone")
        self.status.parent.mkdir()
        self.status.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "symlink"):
            configure.status("waiting")
        self.assertEqual(outside.read_text(), "leave alone")

    def test_arr_admin_created_only_when_no_existing_account(self):
        (self.data / "internal").mkdir()
        (self.data / "internal/sonarr.key").write_text("a" * 64)
        calls = []

        class Response:
            status = 200
            def __init__(self, data): self.data = data
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def read(self): return self.data

        def fake_urlopen(req, timeout):
            payload = json.loads(req.data) if req.data else None
            calls.append((req.get_method(), req.full_url, payload))
            if req.get_method() == "GET":
                return Response(json.dumps({
                    "id": 1, "username": "", "password": "",
                    "port": 8989, "authenticationMethod": "forms",
                    "authenticationRequired": "enabled",
                }).encode())
            self.assertEqual(payload["username"], "admin")
            self.assertEqual(payload["password"], "test-only-long-shared-password")
            self.assertEqual(payload["passwordConfirmation"], payload["password"])
            self.assertEqual(payload["port"], 8989)
            return Response(b"")
        with patch("configure.urllib.request.urlopen", side_effect=fake_urlopen):
            result = configure.ensure_arr_web_login(
                "sonarr", 8989, "v3", "test-only-long-shared-password"
            )
        self.assertEqual(result, "admin account initialized")
        self.assertEqual([method for method, _, _ in calls], ["GET", "PUT"])

    def test_arr_existing_login_is_not_overwritten(self):
        (self.data / "internal").mkdir()
        (self.data / "internal/radarr.key").write_text("b" * 64)

        class Response:
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def read(self): return b'{"username":"existing","password":"********"}'

        def fake_urlopen(req, timeout):
            self.assertEqual(req.get_method(), "GET")
            return Response()
        with patch("configure.urllib.request.urlopen", side_effect=fake_urlopen):
            result = configure.ensure_arr_web_login(
                "radarr", 7878, "v3", "test-only-long-shared-password"
            )
        self.assertEqual(result, "existing account preserved")


if __name__ == "__main__":
    unittest.main()
