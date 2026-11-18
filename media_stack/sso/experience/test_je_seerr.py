"""No Docker, production Jellyfin, Seerr, or HAOS needed for adapter tests."""
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from je_seerr import (ExperienceError, configure, login_admin, desired_configuration,
                      loopback, private_secret)

KEY = 'seerr-test-key-never-sent-to-browser-12345'
TOKEN = 'jellyfin-test-server-token-never-in-html'
PID = 'f79decb0-1111-4444-8888-2bc1022cbead'


class FakeJellyfin(BaseHTTPRequestHandler):
    config = {}
    writes = []
    admin = True

    def reply(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get('Authorization', '').split('Token="')[-1].split('"', 1)[0] != TOKEN:
            return self.reply(401, {'error': 'not authorized'})
        if self.path == '/Plugins':
            return self.reply(200, [{'Id': PID, 'Name': 'Jellyfin Enhanced',
                                     'Status': 'Active', 'Version': '12.16.0.0'}])
        if self.path == f'/Plugins/{PID}/Configuration':
            return self.reply(200, type(self).config)
        self.reply(404, {'error': 'not found'})

    def do_POST(self):
        if self.path == '/Users/AuthenticateByName':
            content = self.rfile.read(int(self.headers['Content-Length']))
            request = json.loads(content)
            if request.get('Username') != 'admin' or request.get('Pw') != 'long-test-admin-password':
                return self.reply(401, {})
            return self.reply(200, {'AccessToken': TOKEN,
                                    'User': {'Policy': {'IsAdministrator': type(self).admin}}})
        if self.headers.get('Authorization', '').split('Token="')[-1].split('"', 1)[0] != TOKEN:
            return self.reply(401, {'error': 'not authorized'})
        raw = self.rfile.read(int(self.headers['Content-Length']))
        obj = json.loads(raw)
        type(self).config = obj
        type(self).writes.append(obj)
        self.reply(204, {})

    def log_message(self, *_):
        pass


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        FakeJellyfin.config = {'CustomSetting': 'leave as-is', 'JellyseerrEnabled': False}
        FakeJellyfin.writes = []
        FakeJellyfin.admin = True

    def test_secure_configuration_defaults(self):
        cfg = desired_configuration(FakeJellyfin.config, seerr_url='http://127.0.0.1:5056',
                                    seerr_key=KEY)
        self.assertEqual(cfg['CustomSetting'], 'leave as-is')
        self.assertFalse(cfg['JellyseerrAutoImportUsers'])
        self.assertFalse(cfg['RecommendationsPageEnabled'])
        self.assertTrue(cfg['DisableScriptInjectionMiddleware'])
        self.assertFalse(cfg['JellyseerrShowSearchResults'])
        self.assertTrue(cfg['JellyseerrEnabled'])
        self.assertEqual(cfg['JellyseerrApiKey'], KEY)
        enabled = desired_configuration({}, seerr_url='http://localhost:5056', seerr_key=KEY,
                                        safe_web=True)
        self.assertTrue(enabled['RecommendationsPageEnabled'])
        self.assertFalse(enabled['DisableScriptInjectionMiddleware'])

    def test_loopback_cannot_redirect_to_live_or_network(self):
        for url in ('https://127.0.0.1:8096', 'http://dawnha.local:8096',
                    'http://127.0.0.1', 'http://localhost:5056/evil',
                    'http://foo@localhost:5056', 'http://127.0.0.1:5056?secret=x',
                    'http://[::1]:5056'):
            with self.subTest(url=url), self.assertRaises(ExperienceError):
                loopback(url)

    def test_secret_file_permissions_and_symlink(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'key'
            path.write_text(KEY)
            path.chmod(0o600)
            self.assertEqual(private_secret(path), KEY)
            path.chmod(0o644)
            with self.assertRaises(ExperienceError):
                private_secret(path)
            path.chmod(0o600)
            link = Path(root) / 'link'
            link.symlink_to(path)
            with self.assertRaises(ExperienceError):
                private_secret(link)

    def test_password_exchange_uses_short_lived_admin_token(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), FakeJellyfin)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f'http://127.0.0.1:{server.server_port}'
            self.assertEqual(login_admin(base, 'long-test-admin-password'), TOKEN)
            FakeJellyfin.admin = False
            with self.assertRaisesRegex(ExperienceError, 'not an administrator'):
                login_admin(base, 'long-test-admin-password')
            with self.assertRaises(ExperienceError):
                login_admin(base, 'wrong-super-secret')
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def test_configuration_http_plan_apply_idempotent_and_secret_redaction(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), FakeJellyfin)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}'
            plan = configure(url, TOKEN, 'http://127.0.0.1:5056', KEY)
            self.assertEqual(plan['mode'], 'read-only-plan')
            self.assertIn('JellyseerrApiKey', plan['changed_fields'])
            self.assertNotIn(KEY, json.dumps(plan))
            self.assertEqual(FakeJellyfin.writes, [])
            with self.assertRaises(ExperienceError):
                configure(url, TOKEN, 'http://127.0.0.1:5056', KEY, apply=True)
            with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
                applied = configure(url, TOKEN, 'http://127.0.0.1:5056', KEY, apply=True)
                self.assertEqual(applied['mode'], 'disposable-applied')
                self.assertEqual(len(FakeJellyfin.writes), 1)
                configure(url, TOKEN, 'http://127.0.0.1:5056', KEY, apply=True)
                self.assertEqual(len(FakeJellyfin.writes), 1)
                with self.assertRaises(ExperienceError):
                    configure(url, TOKEN, 'http://127.0.0.1:5056', KEY, safe_web=True)
            self.assertNotIn(KEY, json.dumps(applied))
            self.assertTrue(FakeJellyfin.config['DisableScriptInjectionMiddleware'])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)


if __name__ == '__main__':
    unittest.main()
