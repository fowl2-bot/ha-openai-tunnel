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

    def test_status_never_renders_arbitrary_content(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            path = pathlib.Path(root) / "status.json"
            path.write_text('{"status": "<script>alert(1)</script>", "password": "secret"}')
            with patch.object(dashboard, "STATUS_FILE", path):
                self.assertEqual(dashboard.provisioning_state(), "unknown")


if __name__ == "__main__":
    unittest.main()
