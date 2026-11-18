"""Exercise probe fail-closed behavior with synthetic HTTP responses.

These are probe tests, NOT evidence that real JE and Seerr run successfully.
"""
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from unittest.mock import patch

from je_seerr import ExperienceError
from probe import check


class FakeExperience(BaseHTTPRequestHandler):
    denied_status = 403
    outage = False
    requests = []
    allowed = 'non-admin-allowed-credential'
    denied = 'non-admin-denied-credential'

    def reply(self, status, obj):
        import json
        raw = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        token = self.headers.get('Authorization', '').split('Token="')[-1].split('"', 1)[0]
        path = urlsplit(self.path).path
        if token not in (self.allowed, self.denied):
            return self.reply(401, {})
        if path == '/Users/Me':
            return self.reply(200, {'Id': 'allowed-user' if token == self.allowed else 'denied-user',
                                    'Policy': {'IsAdministrator': False}})
        if path == '/Items':
            return self.reply(200, {'Items': []})
        if path.endswith('/user-status'):
            return self.reply(200, {'active': not self.outage, 'userFound': not self.outage,
                                    'reason': 'unreachable' if self.outage else 'linked'})
        if path.endswith('/search'):
            if self.outage:
                return self.reply(502, {'code': 'unreachable'})
            return self.reply(200, {'results': [{'id': 12345678, 'title': 'Media Stack Synthetic Film'}]})
        if path.endswith('/discover/trending'):
            return self.reply(200, {'results': [{'id': 12345678}]})
        if path.endswith('/movie/12345678'):
            return self.reply(200, {'mediaInfo': {'requests': [{'id': 91}]}} if self.requests else {})
        return self.reply(404, {})

    def do_POST(self):
        if not self.path.endswith('/request'):
            return self.reply(404, {})
        if self.headers.get('Authorization', '').split('Token="')[-1].split('"', 1)[0] == self.denied:
            return self.reply(self.denied_status, {})
        if self.headers.get('Authorization', '').split('Token="')[-1].split('"', 1)[0] != self.allowed:
            return self.reply(401, {})
        type(self).requests.append(True)
        return self.reply(201, {'id': 91})

    def log_message(self, *_):
        pass


class ProbeTests(unittest.TestCase):
    def setUp(self):
        FakeExperience.requests = []
        FakeExperience.denied_status = 403
        FakeExperience.outage = False
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), FakeExperience)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def run_probe(self, mode='working', **kwargs):
        return check(self.url, FakeExperience.allowed, FakeExperience.denied,
                     mode=mode, title='Media Stack Synthetic Film', tmdb_id=12345678)

    def test_disposable_required(self):
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': ''}):
            with self.assertRaises(ExperienceError):
                self.run_probe()
        self.assertEqual(FakeExperience.requests, [])

    def test_request_permission_and_status(self):
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            result = self.run_probe()
        self.assertEqual(result['request_state'], True)
        self.assertEqual(len(FakeExperience.requests), 1)

    def test_deny_user_must_not_be_able_to_request(self):
        FakeExperience.denied_status = 201
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            with self.assertRaisesRegex(ExperienceError, 'Non-requesting'):
                self.run_probe()
        self.assertEqual(FakeExperience.requests, [])

    def test_unreachable_seerr_keeps_jellyfin_library(self):
        FakeExperience.outage = True
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            result = self.run_probe('outage')
        self.assertTrue(result['library_available'])
        self.assertEqual(FakeExperience.requests, [])

    def test_same_account_rejected(self):
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            with self.assertRaisesRegex(ExperienceError, 'distinct'):
                check(self.url, FakeExperience.allowed, FakeExperience.allowed,
                      mode='working', title='unused', tmdb_id=12345678)


if __name__ == '__main__':
    unittest.main()
