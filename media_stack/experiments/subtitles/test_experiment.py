import contextlib
import hashlib
import io
import json
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from plan import CATALOG, PlanError, load_config, plan
from probe import ProbeError, provider_outcome, request, validate_server
from verify import ArtifactError, check_zip


class TestPlan(unittest.TestCase):
    def test_default_opt_out(self):
        output = plan({})
        self.assertEqual([], output['plugins'])
        self.assertIsNone(output['bazarr'])
        self.assertFalse(output['metadata_policy']['refresh_existing'])
        self.assertEqual('disabled', output['intro_policy']['initial_library_scan'])

    def test_example_plan(self):
        output = plan(load_config(Path(__file__).with_name('config.example.json')))
        self.assertEqual(['opensubtitles', 'introdb', 'tmdb-boxsets'],
                         [p['id'] for p in output['plugins']])
        self.assertEqual(['normal', 'forced'], output['subtitle_policy']['variants'])
        self.assertFalse(output['intro_policy']['automatic_client_skip'])
        self.assertEqual('/data/internal/opensubtitles.json', output['plugins'][0]['credential_refs'][0])
        self.assertNotIn('password', json.dumps(output).lower())

    def test_bazarr_same_path_and_secrets(self):
        output = plan({'subtitle_source': 'bazarr', 'intro_source': 'none'})
        self.assertEqual('127.0.0.1:6767', output['bazarr']['listen'])
        self.assertEqual('none: all services see the same /media/media-stack path', output['bazarr']['path_mapping'])
        self.assertTrue(output['bazarr']['disabled_until_plugin_runtime_integrates'])
        self.assertEqual('/data/internal/sonarr.key', output['bazarr']['sonarr']['api_key_file'])
        self.assertFalse(output['bazarr']['expose_web_ui_to_lan'])

    def test_cpu_guard(self):
        with self.assertRaisesRegex(PlanError, 'acknowledgment'):
            plan({'intro_source': 'intro-skipper'})
        p = plan({'intro_source': 'intro-skipper', 'allow_cpu_intensive_intro_scan': True})
        self.assertEqual(1, p['intro_policy']['max_concurrent_scans'])
        self.assertTrue(p['intro_policy']['ffmpeg_chromaprint_preflight'])

    def test_unsupported_versions(self):
        with self.assertRaisesRegex(PlanError, '12\\+'):
            plan({}, '10.11.0')
        with self.assertRaisesRegex(PlanError, 'incompatible'):
            plan({'metadata_plugins': ['tmdb-boxsets']}, '12.0.0')

    def test_invalid_inputs(self):
        invalid = [
            {'subtitle_source': 'evil'},
            {'subtitle_source': {'$env': 'SECRET'}},
            {'subtitle_languages': ['../../en']},
            {'subtitle_languages': ['en', 'en']},
            {'subtitle_languages': 3},
            {'subtitle_variants': ['normal', 'bogus']},
            {'subtitle_variants': ['normal', 'normal']},
            {'metadata_plugins': ['fanart', 'fanart']},
            {'metadata_plugins': ['opensubtitles']},
            {'refresh_existing_metadata': True},
            {'refresh_existing_metadata': 'false'},
            {'allow_cpu_intensive_intro_scan': 'false'},
            {'password': 'DO_NOT_ECHO'},
        ]
        for config in invalid:
            with self.subTest(config=config), self.assertRaises(PlanError):
                plan(config)

    def test_duplicate_object_fields(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td, 'config.json')
            path.write_text('{"subtitle_source":"none","subtitle_source":"bazarr"}')
            with self.assertRaisesRegex(PlanError, 'duplicate'):
                load_config(path)

    def test_idempotent_plan(self):
        config = load_config(Path(__file__).with_name('config.example.json'))
        a, b = plan(config), plan(config)
        self.assertEqual(a, b)
        self.assertEqual(config['subtitle_source'], 'opensubtitles')

    def test_catalog_all_pinned(self):
        import re
        for name, plugin in CATALOG['plugins'].items():
            with self.subTest(name=name):
                self.assertRegex(plugin['sha256'], r'^[0-9a-f]{64}$')
                self.assertTrue(plugin['url'].startswith('https://'))
                self.assertTrue(plugin['source'].startswith('https://github.com/'))
                self.assertIn(plugin['license'], ('MIT', 'GPL-3.0'))


class TestProviderContract(unittest.TestCase):
    def test_http_recovery(self):
        for response, retry, outcome in [
            (200, None, 'ok'), (404, None, 'not-found'),
            (429, None, 'backoff'), (429, '60', 'retry-later'),
            (401, None, 'invalid-provider-credential'),
            (403, None, 'invalid-provider-credential'),
            (502, None, 'backoff'), (503, None, 'backoff'),
        ]:
            self.assertEqual(outcome, provider_outcome(response, retry))


