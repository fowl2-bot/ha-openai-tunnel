"""Fail-closed, mocked end-to-end Jellyfin 12 onboarding tests."""
import contextlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from onboarding import (BOXSETS_GUID, INTRODB_GUID, OPEN_SUBTITLES_GUID,
                        Jellyfin, OnboardingError, configure, library_map,
                        parse_options, plan, private_file, main)


FILM_ID = '11111111-1111-1111-1111-111111111111'
TV_ID = '22222222-2222-2222-2222-222222222222'
ADMIN = 'JELLYFIN_TEST_FAKE_TOKEN_12345678'


def options(**updates):
    result = {
        'plugins': ['open-subtitles', 'theintrodb', 'tmdb-box-sets'],
        'subtitle_libraries': ['Movies'], 'subtitle_languages': ['eng'],
        'intro_libraries': ['TV Shows'], 'metadata_collections_libraries': ['Movies'],
        'opensubtitles_username': 'fixture@example.invalid',
        'opensubtitles_password': 'fixture-secret-never-print',
        'subtitle_skip_if_audio_matches': True,
        'subtitle_skip_embedded': True,
    }
    result.update(updates)
    return result


class MockJellyfin(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, status, data=None):
        encoded = json.dumps(data or {}).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def private_access(self):
        return (self.server.state['token_active']
                and f'Token="{ADMIN}"' in self.headers.get('Authorization', ''))

    def do_GET(self):
        if not self.private_access():
            return self.respond(401, {'error': 'no token'})
        if self.path == '/Library/VirtualFolders':
            return self.respond(200, self.server.state['libraries'])
        if self.path == '/Plugins':
            return self.respond(200, self.server.state['plugins'])
        if self.path == f'/Plugins/{OPEN_SUBTITLES_GUID}/Configuration':
            return self.respond(200, self.server.state['os_config'])
        if self.path == f'/Plugins/{INTRODB_GUID}/Configuration':
            return self.respond(200, self.server.state['intro_config'])
        return self.respond(404)

    def do_POST(self):
        n = int(self.headers.get('Content-Length', 0))
        data = json.loads(self.rfile.read(n)) if n else {}
        if self.path == '/Users/AuthenticateByName':
            if data.get('Pw') != 'fixture-admin-secret':
                return self.respond(401)
            self.server.state['token_active'] = True
            return self.respond(200, {'AccessToken': ADMIN, 'User': {'Policy': {'IsAdministrator': self.server.state.get('admin', True)}}})
        if not self.private_access():
            return self.respond(403)
        if self.path == '/Sessions/Logout':
            if self.server.state['logout_status'] != 204:
                return self.respond(self.server.state['logout_status'])
            self.server.state['token_active'] = False
            self.server.state['logout_calls'] += 1
            return self.respond(204)
        if self.path == '/Jellyfin.Plugin.OpenSubtitles/ValidateLoginInfo':
            self.server.state['validation_calls'] += 1
            return self.respond(self.server.state['provider_status'], {'Downloads': 10})
        if self.path == f'/Plugins/{OPEN_SUBTITLES_GUID}/Configuration':
            self.server.state['os_config'] = data
            self.server.state['mutations'].append('credentials')
            return self.respond(204)
        if self.path == f'/Plugins/{INTRODB_GUID}/Configuration':
            self.server.state['intro_config'] = data
            self.server.state['mutations'].append('intro')
            return self.respond(204)
        if self.path == '/Library/VirtualFolders/LibraryOptions':
            for l in self.server.state['libraries']:
                if l['ItemId'] == data['Id']:
                    l['LibraryOptions'] = data['LibraryOptions']
                    self.server.state['mutations'].append('library:' + l['Name'])
                    return self.respond(204)
            return self.respond(404)
        return self.respond(404)


