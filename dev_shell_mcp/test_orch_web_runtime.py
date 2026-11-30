import unittest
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

    def test_admin_ingress_config_contract(self):
        # Runtime accepts valid HA ID only after trusted Supervisor ingress;
        # panel_admin must not be removed. Actual non-admin 403 is a live gate.
        from pathlib import Path
        config = Path(__file__).with_name("config.yaml").read_text()
        self.assertRegex(config, r"(?m)^panel_admin: true$")
        self.assertRegex(config, r"(?m)^ingress: true$")
        self.assertRegex(config, r"(?m)^ingress_port: 8097$")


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




    def test_ingress_mount_peer_binding(self):
        calls = []
        def app(env, start_response):
            calls.append(env["SCRIPT_NAME"])
            start_response("200 OK", [])
            return [b""]
        mounted = runtime.ingress_mount(app, self.auth)
        prefix = "/api/hassio_ingress/test-token"
        for env, expected in [
            ({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA, "HTTP_X_INGRESS_PATH": prefix}, prefix),
            ({"REMOTE_ADDR": TAIL, "HTTP_TAILSCALE_USER_LOGIN": LOGIN, "HTTP_X_INGRESS_PATH": prefix}, ""),
            ({"REMOTE_ADDR": "127.0.0.1", "HTTP_X_REMOTE_USER_ID": HA, "HTTP_X_INGRESS_PATH": prefix, "SCRIPT_NAME": prefix}, ""),
        ]:
            mounted(env, lambda *_: None)
            self.assertEqual(calls[-1], expected)
        for bad in ("", "//evil.example", "/api/hassio_ingress/../x", "/api/hassio_ingress/x?y"):
            statuses = []
            mounted({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA, "HTTP_X_INGRESS_PATH": bad}, lambda status, _: statuses.append(status))
            self.assertEqual(statuses, ["400 Bad Request"])

    def test_real_v3_application(self):
        import os
        import tempfile
        from pathlib import Path
        root = os.environ.get("ORCH_TEST_ROOT")
        if not root:
            self.skipTest("set ORCH_TEST_ROOT to compatible Orch checkout")
        import sys
        sys.path.insert(0, root)
        from orch.db import Database
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "control-plane.sqlite"
            Database(db).init_schema()
            app = runtime.build_app(TAIL, {LOGIN}, root=root, state=tmp, db_path=db)
            prefix = "/api/hassio_ingress/test-token"
            for path in ("/", "/issues", "/prs", "/workers", "/usage"):
                status = []
                body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": path,
                    "REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA,
                    "HTTP_X_INGRESS_PATH": prefix}, lambda s, h: status.append(s)))
                self.assertEqual(status, ["200 OK"])
                self.assertIn(('href="' + prefix + '/issues"').encode(), body)
            for env, expected in [
                ({"REMOTE_ADDR": TAIL, "HTTP_TAILSCALE_USER_LOGIN": LOGIN, "HTTP_X_INGRESS_PATH": prefix}, "200 OK"),
                ({"REMOTE_ADDR": "127.0.0.1", "HTTP_X_REMOTE_USER_ID": HA, "HTTP_X_INGRESS_PATH": prefix}, "401 Unauthorized"),
                ({"REMOTE_ADDR": runtime.SUPERVISOR_PEER, "HTTP_X_REMOTE_USER_ID": HA, "REQUEST_METHOD": "POST"}, "405 Method Not Allowed"),
            ]:
                status = []
                body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": "/", **env}, lambda s, h: status.append(s)))
                self.assertEqual(status, [expected])
                self.assertNotIn(prefix.encode(), body)
