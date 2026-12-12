import unittest
import zipfile
import hashlib
import json
import os
from pathlib import Path
import tempfile
import subprocess
import sys
from unittest.mock import MagicMock, patch

import orch_web_runtime as runtime
import start

HA = "a" * 32
TAIL = "172.30.32.1"
LOGIN = "operator@example.invalid"


class WebRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.auth = runtime.proxy_authenticate(TAIL, {LOGIN})
        self.real_active_release_id = runtime.active_release_id
        selected = patch.object(runtime, "active_release_id", return_value="a" * 64)
        self.selected = selected.start()
        self.addCleanup(selected.stop)

    def test_ha_native_identity(self):
        self.assertEqual(self.auth({"REMOTE_ADDR":runtime.SUPERVISOR_PEER,
            "HTTP_X_REMOTE_USER_ID":HA}), "ha:"+HA)
        self.assertIsNone(self.auth({"REMOTE_ADDR":runtime.SUPERVISOR_PEER,
            "HTTP_TAILSCALE_USER_LOGIN":LOGIN}))

    def test_tailnet_native_identity(self):
        self.assertEqual(self.auth({"REMOTE_ADDR":TAIL,
            "HTTP_TAILSCALE_USER_LOGIN":LOGIN}), "tailscale:"+LOGIN)
        for login in ("", "other@example.invalid", LOGIN+","+LOGIN, LOGIN+"\n", None):
            self.assertIsNone(self.auth({"REMOTE_ADDR":TAIL,
                "HTTP_TAILSCALE_USER_LOGIN":login,"HTTP_X_REMOTE_USER_ID":HA}))

    def test_spoofed_peer_denied(self):
        for peer in ("127.0.0.1", "172.30.33.1", "100.64.0.2", None, ""):
            self.assertIsNone(self.auth({"REMOTE_ADDR":peer,
                "HTTP_X_FORWARDED_FOR":TAIL,"HTTP_X_REMOTE_USER_ID":HA,
                "HTTP_TAILSCALE_USER_LOGIN":LOGIN,"HTTP_AUTHORIZATION":"Basic fake"}))

    def test_invalid_ha_identity(self):
        for user in ("", "garbage", HA+","+HA, HA+"\n", None):
            self.assertIsNone(self.auth({"REMOTE_ADDR":runtime.SUPERVISOR_PEER,
                "HTTP_X_REMOTE_USER_ID":user}))

    def test_tailnet_disabled_by_default(self):
        self.assertIsNone(runtime.proxy_authenticate()({"REMOTE_ADDR":TAIL,
            "HTTP_TAILSCALE_USER_LOGIN":LOGIN}))
        self.assertEqual(runtime.parse_tailnet("", ""),(None,frozenset()))
        for peer, logins in (("", LOGIN), (TAIL, "")):
            with self.assertRaises(ValueError):
                runtime.parse_tailnet(peer, logins)
        self.assertEqual(runtime.parse_tailnet(TAIL,LOGIN),(TAIL,frozenset({LOGIN})))

    def test_invalid_proxy_config(self):
        for peer in (runtime.SUPERVISOR_PEER, "127.0.0.1", "0.0.0.0", "224.0.0.1", "169.254.1.2", "240.0.0.1", "255.255.255.255", "0.1.2.3", "172.30.0.0/16", "bad"):
            with self.assertRaises(ValueError):
                runtime.parse_tailnet(peer,LOGIN)
        with self.assertRaises(ValueError):
            runtime.parse_tailnet(TAIL,LOGIN+",")
        with self.assertRaises(ValueError):
            runtime.proxy_authenticate(runtime.SUPERVISOR_PEER,{LOGIN})

    def test_default_disabled(self):
        worker=start.OrchWebSupervisor({}, {})
        with patch.object(start.subprocess,"Popen") as spawn:
            worker.tick(0)
            spawn.assert_not_called()

    def test_one_worker_no_password(self):
        worker=start.OrchWebSupervisor({"ORCH_WEB_AUTOSTART":"true",
            "ORCH_WEB_TAILSCALE_PEER":TAIL,"ORCH_WEB_TAILSCALE_LOGINS":LOGIN},
            {"ORCH_WEB_PASSWORD":"old"})
        self.assertNotIn("ORCH_WEB_PASSWORD",worker.env)
        self.assertEqual(worker.env["ORCH_WEB_TAILSCALE_PEER"],TAIL)
        with patch.object(start.subprocess,"Popen") as spawn:
            worker.tick(0)
            self.assertEqual(spawn.call_args.args[0][-1],"/usr/local/bin/orch_web_runtime.py")
            self.assertIn("devshell",spawn.call_args.args[0])
            self.assertIn(runtime.ORCH_PYTHON, spawn.call_args.args[0])
            self.assertIn("-B", spawn.call_args.args[0])
            self.assertEqual(spawn.call_args.kwargs["env"]["ORCH_WEB_RELEASE"], "a" * 64)

    def test_invalid_config_logs_redacted_ha_only(self):
        with patch.object(start, "log") as log:
            worker = start.OrchWebSupervisor({"ORCH_WEB_AUTOSTART":"true",
                "ORCH_WEB_TAILSCALE_PEER":"invalid-sensitive",
                "ORCH_WEB_TAILSCALE_LOGINS":LOGIN}, {})
        self.assertTrue(worker.enabled)
        self.assertEqual(worker.env["ORCH_WEB_TAILSCALE_PEER"], "")
        self.assertEqual(worker.env["ORCH_WEB_TAILSCALE_LOGINS"], "")
        self.assertIn("HA Ingress only", log.call_args.args[0])
        self.assertNotIn(LOGIN, log.call_args.args[0])
        self.assertNotIn("invalid-sensitive", log.call_args.args[0])


    def test_activation_restarts_only_web_worker(self):
        worker = start.OrchWebSupervisor({"ORCH_WEB_AUTOSTART":"true"}, {})
        first, second = MagicMock(), MagicMock()
        first.pid, second.pid = 11111, 22222
        first.poll.return_value = None
        second.poll.return_value = None
        with patch.object(start.subprocess, "Popen", side_effect=[first, second]) as spawn, \
             patch.object(start, "terminate") as terminate:
            worker.tick(0)
            worker.tick(1)
            self.assertEqual(spawn.call_count, 1)
            self.selected.return_value = "b" * 64
            worker.tick(2)
            terminate.assert_called_once_with([first])
            self.assertEqual(spawn.call_count, 2)
            self.assertEqual(spawn.call_args.kwargs["env"]["ORCH_WEB_RELEASE"], "b" * 64)
            self.selected.side_effect = FileNotFoundError()
            worker.tick(3)
            self.assertEqual(terminate.call_args.args, ([second],))
            self.assertEqual(spawn.call_count, 2)

    def test_release_link_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                self.real_active_release_id(prefix)
            link = prefix / "current"
            for target in ("/tmp/evil", "../other", "releases/no-digest/orch", "releases/" + "a"*64 + "/other"):
                link.symlink_to(target)
                with self.assertRaises(ValueError):
                    self.real_active_release_id(prefix)
                link.unlink()
            link.symlink_to("releases/" + "b"*64 + "/orch")
            self.assertEqual(self.real_active_release_id(prefix), "b"*64)

    def test_release_resolution_and_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp)
            self.selected.return_value = "a" * 64
            with self.assertRaises(ValueError):
                runtime.release_tree(prefix, prefix / "cache")
            artifact = prefix / "releases" / ("a" * 64) / "orch"
            artifact.parent.mkdir(parents=True)
            artifact.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                runtime.release_tree(prefix, prefix / "cache")
            with self.assertRaisesRegex(RuntimeError, "activation changed"):
                runtime.release_tree(prefix, prefix / "cache", expected="b" * 64)

    def test_wheel_selector_receipt_and_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp)
            archive = prefix / "candidate"
            sha = "b" * 40
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("orch/_release/SOURCE_SHA", sha + "\n")
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            self.selected.return_value = digest
            directory = prefix / "releases" / digest
            directory.mkdir(parents=True)
            artifact = directory / "orch"
            archive.rename(artifact)
            venv = directory / "venv"
            source = venv / "lib/python3.12/site-packages/orch/_release/SOURCE_SHA"
            source.parent.mkdir(parents=True)
            source.write_text(sha + "\n")
            source.chmod(0o400)
            with self.assertRaisesRegex(ValueError, "not ready"):
                runtime.release_tree(prefix, prefix / "cache")
            marker = directory / "wheel-ready.json"
            marker.write_text(json.dumps({"digest": digest, "source": sha, "format": 1, "environment": "c" * 64}))
            marker.chmod(0o400)
            venv.chmod(0o500)
            self.addCleanup(lambda: venv.chmod(0o700) if venv.exists() else None)
            self.assertEqual(runtime.release_interpreter(digest, prefix), str(venv / "bin/python"))
            with self.assertRaisesRegex(RuntimeError, "interpreter mismatch"):
                runtime.release_tree(prefix, prefix / "cache")
            with patch.object(runtime.sys, "prefix", str(venv)), patch.dict(os.environ):
                self.assertEqual(runtime.release_tree(prefix, prefix / "cache"), venv / "lib/python3.12/site-packages")
                self.assertEqual(os.environ["ORCH_RUNNING_DIGEST"], digest)
                self.assertEqual(os.environ["ORCH_RUNNING_ARTIFACT"], str(artifact))
                marker.chmod(0o600)
                marker.write_text(json.dumps({"digest": "d" * 64, "source": sha, "format": 1, "environment": "c" * 64}))
                marker.chmod(0o400)
                with self.assertRaisesRegex(ValueError, "receipt mismatch"):
                    runtime.release_tree(prefix, prefix / "cache")
            venv.chmod(0o700)

    def test_supervisor_uses_wheel_interpreter(self):
        worker = start.OrchWebSupervisor({"ORCH_WEB_AUTOSTART":"true"}, {})
        with patch.object(runtime, "release_interpreter", return_value="/verified/venv/bin/python") as select, patch.object(start.subprocess, "Popen") as spawn:
            worker.tick(0)
            select.assert_called_once_with("a" * 64)
            self.assertIn("/verified/venv/bin/python", spawn.call_args.args[0])
            self.assertIn("-I", spawn.call_args.args[0])
            self.assertEqual(spawn.call_args.kwargs["env"]["ORCH_WEB_RELEASE"], "a" * 64)

    def test_materialiser_must_return_selected_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp)
            archive = prefix / "candidate"
            # Simulate materialisation returning a tree for different bytes.
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("__main__.py",
                           'def materialise(artifact, cache):\n    return cache / ("b" * 64)\n')
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            self.selected.return_value = digest
            artifact = prefix / "releases" / digest / "orch"
            artifact.parent.mkdir(parents=True)
            archive.rename(artifact)
            with self.assertRaisesRegex(RuntimeError, "changed during materialisation"):
                runtime.release_tree(prefix, prefix / "cache")

    def test_admin_ingress_config_contract(self):
        # Runtime accepts valid HA ID only after trusted Supervisor ingress;
        # panel_admin must not be removed. Actual non-admin 403 is a live gate.
        from pathlib import Path
        config = Path(__file__).with_name("config.yaml").read_text()
        self.assertRegex(config, r"(?m)^panel_admin: true$")
        self.assertRegex(config, r"(?m)^ingress: true$")
        self.assertRegex(config, r"(?m)^ingress_port: 8097$")
        # X-Forwarded-Prefix is only trustworthy from HA >= 2026.12.0.
        self.assertRegex(config, r'(?m)^homeassistant: "2026\.12\.0"$')


    def test_failure_backoff(self):
        worker=start.OrchWebSupervisor({"ORCH_WEB_AUTOSTART":"true"},{})
        with patch.object(start.subprocess,"Popen",side_effect=OSError("sensitive")) as spawn:
            worker.tick(0)
            worker.tick(1)
            self.assertEqual(spawn.call_count,1)
            worker.tick(start.ORCH_WEB_RETRY_SECONDS)
            self.assertEqual(spawn.call_count,2)

    def test_exit_and_stop(self):
        worker=start.OrchWebSupervisor({"ORCH_WEB_AUTOSTART":"true"},{})
        child=MagicMock()
        child.poll.return_value=1
        with patch.object(start.subprocess,"Popen",return_value=child) as spawn:
            worker.tick(0)
            worker.tick(1)
            self.assertIsNone(worker.process)
            worker.tick(1+start.ORCH_WEB_RETRY_SECONDS)
            self.assertEqual(spawn.call_count,2)
            with patch.object(start,"terminate") as terminate:
                worker.stop()
                terminate.assert_called_once_with([child])

    def test_waitress_real_socket_identity_headers(self):
        import http.client
        import threading
        try:
            from waitress import create_server
        except ImportError:
            self.skipTest("Waitress not installed in offline test environment")
        with patch.object(runtime, "SUPERVISOR_PEER", "127.0.0.2"):
            auth = runtime.proxy_authenticate("127.0.0.3", {LOGIN})

            def app(env, start_response):
                status = "200 OK" if auth(env) else "403 Forbidden"
                start_response(status, [("Content-Length", "0")])
                return [b""]

            server = create_server(app, host="127.0.0.1", port=0, threads=2,
                clear_untrusted_proxy_headers=True, channel_timeout=5,
                max_request_header_size=8192, max_request_body_size=1024,
                connection_limit=32, expose_tracebacks=False)
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            try:
                cases = [
                    ("127.0.0.2", [("X-Remote-User-Id", HA)], 200),
                    ("127.0.0.3", [("Tailscale-User-Login", LOGIN)], 200),
                    ("127.0.0.1", [("X-Remote-User-Id", HA),
                        ("X-Forwarded-For", "127.0.0.2")], 403),
                    ("127.0.0.2", [("X_Remote_User_Id", HA)], 403),
                    ("127.0.0.3", [("Tailscale_User_Login", LOGIN)], 403),
                    ("127.0.0.2", [("X-Remote-User-Id", HA),
                        ("X-Remote-User-Id", HA)], 403),
                    ("127.0.0.3", [("Tailscale-User-Login", LOGIN),
                        ("Tailscale-User-Login", LOGIN)], 403),
                    ("127.0.0.3", [("Tailscale-User-Login", LOGIN),
                        ("Tailscale_User_Login", "unauthorized@example.invalid")], 200),
                    ("127.0.0.3", [], 403),
                ]
                for peer, headers, expected in cases:
                    with self.subTest(peer=peer, headers=headers):
                        conn = http.client.HTTPConnection("127.0.0.1",
                            server.effective_port, timeout=5, source_address=(peer,0))
                        try:
                            conn.putrequest("GET", "/")
                            for k, v in headers:
                                conn.putheader(k, v)
                            conn.endheaders()
                            response = conn.getresponse()
                            response.read()
                            self.assertEqual(response.status, expected)
                        finally:
                            conn.close()
            finally:
                server.close()
                server.task_dispatcher.shutdown()
                thread.join(timeout=5)




    def test_waitress_real_socket_ingress_prefix_and_identity(self):
        import http.client
        import threading
        try:
            from waitress import create_server
        except ImportError:
            self.skipTest("Waitress not installed in offline test environment")
        with patch.object(runtime, "SUPERVISOR_PEER", "127.0.0.2"):
            auth = runtime.proxy_authenticate("127.0.0.3", {LOGIN})

            def app(env, start_response):
                identity = auth(env)
                if identity is None:
                    start_response("401 Unauthorized", [("Content-Length", "0")])
                    return [b""]
                body = json.dumps({
                    "id": identity,
                    "script": env.get("SCRIPT_NAME", ""),
                    "path": env.get("PATH_INFO", ""),
                }).encode()
                start_response("200 OK", [("Content-Type", "application/json"),
                                          ("Content-Length", str(len(body)))])
                return [body]

            mounted = runtime.ingress_mount(app, auth)
            server = create_server(mounted, host="127.0.0.1", port=0, threads=2,
                clear_untrusted_proxy_headers=True, channel_timeout=5,
                max_request_header_size=8192, max_request_body_size=1024,
                connection_limit=32, expose_tracebacks=False)
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            try:
                prefix = "/api/hassio_ingress/test-token"
                cases = [
                    ("127.0.0.2", [("X-Remote-User-Id", HA),
                        ("X-Forwarded-Prefix", prefix)], 200,
                        {"id": "ha:" + HA, "script": prefix, "path": "/"}),
                    # Legacy header fallback still works when standard header is absent.
                    ("127.0.0.2", [("X-Remote-User-Id", HA),
                        ("X-Ingress-Path", prefix)], 200,
                        {"id": "ha:" + HA, "script": prefix, "path": "/"}),
                    # Both present and matching: mounted once.
                    ("127.0.0.2", [("X-Remote-User-Id", HA),
                        ("X-Forwarded-Prefix", prefix), ("X-Ingress-Path", prefix)],
                        200, {"id": "ha:" + HA, "script": prefix, "path": "/"}),
                    # Conflicting headers are rejected, not silently downgraded.
                    ("127.0.0.2", [("X-Remote-User-Id", HA),
                        ("X-Forwarded-Prefix", "/api/hassio_ingress/other"),
                        ("X-Ingress-Path", prefix)], 400, None),
                    # Malformed standard header is rejected even with valid legacy.
                    ("127.0.0.2", [("X-Remote-User-Id", HA),
                        ("X-Forwarded-Prefix", "//evil.example"),
                        ("X-Ingress-Path", prefix)], 400, None),
                    # Spoofed/non-supervisor peer never gets ingress mount or HA identity.
                    ("127.0.0.1", [("X-Remote-User-Id", HA),
                        ("X-Forwarded-Prefix", prefix)], 401, None),
                    # Tailnet peer keeps its own auth and no ingress mount.
                    ("127.0.0.3", [("Tailscale-User-Login", LOGIN)], 200,
                        {"id": "tailscale:" + LOGIN, "script": "", "path": "/"}),
                ]
                for peer, headers, expected, payload in cases:
                    with self.subTest(peer=peer, headers=headers):
                        conn = http.client.HTTPConnection("127.0.0.1",
                            server.effective_port, timeout=5, source_address=(peer, 0))
                        try:
                            conn.putrequest("GET", "/")
                            for k, v in headers:
                                conn.putheader(k, v)
                            conn.endheaders()
                            response = conn.getresponse()
                            body = response.read()
                            self.assertEqual(response.status, expected)
                            if payload is not None:
                                self.assertEqual(json.loads(body), payload)
                        finally:
                            conn.close()
            finally:
                server.close()
                server.task_dispatcher.shutdown()
                thread.join(timeout=5)


    def test_ingress_mount_peer_binding(self):
        calls = []
        def app(env, start_response):
            calls.append(env["SCRIPT_NAME"])
            start_response("200 OK", [])
            return [b""]
        mounted = runtime.ingress_mount(app, self.auth)
        prefix = "/api/hassio_ingress/test-token"
        for env, expected in [
            # Standard header (HA >= 2026.12.0) is preferred.
            ({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
              "HTTP_X_FORWARDED_PREFIX": prefix}, prefix),
            # Legacy header remains a narrow fallback when the standard header is absent.
            ({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
              "HTTP_X_INGRESS_PATH": prefix}, prefix),
            # Both present and matching: use standard header, do not apply twice.
            ({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
              "HTTP_X_FORWARDED_PREFIX": prefix, "HTTP_X_INGRESS_PATH": prefix}, prefix),
            # Trailing slash normalizes the same way for both headers.
            ({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
              "HTTP_X_FORWARDED_PREFIX": prefix + "/", "HTTP_X_INGRESS_PATH": prefix}, prefix),
            # Non-supervisor peers never get a mount, regardless of headers.
            ({"REMOTE_ADDR": TAIL, "HTTP_TAILSCALE_USER_LOGIN": LOGIN,
              "HTTP_X_FORWARDED_PREFIX": prefix}, ""),
            ({"REMOTE_ADDR": "127.0.0.1", "HTTP_X_REMOTE_USER_ID": HA,
              "HTTP_X_FORWARDED_PREFIX": prefix, "SCRIPT_NAME": prefix}, ""),
        ]:
            mounted(env, lambda *_: None)
            self.assertEqual(calls[-1], expected)

        bad = ("", "//evil.example", "/api/hassio_ingress/../x", "/api/hassio_ingress/x?y")
        for value in bad:
            with self.subTest(header="X-Forwarded-Prefix", value=value):
                statuses = []
                mounted({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
                    "HTTP_X_FORWARDED_PREFIX": value}, lambda status, _: statuses.append(status))
                self.assertEqual(statuses, ["400 Bad Request"])
            with self.subTest(header="X-Ingress-Path", value=value):
                statuses = []
                mounted({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
                    "HTTP_X_INGRESS_PATH": value}, lambda status, _: statuses.append(status))
                self.assertEqual(statuses, ["400 Bad Request"])

        # Malformed or conflicting new header must not fall back to legacy.
        conflict_cases = [
            {"HTTP_X_FORWARDED_PREFIX": "/api/hassio_ingress/other",
             "HTTP_X_INGRESS_PATH": prefix},
            {"HTTP_X_FORWARDED_PREFIX": "//evil.example",
             "HTTP_X_INGRESS_PATH": prefix},
            {"HTTP_X_FORWARDED_PREFIX": "",
             "HTTP_X_INGRESS_PATH": prefix},
            {"HTTP_X_FORWARDED_PREFIX": prefix,
             "HTTP_X_INGRESS_PATH": "/api/hassio_ingress/other"},
            {"HTTP_X_FORWARDED_PREFIX": prefix,
             "HTTP_X_INGRESS_PATH": "//evil.example"},
        ]
        for headers in conflict_cases:
            with self.subTest(conflict=headers):
                statuses = []
                mounted({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
                    **headers}, lambda status, _: statuses.append(status))
                self.assertEqual(statuses, ["400 Bad Request"])

        # Authenticated Supervisor request with no recognized prefix header is invalid.
        statuses = []
        mounted({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA},
            lambda status, _: statuses.append(status))
        self.assertEqual(statuses, ["400 Bad Request"])

    def test_ingress_mount_requires_authenticated_supervisor_get_head(self):
        calls = []
        def app(env, start_response):
            calls.append((env.get("SCRIPT_NAME"), env.get("PATH_INFO")))
            start_response("200 OK", [("Content-Length", "0")])
            return [b""]
        mounted = runtime.ingress_mount(app, self.auth)
        prefix = "/api/hassio_ingress/test-token"
        # POST is not ingress-mounted (read-only mount gate) even with valid auth/header.
        statuses = []
        mounted({"REQUEST_METHOD": "POST", "PATH_INFO": "/",
            "REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
            "HTTP_X_FORWARDED_PREFIX": prefix}, lambda status, _: statuses.append(status))
        self.assertEqual(statuses, ["200 OK"])
        self.assertEqual(calls[-1][0], "")
        # Unauthenticated supervisor peer never gets mount.
        statuses = []
        mounted({"REQUEST_METHOD": "GET", "PATH_INFO": "/",
            "REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": "garbage",
            "HTTP_X_FORWARDED_PREFIX": prefix}, lambda status, _: statuses.append(status))
        self.assertEqual(statuses, ["200 OK"])
        self.assertEqual(calls[-1][0], "")

    def test_real_v3_application(self):
        import os
        import tempfile
        from pathlib import Path
        artifact_path = os.environ.get("ORCH_TEST_RELEASE_ARTIFACT")
        if not artifact_path:
            self.skipTest("set ORCH_TEST_RELEASE_ARTIFACT to compatible Orch artifact")
        artifact = Path(artifact_path).resolve()
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        self.selected.return_value = digest
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            prefix_dir = tmp / "release"
            target = prefix_dir / "releases" / digest / "orch"
            target.parent.mkdir(parents=True)
            target.write_bytes(artifact.read_bytes())
            (prefix_dir / "current").symlink_to(Path("releases") / digest / "orch")
            db = tmp / "control-plane.sqlite"
            app = runtime.build_app(TAIL, {LOGIN}, root=tmp, state=tmp, db_path=db,
                                    release_prefix=prefix_dir, release_cache=tmp / "cache",
                                    expected_release=digest)
            from orch.db import Database
            Database(db).init_schema()
            import orch
            self.assertTrue(Path(orch.__file__).is_relative_to(tmp / "cache" / digest))
            prefix = "/api/hassio_ingress/test-token"
            for path in ("/", "/issues", "/prs", "/workers", "/usage"):
                status = []
                body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": path,
                    "REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
                    "HTTP_X_FORWARDED_PREFIX": prefix}, lambda s, h: status.append(s)))
                self.assertEqual(status, ["200 OK"])
                self.assertIn(('href="' + prefix + '/issues"').encode(), body)
            # Legacy X-Ingress-Path fallback still works when standard header is absent.
            status = []
            body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": "/",
                "REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
                "HTTP_X_INGRESS_PATH": prefix}, lambda s, h: status.append(s)))
            self.assertEqual(status, ["200 OK"])
            self.assertIn(('href="' + prefix + '/issues"').encode(), body)
            for env, expected in [
                ({"REMOTE_ADDR": TAIL, "HTTP_TAILSCALE_USER_LOGIN": LOGIN, "HTTP_X_FORWARDED_PREFIX": prefix}, "200 OK"),
                ({"REMOTE_ADDR": "127.0.0.1", "HTTP_X_REMOTE_USER_ID": HA, "HTTP_X_FORWARDED_PREFIX": prefix}, "401 Unauthorized"),
                ({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA, "REQUEST_METHOD": "POST"}, "405 Method Not Allowed"),
            ]:
                status = []
                body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": "/", **env}, lambda s, h: status.append(s)))
                self.assertEqual(status, [expected])
                self.assertNotIn(prefix.encode(), body)