def state():
    return {
        'admin': True, 'provider_status': 200, 'validation_calls': 0, 'mutations': [],
        'token_active': False, 'logout_calls': 0, 'logout_status': 204,
        'libraries': [
            {'Name': 'Movies', 'ItemId': FILM_ID, 'CollectionType': 'movies',
             'LibraryOptions': {'PathInfos': [{'Path': '/media/media-stack/movies'}],
                                'SubtitleDownloadLanguages': None, 'DisabledSubtitleFetchers': [],
                                'AutomaticallyAddToCollection': False,
                                'SomeCustomMetadataOrder': ['TMDb', 'Custom'],
                                'SkipSubtitlesIfAudioTrackMatches': True}},
            {'Name': 'TV Shows', 'ItemId': TV_ID, 'CollectionType': 'tvshows',
             'LibraryOptions': {'PathInfos': [{'Path': '/media/media-stack/tv'}],
                                'DisabledMediaSegmentProviders': ['TheIntroDB'],
                                'CustomId': 'do-not-touch'}},
        ],
        'plugins': [
            {'Id': OPEN_SUBTITLES_GUID, 'Name': 'Open Subtitles', 'Status': 'Active'},
            {'Id': INTRODB_GUID, 'Name': 'TheIntroDB', 'Status': 'Active'},
            {'Id': BOXSETS_GUID, 'Name': 'TMDb Box Sets', 'Status': 'Active'},
        ],
        'os_config': {'Username': '', 'Password': '', 'CredentialsInvalid': False, 'other': 7},
        'intro_config': {'SelectedLibraryIds': '', 'SelectedShowIds': '',
                         'SelectedShowId': '', 'EnableAnonymousUsageReporting': True,
                         'EnableOnDemandFetch': True, 'EnableIntro': True, 'EnableCredits': True,
                         'RefreshAfterDays': 30},
    }


@contextlib.contextmanager
def mock_server():
    server = ThreadingHTTPServer(('127.0.0.1', 0), MockJellyfin)
    server.state = state()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = Jellyfin(server.server_port, 'fixture-admin-secret')
        client.authenticate()
        yield client, server.state
    finally:
        # The CLI may already have revoked the same mock server token.
        if server.state['token_active']:
            client.logout()
        server.shutdown()
        thread.join(timeout=3)
        server.server_close()


