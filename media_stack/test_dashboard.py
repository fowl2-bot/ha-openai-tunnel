"""Ingress dashboard: only the actual Supervisor proxy can connect by default."""
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import dashboard


class DashboardTests(unittest.TestCase):
    def test_only_supervisor_peer_allowed(self):
        self.assertTrue(dashboard.is_trusted_peer("172.30.32.2"))
        for peer in ("172.30.32.3", "172.17.0.2", "127.0.0.1", "192.168.1.11"):
            self.assertFalse(dashboard.is_trusted_peer(peer), peer)

    def test_ci_override_must_be_explicit(self):
        self.assertFalse(dashboard.is_trusted_peer("172.17.0.1"))
        self.assertTrue(dashboard.is_trusted_peer("172.17.0.1", "172.17.0.0/16"))
        self.assertFalse(dashboard.is_trusted_peer("172.18.0.1", "172.17.0.0/16"))

    def test_queue_title_is_html_escaped_and_secrets_never_shown(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            file = pathlib.Path(root) / "overview.json"
            file.write_text(json.dumps({
                "schema": 1,
                "services": {
                    "sonarr": {
                        "state": "ok", "total": 1,
                        "items": [{"title": '<script>alert("x")</script>', "status": "downloading", "progress": 63}],
                    },
                    "radarr": {"state": "ok", "total": 0, "items": []},
                },
            }))
            with patch.object(dashboard, "OVERVIEW_FILE", file):
                html = dashboard.render_activity()
                self.assertIn("&lt;script&gt;", html)
                self.assertNotIn("<script>", html)
                self.assertIn("63%", html)
                self.assertIn("No active downloads", html)

    def test_queue_snapshot_missing_graceful(self):
        with patch.object(dashboard, "OVERVIEW_FILE", pathlib.Path("/never-exists-d1ae9.json")):
            self.assertIn("not available yet", dashboard.render_activity())

    def test_status_never_renders_arbitrary_content(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "status.json"
            path.write_text('{"status": "<script>alert(1)</script>", "password": "secret"}')
            with patch.object(dashboard, "STATUS_FILE", path):
                self.assertEqual(dashboard.provisioning_state(), "unknown")


if __name__ == "__main__":
    unittest.main()