class DownloadDoesNotRestartT3Tests(unittest.TestCase):
    """Download and integrity work never restarts T3.

    T3 restarts only after its process exits or an operator sets the
    maintenance marker. Release download and integrity checks write or verify
    files under the release prefix and never move the activation link, so
    they must leave the running T3 process and the activated release unchanged.
    """

    def test_download_and_integrity_failure_do_not_restart_t3(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prefix = root / "orch-releases"
            active = "a" * 64
            (prefix / "releases" / active).mkdir(parents=True)
            (prefix / "releases" / active / "orch").write_bytes(b"activated-but-corrupt")
            (prefix / "current").symlink_to(f"releases/{active}/orch")
            proc = MagicMock(pid=4242)
            proc.poll.return_value = None
            with patch.object(start, "T3_STOP_FILE", root / "absent-stop"), \
                 patch.object(start.subprocess, "Popen", return_value=proc) as spawn, \
                 patch.object(start.os, "killpg") as killpg:
                t3 = start.T3Supervisor({"T3_AUTOSTART": "true"}, {})
                t3.tick(0)
                self.assertEqual(spawn.call_count, 1)
                # Integrity failure on the activated release is observed...
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    runtime.release_tree(prefix, root / "cache")
                # ...and a new release is downloaded without activating it.
                downloaded = "b" * 64
                (prefix / "releases" / downloaded).mkdir()
                (prefix / "releases" / downloaded / "orch").write_bytes(b"downloaded")
                for now in (1, 2, 3):
                    t3.tick(now)
                self.assertEqual(spawn.call_count, 1)
                self.assertIs(t3.process, proc)
                killpg.assert_not_called()
                self.assertEqual(runtime.active_release_id(prefix), active)