class TestOnboarding(unittest.TestCase):
    def test_complete_opt_in_then_idempotent(self):
        with mock_server() as (client, remote):
            cfg = parse_options(options())
            result = configure(client, cfg, apply=False)
            self.assertEqual('plan', result['state'])
            self.assertEqual([], remote['mutations'])
            applied = configure(client, cfg, apply=True)
            self.assertEqual(2, applied['libraries_changed'])
            self.assertEqual(['credentials', 'intro', 'library:Movies', 'library:TV Shows'], remote['mutations'])
            self.assertEqual('eng', remote['libraries'][0]['LibraryOptions']['SubtitleDownloadLanguages'][0])
            self.assertTrue(remote['libraries'][0]['LibraryOptions']['AutomaticallyAddToCollection'])
            self.assertEqual(['TMDb', 'Custom'], remote['libraries'][0]['LibraryOptions']['SomeCustomMetadataOrder'])
            self.assertEqual([{'Path': '/media/media-stack/movies'}], remote['libraries'][0]['LibraryOptions']['PathInfos'])
            self.assertEqual([], remote['libraries'][1]['LibraryOptions']['DisabledMediaSegmentProviders'])
            self.assertEqual('do-not-touch', remote['libraries'][1]['LibraryOptions']['CustomId'])
            self.assertEqual(TV_ID, remote['intro_config']['SelectedLibraryIds'])
            self.assertFalse(remote['intro_config']['EnableOnDemandFetch'])
            self.assertFalse(remote['intro_config']['EnableAnonymousUsageReporting'])
            self.assertEqual(30, remote['intro_config']['RefreshAfterDays'])
            self.assertNotIn('fixture-secret-never-print', json.dumps(applied))
            self.assertNotIn('fixture@example.invalid', json.dumps(applied))
            prev = len(remote['mutations'])
            second = configure(client, cfg, apply=True)
            self.assertEqual(0, second['libraries_changed'])
            self.assertEqual(prev, len(remote['mutations']))
            self.assertEqual(1, remote['validation_calls'])

    def test_provider_failure_aborts_no_library_mutations(self):
        with mock_server() as (client, remote):
            remote['provider_status'] = 429
            with self.assertRaisesRegex(OnboardingError, 'HTTP 429') as raised:
                configure(client, parse_options(options()), apply=True)
            self.assertNotIn('fixture', str(raised.exception))
            self.assertEqual([], remote['mutations'])

    def test_jellyfin_guid_without_hyphens(self):
        with mock_server() as (client, remote):
            for plugin in remote['plugins']:
                plugin['Id'] = plugin['Id'].replace('-', '').upper()
            result = configure(client, parse_options(options()), apply=True)
            self.assertEqual(2, result['libraries_changed'])

    def test_missing_library_and_missing_plugin_fail_preflight(self):
        with mock_server() as (client, remote):
            with self.assertRaisesRegex(OnboardingError, 'unknown Jellyfin library'):
                configure(client, parse_options(options(subtitle_libraries=['Missing'])), apply=True)
            remote['plugins'][1]['Status'] = 'Disabled'
            with self.assertRaisesRegex(OnboardingError, 'not loaded and active'):
                configure(client, parse_options(options()), apply=True)
            self.assertEqual([], remote['mutations'])

    def test_existing_provider_config_preserved(self):
        with mock_server() as (client, remote):
            remote['os_config']['Username'] = 'existing@example.invalid'
            remote['os_config']['Password'] = 'existing-secret'
            with self.assertRaisesRegex(OnboardingError, 'existing OpenSubtitles credentials'):
                configure(client, parse_options(options()), apply=True)
            self.assertEqual([], remote['mutations'])
            cfg = parse_options(options(opensubtitles_username='', opensubtitles_password=''))
            configure(client, cfg, apply=True)
            self.assertEqual(0, remote['validation_calls'])
            self.assertEqual('existing-secret', remote['os_config']['Password'])

    def test_non_admin_credentials_rejected(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), MockJellyfin)
        server.state = state()
        server.state['admin'] = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            client = Jellyfin(server.server_port, 'fixture-admin-secret')
            try:
                with self.assertRaisesRegex(OnboardingError, 'administrator'):
                    client.authenticate()
            finally:
                client.logout()
            self.assertEqual(1, server.state['logout_calls'])
        finally:
            server.shutdown()
            thread.join(timeout=3)
            server.server_close()

    def test_logout_really_revokes_temporary_admin_token(self):
        with mock_server() as (client, remote):
            self.assertTrue(remote['token_active'])
            self.assertEqual('plan', configure(client, parse_options(options()), apply=False)['state'])
            client.logout()
            self.assertEqual(1, remote['logout_calls'])
            self.assertIsNone(client.token)
            with self.assertRaisesRegex(OnboardingError, 'HTTP 401'):
                client.request('GET', '/Library/VirtualFolders')
            client.logout()  # idempotent, does not generate new API calls
            self.assertEqual(1, remote['logout_calls'])

    def test_cli_revokes_token_on_provider_rate_limit(self):
        with mock_server() as (client, remote), tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'internal').mkdir()
            (root / 'options.json').write_text(json.dumps({'auto_configure': True, **options()}))
            (root / 'internal/jellyfin.admin-password').write_text('fixture-admin-secret\n')
            (root / 'options.json').chmod(0o600)
            (root / 'internal/jellyfin.admin-password').chmod(0o600)
            remote['provider_status'] = 429
            with patch('sys.argv', ['onboarding.py', '--apply', '--data-dir', str(root),
                                    '--port', str(client.port)]), patch('sys.stderr', new_callable=io.StringIO) as err:
                self.assertEqual(1, main())
                self.assertIn('HTTP 429', err.getvalue())
                self.assertNotIn('fixture-secret', err.getvalue())
            self.assertEqual(1, remote['logout_calls'])
            self.assertFalse(remote['token_active'])
            self.assertEqual([], remote['mutations'])

    def test_cli_revokes_token_on_success(self):
        with mock_server() as (client, remote), tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'internal').mkdir()
            (root / 'options.json').write_text(json.dumps({'auto_configure': True, **options()}))
            (root / 'internal/jellyfin.admin-password').write_text('fixture-admin-secret\n')
            (root / 'options.json').chmod(0o600)
            (root / 'internal/jellyfin.admin-password').chmod(0o600)
            with patch('sys.argv', ['onboarding.py', '--apply', '--data-dir', str(root),
                                    '--port', str(client.port)]), patch('sys.stdout', new_callable=io.StringIO) as out:
                self.assertEqual(0, main())
                result = json.loads(out.getvalue())
                self.assertEqual('applied', result['state'])
                self.assertNotIn('fixture-secret', out.getvalue())
            self.assertEqual(1, remote['logout_calls'])
            self.assertFalse(remote['token_active'])

    def test_logout_refusal_fails_closed_and_clears_local_token(self):
        with mock_server() as (client, remote):
            remote['logout_status'] = 503
            with self.assertRaisesRegex(OnboardingError, 'HTTP 503'):
                client.logout()
            self.assertIsNone(client.token)
            self.assertTrue(remote['token_active'])  # must not claim revoked
            remote['logout_status'] = 204
            remote['token_active'] = False  # test server cleanup only

    def test_reject_unscoped_plugins_and_mistyped_config(self):
        broken = [
            options(intro_libraries=[]),
            options(subtitle_libraries=['Movies', 'Movies']),
            options(subtitle_libraries=['../Movies']),
            options(subtitle_languages=['eng', 'eng']),
            options(subtitle_languages=['../en']),
            options(subtitle_languages=['EN']),
            options(subtitle_skip_embedded='false'),
            options(plugins=['theintrodb', 'tmdb-box-sets']),
            options(opensubtitles_username='', opensubtitles_password='fixture'),
            options(opensubtitles_username='fixture', opensubtitles_password=''),
            options(metadata_collections_libraries=['TV Shows']),
        ]
        for raw in broken[:-1]:
            with self.subTest(raw=raw), self.assertRaises(OnboardingError):
                parse_options(raw)
        with mock_server() as (client, remote), self.assertRaisesRegex(OnboardingError, 'Movies library'):
            configure(client, parse_options(broken[-1]), apply=True)
            self.assertEqual([], remote['mutations'])

    def test_no_mutation_without_optin(self):
        with mock_server() as (client, remote):
            result = configure(client, parse_options({'plugins': []}), apply=True)
            self.assertEqual([], remote['mutations'])
            self.assertEqual([], result['plugins_selected'])

    def test_block_untrusted_existing_intro_filters(self):
        with mock_server() as (client, remote):
            remote['intro_config']['SelectedShowId'] = 'some-id'
            with self.assertRaisesRegex(OnboardingError, 'existing TheIntroDB'):
                configure(client, parse_options(options()), apply=True)
            self.assertEqual([], remote['mutations'])

    def test_permissions_on_options_and_credentials(self):
        with tempfile.TemporaryDirectory() as td:
            secret = Path(td, 'secret')
            secret.write_text('hunter2')
            secret.chmod(0o600)
            self.assertEqual('hunter2', private_file(secret))
            secret.chmod(0o644)
            with self.assertRaisesRegex(OnboardingError, 'owner-only'):
                private_file(secret)
            secret.chmod(0o600)
            link = Path(td, 'link')
            link.symlink_to(secret)
            with self.assertRaisesRegex(OnboardingError, 'symlink'):
                private_file(link)