class MockJellyfin(BaseHTTPRequestHandler):
    users_token = 'TEST_AUTH_TOKEN_DO_NOT_USE_IN_PRODUCTION'
    plugin_names = ['Open Subtitles', 'TheIntroDB', 'TMDb Box Sets']
    has_invalid_duration = False
    should_reject_auth = False

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == '/System/Info/Public':
            return self.send_json(200, {'Version': '12.4.0'})
        if self.path == '/mock/provider':
            return self.send_json(429, {'error': 'throttled'})
        if f'Token="{self.users_token}"' not in self.headers.get('Authorization', '') or self.should_reject_auth:
            return self.send_json(401, {'error': 'unauthorized'})
        if self.path == '/Plugins':
            return self.send_json(200, [{'Name': n, 'Status': 'Active'} for n in self.plugin_names])
        if self.path.startswith('/MediaSegments/'):
            return self.send_json(200, {'Items': [{
                'Type': 'Intro', 'StartTicks': 150000000,
                'EndTicks': 100000000 if self.has_invalid_duration else 500000000,
            }]})
        return self.send_json(200, {'Items': []})

    def send_json(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@contextlib.contextmanager
def mock_jellyfin(handler=MockJellyfin):
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}'
    finally:
        server.shutdown()
        thread.join(timeout=3)
        server.server_close()


class TestProbe(unittest.TestCase):
    def test_segments_and_denied_routes(self):
        with mock_jellyfin() as url:
            status, _ = request(url, '/mock/provider')
            self.assertEqual(429, status)
            result = validate_server(url, MockJellyfin.users_token, '1' * 32, ['Open Subtitles', 'TheIntroDB'])
        self.assertEqual(1, result['segment_count'])
        self.assertTrue(result['unauthorized_endpoints_denied'])
        self.assertEqual('not-tested', result['client_skip_intro_display'])

    def test_camelcase_response(self):
        class CamelCase(MockJellyfin):
            def send_json(self, status, body):
                def camel(x):
                    if isinstance(x, list):
                        return [camel(i) for i in x]
                    if isinstance(x, dict):
                        return {k[:1].lower() + k[1:]: camel(v) for k, v in x.items()}
                    return x
                super().send_json(status, camel(body))
        with mock_jellyfin(CamelCase) as url:
            result = validate_server(url, MockJellyfin.users_token, '1' * 32, ['TheIntroDB'])
        self.assertEqual(1, result['segment_count'])

    def test_unavailable_plugin(self):
        with mock_jellyfin() as url, self.assertRaisesRegex(ProbeError, 'not loaded'):
            validate_server(url, MockJellyfin.users_token, expected_plugins=['Missing Plugin'])

    def test_invalid_segment(self):
        class BadSegments(MockJellyfin):
            has_invalid_duration = True
        with mock_jellyfin(BadSegments) as url, self.assertRaisesRegex(ProbeError, 'invalid MediaSegment'):
            validate_server(url, MockJellyfin.users_token, '1' * 32)

    def test_reject_bad_auth(self):
        class NoAuth(MockJellyfin):
            should_reject_auth = True
        with mock_jellyfin(NoAuth) as url, self.assertRaisesRegex(ProbeError, 'plugin list inaccessible'):
            validate_server(url, MockJellyfin.users_token)

    def test_prevent_ssrf(self):
        for url in ['https://example.com', 'http://192.168.1.1:8096',
                    'http://127.0.0.1:1@evil.example',
                    'http://127.0.0.1:1234?redirect=http://evil.example']:
            with self.subTest(url=url), self.assertRaises(ProbeError):
                request(url, '/Plugins', 'SECRET')


class TestVerifier(unittest.TestCase):
    @staticmethod
    def fixture_archive(name='Sample', version='12.0.1.0', member_name='plugin.dll'):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as z:
            z.writestr('meta.json', json.dumps({'name': name, 'version': version, 'guid': '01234567-89ab-cdef-0123-456789abcdef', 'targetAbi': '12.0.0.0'}))
            z.writestr(member_name, b'DUMMY_BINARY')
        data = stream.getvalue()
        entry = {'name': name, 'version': version, 'sha256': hashlib.sha256(data).hexdigest()}
        return data, entry

    def test_valid_and_bad_hash(self):
        data, entry = self.fixture_archive()
        self.assertEqual('Sample', check_zip(data, entry)[1]['name'])
        with self.assertRaisesRegex(ArtifactError, 'SHA256'):
            check_zip(data + b'corrupt', entry)

    def test_reject_zip_traversal(self):
        data, entry = self.fixture_archive(member_name='../../escaped.dll')
        with self.assertRaisesRegex(ArtifactError, 'unsafe archive path'):
            check_zip(data, entry)

    def test_reject_wrong_identity(self):
        data, entry = self.fixture_archive()
        entry['name'] = 'Wrong Identity'
        with self.assertRaisesRegex(ArtifactError, 'unexpected plugin identity'):
            check_zip(data, entry)

    def test_dll_only_requires_explicit_format(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('IntroSkipper.dll', b'FAKE')
        data = buf.getvalue()
        entry = {'name': 'Intro Skipper', 'version': '12.0.6.0',
                 'sha256': hashlib.sha256(data).hexdigest(), 'archive_format': 'dll-only'}
        self.assertTrue(check_zip(data, entry)[1]['needs_upstream_manifest'])
        with self.assertRaises(ArtifactError):
            check_zip(data, {**entry, 'archive_format': 'with-meta'})


if __name__ == '__main__':
    unittest.main()
