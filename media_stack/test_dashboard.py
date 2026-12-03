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

    def test_ha_forwarded_hostname_lan_and_tailscale(self):
        self.assertEqual(dashboard.linked_host("dawnha.local:8123"), "dawnha.local")
        self.assertEqual(dashboard.linked_host("DawnHa.tailnet.ts.net:443"), "dawnha.tailnet.ts.net")
        self.assertEqual(dashboard.linked_host("100.98.34.12:8123"), "100.98.34.12")
        self.assertEqual(dashboard.linked_host("[fd7a:115c:a1e0::1]:8123"), "[fd7a:115c:a1e0::1]")

    def test_reject_unsafe_forwarded_host(self):
        for bad in (
            "", "https://dawnha.local", "dawnha.local/path", "evil.com@dawnha.local",
            "foo, bar", "example.com:invalid", "evil<script>.com", "::1",
            "dawnha.local\r\nX-Test: forged", "dawnha.local#fragment", "-bad.example",
            "a" * 256,
        ):
            self.assertIsNone(dashboard.linked_host(bad), bad)

    def test_experimental_sonarr_link_is_ha_ingress_relative(self):
        with patch("dashboard.available", return_value=True), \
             patch.dict("dashboard.os.environ", {"MEDIA_STACK_SONARR_INGRESS": "true"}):
            page = dashboard.render_services("dawnha.local:8123")
        for service, port in (("sonarr", 8989), ("radarr", 7878), ("prowlarr", 9696), ("seerr/sso", 5055), ("jellyfin/sso", 8096)):
            suffix = '' if service.endswith('/sso') else '/'
            self.assertIn(f'href="{service}{suffix}" target="_self"', page)
            self.assertNotIn(f'href="http://dawnha.local:{port}/"', page)
        # qBittorrent's upstream WebUI assumes parent===self and cannot be
        # safely nested inside the HA dashboard. Keep HA ingress auth and
        # explicitly isolate the new tab instead of patching vendor scripts.
        self.assertIn('href="qbittorrent/" target="_blank"', page)
        self.assertIn('rel="noopener noreferrer" referrerpolicy="no-referrer"', page)
        self.assertIn('aria-label="Open qBittorrent in a new tab"', page)
        self.assertEqual(page.count('data-embedded="true"'), 5)
        self.assertEqual(page.count('class="launch"'), 6)

    def test_bookplayer_onboarding_uses_native_quick_connect_no_admin_token(self):
        handler = object.__new__(dashboard.Handler)
        handler.path = "/"
        handler.client_address = ("172.30.32.2", 12345)
        handler.headers = {"X-Forwarded-Host": "dawnha.local:8123"}
        with patch.object(handler, "respond") as reply, \
             patch("dashboard.available", return_value=True), \
             patch.dict("dashboard.os.environ", {"MEDIA_STACK_SONARR_INGRESS": "true"}):
            handler.do_GET()
        self.assertEqual(reply.call_args.args[0], 200)
        page = reply.call_args.args[1].decode("utf-8")
        for expected in ("BookPlayer", "Media Servers", "Audiobooks", "audiobooks",
                         "Quick Connect", "http://dawnha.local:8096",
                         "individual household profile", 'href="jellyfin/pair"'):
            self.assertIn(expected, page)
        self.assertNotIn("jellyfin.admin-password", page)
        self.assertNotIn('Token="', page)
        self.assertNotIn('api_key=', page)

    def test_sso_sidebar_reset_is_scoped_to_parent_route_and_cleans_up(self):
        script = dashboard.SSO_SHELL_SCRIPT
        self.assertIn("host.addEventListener('location-changed', onNavigation)", script)
        self.assertIn("host.removeEventListener('location-changed', onNavigation)", script)
        self.assertIn("host.location.pathname === panelPath", script)
        self.assertIn("frame.removeAttribute('src')", script)
        self.assertIn("back.addEventListener('click', showDashboard)", script)
        self.assertIn("if (view.hidden && !document.hidden)", script)
        self.assertNotIn("parent.document.querySelector", script)

    def test_render_six_external_links_with_no_credentials(self):
        with patch("dashboard.available", return_value=True):
            page = dashboard.render_services("dawnha.local:8123")
        self.assertEqual(page.count('class="launch"'), 6)
        self.assertIn('href="http://dawnha.local:5055/"', page)
        self.assertIn('href="http://dawnha.local:8096/web/"', page)
        self.assertIn('href="http://dawnha.local:8989/"', page)
        self.assertIn('href="http://dawnha.local:7878/"', page)
        self.assertIn('href="http://dawnha.local:9696/"', page)
        self.assertIn('href="http://dawnha.local:8080/"', page)
        self.assertIn('target="_blank" rel="noopener noreferrer"', page)
        self.assertNotIn("password", page.lower())
        with patch("dashboard.available", return_value=False):
            self.assertNotIn("href=", dashboard.render_services("dawnha.local:8123"))
        with patch("dashboard.available", return_value=True):
            self.assertNotIn("href=", dashboard.render_services("fake<script>.local"))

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