class StartupPreflightTests(unittest.TestCase):
    def test_cli_options_preflight_without_api_calls_or_secret_output(self):
        import io
        from unittest.mock import patch
        import onboarding
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            opt = root / 'options.json'
            def invoke(*extra):
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch('sys.argv', ['onboarding.py', '--data-dir', directory,
                                        '--validate-options', *extra]), \
                     contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    code = onboarding.main()
                return code, stdout.getvalue(), stderr.getvalue()
            self.assertEqual(invoke()[0], 0)  # No Supervisor options yet.
            opt.write_text(json.dumps({'auto_configure': True, 'plugins': ['theintrodb']}))
            opt.chmod(0o600)
            code, _, message = invoke()
            self.assertEqual(code, 1)
            self.assertIn('intro_libraries', message)
            opt.write_text(json.dumps({'auto_configure': False, 'plugins': ['theintrodb'],
                                       'intro_libraries': ['TV Shows']}))
            code, _, message = invoke()
            self.assertEqual(code, 1)
            self.assertIn('require auto_configure', message)
            opt.write_text(json.dumps({'auto_configure': True, 'plugins': ['theintrodb'],
                                       'intro_libraries': ['TV Shows']}))
            self.assertEqual(invoke()[0], 0)
            self.assertEqual(invoke('--apply')[0], 1)
            opt.write_text(json.dumps({'auto_configure': True, 'plugins': ['open-subtitles'],
               'opensubtitles_username': 'test@example.invalid',
               'opensubtitles_password': 'never-print-raw-provider-password'}))
            code, output, message = invoke()
            self.assertEqual(code, 0)
            self.assertNotIn('never-print-raw-provider-password', output + message)
            opt.chmod(0o644)
            self.assertEqual(invoke()[0], 1)  # Supervisor secrets must be 0600.

if __name__ == '__main__':
    unittest.main()
