"""Non-admin HA-identity-bound Jellyfin Web broker tests, no real HAOS."""
from http.server import ThreadingHTTPServer
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('jellyfin_web_broker', HERE / 'sso/jellyfin-login.py')
BROKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BROKER)


class FakeJellyfin:
    def __init__(self):
        self.accounts = {'00000000000000000000000000000001': {
            'Id': '00000000000000000000000000000001',
            'Name': 'admin', 'Policy': {'IsAdministrator': True, 'IsDisabled': False}}}
        self.created = []
        self.next_id = 100
        self.pending = {}
        self.logins = []
        self.revoked = []
        self.playback = {}

    def request(self, method, path, token=None, payload=None, expected=200, device=None):
        if method == 'POST' and path == '/Sessions/Logout':
            assert expected == 204
            assert token is not None and token.startswith('root-only-access-token-')
            assert device is not None and device.startswith('ha-web-')
            self.revoked.append(token)
            return None
        if path == '/UserItems/media-ci/UserData':
            if token and token.startswith('root-only-access-token-'):
                uid = token.removeprefix('root-only-access-token-')
            elif token and token.startswith('native-playback-'):
                uid = token.removeprefix('native-playback-')
            else:
                raise ValueError('Unknown playback device token')
            if uid not in self.accounts or self.accounts[uid]['Policy']['IsAdministrator']:
                raise ValueError('Invalid playback account')
            state = self.playback.setdefault(uid, {'Played': False,
                                                    'PlaybackPositionTicks': 0,
                                                    'IsFavorite': False})
            if method == 'GET':
                return state.copy()
            if method == 'POST':
                state.update(payload)
                return state.copy()
            raise AssertionError('Unsupported playback method')
        if method == 'GET' and path == '/Users':
            assert token == 'root-only-admin-session'
            return list(self.accounts.values())
        if method == 'GET' and path.startswith('/Users/'):
            assert token == 'root-only-admin-session'
            uid = path.removeprefix('/Users/')
            if uid not in self.accounts:
                raise ValueError('Unknown account')
            return self.accounts[uid]
        if method == 'POST' and path == '/Users/New':
            assert token == 'root-only-admin-session'
            assert len(payload['Password']) >= 40
            self.next_id += 1
            uid = f'{self.next_id:032x}'
            account = {'Id': uid, 'Name': payload['Name'],
                       'Policy': {'IsAdministrator': False, 'IsDisabled': False}}
            self.created.append(account)
            self.accounts[uid] = account
            return account
        if method == 'POST' and path == '/QuickConnect/Initiate':
            assert device.startswith('ha-web-') and token is None
            code = f'{len(self.pending) + 100001:06d}'
            self.pending[code] = {'Secret': f'test-private-quickconnect-{code}',
                                  'Device': device, 'UserId': None}
            return {'Code': code, 'Secret': self.pending[code]['Secret']}
        if method == 'POST' and path.startswith('/QuickConnect/Authorize?'):
            assert token == 'root-only-admin-session'
            from urllib.parse import urlsplit, parse_qs
            query = parse_qs(urlsplit(path).query)
            self.pending[query['code'][0]]['UserId'] = query['userId'][0]
            return True
        if method == 'POST' and path == '/Users/AuthenticateWithQuickConnect':
            assert token is None and device.startswith('ha-web-')
            code, challenge = next((c, v) for c, v in self.pending.items()
                                   if v['Secret'] == payload['Secret'])
            uid = challenge['UserId']
            self.logins.append(uid)
            account = self.accounts[uid]
            return {'User': account, 'AccessToken': f'root-only-access-token-{uid}',
                    'ServerId': 'server-for-jellyfin-ci'}
        raise AssertionError(f'Unexpected Jellyfin call {method}: {path}')


class WebSessionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.webfile = Path(temp.name) / 'jellyfin.web-users.json'
        self.profile = Path(temp.name) / 'jellyfin.profiles.json'
        self.links = Path(temp.name) / 'jellyfin.web-links.json'
        self.password = Path(temp.name) / 'admin-password'
        self.fake = FakeJellyfin()
        self.patches = [
            patch.object(BROKER, 'WEB_USERS_FILE', self.webfile),
            patch.object(BROKER, 'PROFILES_FILE', self.profile),
            patch.object(BROKER, 'WEB_LINKS_FILE', self.links),
            patch.object(BROKER, 'PASSWORD', self.password),
            patch.object(BROKER, '_admin_token', return_value='root-only-admin-session'),
            patch.object(BROKER, '_jellyfin_request', side_effect=self.fake.request),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        with BROKER.WEB_SESSION_LOCK:
            BROKER.WEB_SESSIONS.clear()
        self.addCleanup(BROKER.WEB_SESSIONS.clear)

    def test_each_ha_user_has_separate_nonadmin_session_and_no_browser_bearer(self):
        a = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        b = BROKER.new_web_session('ha-bob', 'ha-bob-browser-000002')
        self.assertNotEqual(a['UserId'], b['UserId'])
        self.assertEqual(a['AccessToken'], BROKER.WEB_PLACEHOLDER)
        self.assertEqual(b['AccessToken'], BROKER.WEB_PLACEHOLDER)
        self.assertEqual(len(self.fake.created), 2)
        self.assertEqual(self.fake.logins, [a['UserId'], b['UserId']])
        self.assertFalse(any(u['Policy']['IsAdministrator'] for u in self.fake.created))
        self.assertEqual(stat.S_IMODE(self.webfile.stat().st_mode), 0o600)
        self.assertNotIn('AccessToken', self.webfile.read_text())
        self.assertNotIn('Password', self.webfile.read_text())
        auth_a = BROKER.backend_web_authorization('ha-alice', '/jellyfin/Users/Me')
        auth_b = BROKER.backend_web_authorization('ha-bob', '/jellyfin/Users/Me')
        self.assertIn(a['UserId'], auth_a)
        self.assertNotIn(a['UserId'], auth_b)
        self.assertNotIn(b['UserId'], auth_a)
        self.assertNotIn('root-only-admin-session', auth_a + auth_b)
        self.assertEqual(len(BROKER._load_web_users()), 2)
        BROKER.new_web_session('ha-alice', 'ha-alice-browser-0003')
        self.assertEqual(len(self.fake.created), 2, 'Re-login must be idempotent')

    def test_disabled_admin_renamed_and_unknown_mapping_fail_closed(self):
        session = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        uid = session['UserId']
        self.assertRaisesRegex(ValueError, 'No active', BROKER.backend_web_authorization, 'ha-unknown', '/jellyfin/Users/Me')
        for policy in ({'IsAdministrator': True, 'IsDisabled': False},
                       {'IsAdministrator': False, 'IsDisabled': True},
                       {'IsAdministrator': False}):
            self.fake.accounts[uid]['Policy'] = policy
            with patch.object(BROKER, 'WEB_POLICY_RECHECK', -1):
                self.assertRaises(ValueError, BROKER.backend_web_authorization, 'ha-alice', '/jellyfin/Users/Me')
            self.assertRaises(ValueError, BROKER.new_web_session, 'ha-alice', 'ha-alice-browser-0001')
        self.fake.accounts[uid]['Policy'] = {'IsAdministrator': False, 'IsDisabled': False}
        self.fake.accounts[uid]['Name'] = 'Renamed maliciously'
        self.assertRaisesRegex(ValueError, 'renamed', BROKER.new_web_session, 'ha-alice', 'ha-alice-browser-0001')

    def test_unsafe_web_file_symlink_version_and_unmanaged_name_collision_refused(self):
        user = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        data = self.webfile.read_bytes()
        self.webfile.write_text('{"version":5,"users":[]}')
        self.assertRaisesRegex(ValueError, 'Unsupported', BROKER._load_web_users)
        self.webfile.write_bytes(data)
        self.webfile.chmod(0o644)
        self.assertRaisesRegex(ValueError, 'Unsafe', BROKER._load_web_users)
        self.webfile.unlink()
        self.webfile.symlink_to(self.profile)
        with self.assertRaises(OSError):
            BROKER._load_web_users()
        self.webfile.unlink()
        self.fake.accounts['ffffffffffffffffffffffffffffffff'] = {
            'Id': 'ffffffffffffffffffffffffffffffff',
            'Name': BROKER._web_name('ha-bob').upper(),
            'Policy': {'IsAdministrator': False, 'IsDisabled': False}}
        self.assertRaisesRegex(ValueError, 'unmanaged', BROKER.new_web_session, 'ha-bob', 'ha-bob-browser-0001')
        self.assertEqual(len(self.fake.created), 1)

    def test_wrong_identity_expiry_race_and_browser_user_id_not_accepted(self):
        barrier = threading.Barrier(4)
        made = []
        def create():
            barrier.wait()
            made.append(BROKER.new_web_session('ha-same', 'ha-browser-valid-123'))
        workers = [threading.Thread(target=create) for _ in range(4)]
        for worker in workers: worker.start()
        for worker in workers:
            worker.join(timeout=8)
            self.assertFalse(worker.is_alive())
        self.assertEqual(len(self.fake.created), 1)
        self.assertEqual(len({m['UserId'] for m in made}), 1)
        with BROKER.WEB_SESSION_LOCK:
            BROKER.WEB_SESSIONS['ha-same']['expires'] = time.monotonic() - 1
        self.assertRaisesRegex(ValueError, 'Expired', BROKER.backend_web_authorization, 'ha-same', '/jellyfin/Users/Me')
        for ha_id in ('', 'bad\nuser', 'x'*129):
            self.assertRaises(ValueError, BROKER.new_web_session, ha_id, 'ha-browser-valid-123')
        self.assertRaises(ValueError, BROKER.new_web_session, 'ha-other', 'bad-id')

    def test_real_http_broker_never_sends_native_token_and_checks_identity_origin(self):
        with ThreadingHTTPServer(('127.0.0.1', 0), BROKER.Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            self.addCleanup(worker.join, 1)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            def call(method, path, uid='ha-alice', origin='https://home.test:8123',
                     data=None, headers=None):
                conn = http.client.HTTPConnection(*server.server_address, timeout=5)
                all_headers = {'X-Ingress-Path': '/api/hassio_ingress/random-token',
                               'X-Media-Ha-User-Id': uid,
                               'X-Forwarded-Host': 'home.test:8123',
                               'X-Forwarded-Proto': 'https',
                               'X-Media-Request-Method': 'GET',
                               'X-Media-Request-Uri': '/jellyfin/Users/Me'}
                if headers: all_headers.update(headers)
                if data is not None:
                    all_headers['Origin'] = origin
                    all_headers['Content-Type'] = 'application/json'
                conn.request(method, path, data, headers=all_headers)
                response = conn.getresponse()
                result = response.status, dict(response.getheaders()), response.read().decode()
                conn.close()
                return result
            self.assertEqual(call('GET', '/authorize')[0], 401)
            self.assertEqual(call('GET', '/authorize', uid='')[0], 403)
            self.assertEqual(call('GET', '/entry', uid='')[0], 200)  # nginx owns HA admin edge
            payload = json.dumps({'deviceId': 'ha-device-for-ci-123'})
            self.assertEqual(call('POST', '/token', data=payload, origin='https://attacker.invalid')[0], 403)
            self.assertEqual(call('POST', '/token', uid='', data=payload)[0], 403)
            self.assertEqual(call('POST', '/token', data='{}')[0], 400)
            status, response_headers, body = call('POST', '/token', data=payload)
            self.assertEqual(status, 200)
            result = json.loads(body)
            self.assertEqual(result['AccessToken'], BROKER.WEB_PLACEHOLDER)
            self.assertNotIn('root-only-access-token', body)
            self.assertNotIn('root-only-admin-session', body)
            self.assertNotIn('X-Jellyfin-Backend-Authorization', response_headers)
            self.assertEqual(call('GET', '/authorize', uid='ha-other')[0], 401)
            self.assertEqual(call('GET', '/authorize', headers={
                'X-Media-Request-Method': 'POST',
                'X-Media-Request-Origin': 'https://attacker.invalid'})[0], 403)
            self.assertEqual(call('GET', '/authorize', headers={
                'X-Media-Request-Method': 'POST'})[0], 403)
            self.assertEqual(call('GET', '/authorize', headers={
                'X-Media-Request-Method': 'POST',
                'X-Media-Request-Origin': 'https://home.test:8123'})[0], 204)
            status, response_headers, body = call('GET', '/authorize')
            self.assertEqual(status, 204)
            self.assertIn('root-only-access-token', response_headers['X-Jellyfin-Backend-Authorization'])
            self.assertEqual(body, '')
            uid = json.loads(BROKER._read_private(self.webfile))['users'][0]['id']
            bad_uri = '/jellyfin/Movies/Recommendations?UserId=ffffffffffffffffffffffffffffffff'
            self.assertEqual(call('GET', '/authorize', headers={
                'X-Media-Request-Uri': bad_uri})[0], 401)
            self.assertEqual(call('GET', '/authorize', headers={
                'X-Media-Request-Uri': '/jellyfin/Movies/Recommendations?UserId=' + uid})[0], 204)
            # The nginx proxy authorizes the raw request URI but proxies
            # its normalized $uri. Exercise the real broker HTTP boundary,
            # not merely its path-validation helper.
            for raw in (
                    '/jellyfin/Users/../Users/ffffffffffffffffffffffffffffffff',
                    '/jellyfin/Users/%2e%2e/Users/ffffffffffffffffffffffffffffffff',
                    '/jellyfin//Users/ffffffffffffffffffffffffffffffff',
                    '/jellyfin/%2555sers/ffffffffffffffffffffffffffffffff',
                    '/jellyfin/Users%5cffffffffffffffffffffffffffffffff'):
                with self.subTest(raw=raw):
                    response_code, response_headers, _ = call(
                        'GET', '/authorize', headers={'X-Media-Request-Uri': raw})
                    self.assertEqual(response_code, 401)
                    self.assertNotIn('X-Jellyfin-Backend-Authorization', response_headers)
            self.assertEqual(call('GET', '/authorize', headers={
                'X-Media-Request-Uri': '/jellyfin/Items/123%25?foo&bar=baz'})[0], 204)
            self.assertNotIn('root-only-access-token', BROKER.HTML)
            self.assertIn("localStorage.removeItem('jellyfin_credentials')", BROKER.HTML)

    def test_linked_web_and_native_share_exact_jellyfin_user_without_credentials(self):
        old = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        alice = BROKER.create_profile('Alice', 'ha-alice')
        bob = BROKER.create_profile('Bob', 'ha-bob')
        self.assertNotEqual(old['UserId'], alice['id'])
        self.assertRaisesRegex(ValueError, 'unowned', BROKER.link_web_profile, 'ha-bob', alice['key'])
        self.assertRaisesRegex(ValueError, 'Invalid', BROKER.link_web_profile, 'ha-alice', 'shared')
        self.assertRaisesRegex(ValueError, 'unowned', BROKER.link_web_profile, 'ha-alice', bob['key'])
        self.assertFalse(self.links.exists())
        self.assertEqual(BROKER.link_web_profile('ha-alice', alice['key']), alice)
        self.assertEqual(len(self.fake.revoked), 1)
        self.assertEqual(self.fake.revoked[0], 'root-only-access-token-' + old['UserId'])
        self.assertRaisesRegex(ValueError, 'No active', BROKER.backend_web_authorization, 'ha-alice', '/jellyfin/Users/Me')
        merged = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        self.assertEqual(merged['UserId'], alice['id'])
        self.assertEqual(merged['AccessToken'], BROKER.WEB_PLACEHOLDER)
        self.assertEqual(self.fake.logins[-1], alice['id'])
        self.assertIn(alice['id'], BROKER.backend_web_authorization('ha-alice', '/jellyfin/Users/Me'))
        self.assertEqual(BROKER._load_web_links(), [{'ha_id': 'ha-alice', 'profile_key': alice['key']}])
        self.assertEqual(stat.S_IMODE(self.links.stat().st_mode), 0o600)
        self.assertEqual(self.links.stat().st_nlink, 1)
        self.assertNotIn('Password', self.links.read_text())
        self.assertNotIn('AccessToken', self.links.read_text())
        self.assertEqual(BROKER._load_web_users()[0]['id'], old['UserId'],
                         'Legacy Web history must not be silently reassigned')
        self.assertEqual(BROKER.link_web_profile('ha-alice', alice['key']), alice)
        self.assertEqual(BROKER.new_web_session('ha-bob', 'ha-bob-browser-00002')['UserId'] != alice['id'], True)
        self.assertEqual(BROKER.link_web_profile('ha-bob', bob['key']), bob)
        self.assertEqual(BROKER.new_web_session('ha-bob', 'ha-bob-browser-00002')['UserId'], bob['id'])
        self.assertNotEqual(alice['id'], bob['id'])
        self.assertEqual(self.fake.accounts[alice['id']]['Policy']['IsAdministrator'], False)
        self.assertEqual(self.fake.accounts[bob['id']]['Policy']['IsAdministrator'], False)

    def test_linked_user_policy_drift_and_ownership_changes_fail_closed(self):
        alice = BROKER.create_profile('Alice', 'ha-alice')
        BROKER.link_web_profile('ha-alice', alice['key'])
        BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        self.fake.accounts[alice['id']]['Policy']['IsAdministrator'] = True
        with patch.object(BROKER, 'WEB_POLICY_RECHECK', -1):
            self.assertRaises(ValueError, BROKER.backend_web_authorization, 'ha-alice', '/jellyfin/Users/Me')
        self.assertRaises(ValueError, BROKER.new_web_session, 'ha-alice', 'ha-alice-browser-0001')
        self.fake.accounts[alice['id']]['Policy']['IsAdministrator'] = False
        self.fake.accounts[alice['id']]['Policy']['IsDisabled'] = True
        self.assertRaises(ValueError, BROKER.new_web_session, 'ha-alice', 'ha-alice-browser-0001')
        self.fake.accounts[alice['id']]['Policy']['IsDisabled'] = False
        data = json.loads(self.profile.read_text())
        data['profiles'][0]['created_by'] = 'ha-other'
        self.profile.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'no longer belongs'):
            BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        with patch.object(BROKER, 'WEB_POLICY_RECHECK', -1):
            self.assertRaisesRegex(ValueError, 'No active', BROKER.backend_web_authorization, 'ha-alice', '/jellyfin/Users/Me')
        self.assertNotIn('ha-alice', BROKER.WEB_SESSIONS)

    def test_link_file_corruption_symlink_hardlink_atomicity_and_duplicate_mapping(self):
        alice = BROKER.create_profile('Alice', 'ha-alice')
        BROKER.link_web_profile('ha-alice', alice['key'])
        original = self.links.read_bytes()
        self.links.write_text('{"version":2,"links":[]}')
        self.assertRaisesRegex(ValueError, 'Unsupported', BROKER._load_web_links)
        self.links.write_text('{"version":1,"links":[')
        self.assertRaisesRegex(ValueError, 'Corrupt', BROKER._load_web_links)
        self.links.write_bytes(original)
        self.links.chmod(0o644)
        self.assertRaisesRegex(ValueError, 'Unsafe', BROKER._load_web_links)
        self.links.chmod(0o600)
        os.link(self.links, self.links.with_name('hardlink'))
        self.assertRaisesRegex(ValueError, 'Unsafe', BROKER._load_web_links)
        self.links.with_name('hardlink').unlink()
        self.links.unlink()
        self.links.symlink_to(self.profile)
        with self.assertRaises(OSError):
            BROKER._load_web_links()
        self.links.unlink()
        self.links.write_bytes(original)
        self.links.chmod(0o600)
        bad = {'version': 1, 'links': [
            {'ha_id': 'ha-alice', 'profile_key': alice['key']},
            {'ha_id': 'ha-bob', 'profile_key': alice['key']}]}
        self.links.write_text(json.dumps(bad))
        self.assertRaisesRegex(ValueError, 'duplicate', BROKER._load_web_links)
        self.links.write_bytes(original)
        bob = BROKER.create_profile('Bob', 'ha-alice')
        with patch.object(BROKER.os, 'replace', side_effect=OSError('simulated crash')):
            self.assertRaisesRegex(OSError, 'simulated crash',
                                   BROKER.link_web_profile, 'ha-alice', bob['key'])
        self.assertEqual(BROKER._load_web_links(), [{'ha_id': 'ha-alice', 'profile_key': alice['key']}])
        self.assertFalse(list(self.links.parent.glob('.jellyfin.web-links.*.tmp')))

    def test_native_and_web_resume_history_favourites_isolate_and_survive_unlink(self):
        # Contract-level fake Jellyfin API: separate device tokens, same
        # Jellyfin user ID after explicit HA identity binding. This does not
        # substitute for the Docker/Jellyfin 12 end-to-end smoke on CI.
        alice = BROKER.create_profile('Alice', 'ha-alice')
        bob = BROKER.create_profile('Bob', 'ha-bob')
        self.assertEqual(BROKER.link_web_profile('ha-alice', alice['key']), alice)
        self.assertEqual(BROKER.link_web_profile('ha-bob', bob['key']), bob)
        a_web = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        b_web = BROKER.new_web_session('ha-bob', 'ha-bob-browser-0001')
        self.assertEqual(a_web['UserId'], alice['id'])
        self.assertEqual(b_web['UserId'], bob['id'])
        a_native = 'native-playback-' + alice['id']
        b_native = 'native-playback-' + bob['id']
        movie = '/UserItems/media-ci/UserData'
        self.fake.request('POST', movie, token=a_native,
                          payload={'Played': True, 'PlaybackPositionTicks': 9000000})
        web_alice = self.fake.request('GET', movie,
                                     token=BROKER.WEB_SESSIONS['ha-alice']['token'])
        web_bob = self.fake.request('GET', movie,
                                   token=BROKER.WEB_SESSIONS['ha-bob']['token'])
        self.assertEqual(web_alice['PlaybackPositionTicks'], 9000000)
        self.assertTrue(web_alice['Played'])
        self.assertEqual(web_bob['PlaybackPositionTicks'], 0)
        self.assertFalse(web_bob['Played'])
        self.fake.request('POST', movie,
                          token=BROKER.WEB_SESSIONS['ha-bob']['token'],
                          payload={'PlaybackPositionTicks': 3333333, 'IsFavorite': True})
        native_bob = self.fake.request('GET', movie, token=b_native)
        native_alice = self.fake.request('GET', movie, token=a_native)
        self.assertEqual(native_bob['PlaybackPositionTicks'], 3333333)
        self.assertTrue(native_bob['IsFavorite'])
        self.assertEqual(native_alice['PlaybackPositionTicks'], 9000000)
        self.assertFalse(native_alice['IsFavorite'])
        BROKER.unlink_web_profile('ha-alice')
        self.assertEqual(self.fake.request('GET', movie, token=a_native)['Played'], True)
        web_only = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        self.assertNotEqual(web_only['UserId'], alice['id'])
        self.assertFalse(self.fake.request('GET', movie,
                        token=BROKER.WEB_SESSIONS['ha-alice']['token'])['Played'])
        self.assertEqual(self.fake.request('GET', movie, token=b_native)['PlaybackPositionTicks'],
                         3333333)

    def test_unlink_revokes_only_web_session_and_restores_web_only_history(self):
        previous = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        alice = BROKER.create_profile('Alice', 'ha-alice')
        bob = BROKER.create_profile('Bob', 'ha-bob')
        BROKER.link_web_profile('ha-alice', alice['key'])
        linked = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        self.assertEqual(linked['UserId'], alice['id'])
        revoked_before = len(self.fake.revoked)
        self.assertRaisesRegex(ValueError, 'No household', BROKER.unlink_web_profile, 'ha-bob')
        self.assertEqual(len(self.fake.revoked), revoked_before)
        self.assertRaisesRegex(ValueError, 'Invalid HA', BROKER.unlink_web_profile, 'ha-bad\nname')
        self.assertEqual(BROKER.unlink_web_profile('ha-alice'), alice['key'])
        self.assertEqual(len(self.fake.revoked), revoked_before + 1)
        self.assertEqual(self.fake.revoked[-1], 'root-only-access-token-' + alice['id'])
        self.assertEqual(BROKER._load_web_links(), [])
        self.assertRaisesRegex(ValueError, 'No active', BROKER.backend_web_authorization, 'ha-alice', '/jellyfin/Users/Me')
        back = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        self.assertEqual(back['UserId'], previous['UserId'])
        self.assertNotEqual(back['UserId'], alice['id'])
        self.assertIn(alice['id'], self.fake.accounts)  # native account preserved
        self.assertIn(bob['id'], self.fake.accounts)
        self.assertRaisesRegex(ValueError, 'No household', BROKER.unlink_web_profile, 'ha-alice')

    def test_logout_failure_blocks_link_switch_and_unlink_without_impersonation(self):
        first = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        alice = BROKER.create_profile('Alice', 'ha-alice')
        def fail_logout(method, path, **kwargs):
            if path == '/Sessions/Logout':
                raise ValueError('logout unreachable')
            return self.fake.request(method, path, **kwargs)
        with patch.object(BROKER, '_jellyfin_request', side_effect=fail_logout):
            with self.assertRaisesRegex(ValueError, 'logout unreachable'):
                BROKER.link_web_profile('ha-alice', alice['key'])
        self.assertNotIn('ha-alice', BROKER.WEB_SESSIONS)
        self.assertEqual(BROKER._load_web_links(), [])
        BROKER.link_web_profile('ha-alice', alice['key'])
        BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        with patch.object(BROKER, '_jellyfin_request', side_effect=fail_logout):
            with self.assertRaisesRegex(ValueError, 'logout unreachable'):
                BROKER.unlink_web_profile('ha-alice')
        self.assertNotIn('ha-alice', BROKER.WEB_SESSIONS)
        self.assertEqual(BROKER._load_web_links(), [{'ha_id': 'ha-alice', 'profile_key': alice['key']}])
        self.assertEqual(BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')['UserId'], alice['id'])

    def test_browser_supplied_user_selectors_never_override_ha_identity(self):
        alice = BROKER.create_profile('Alice', 'ha-alice')
        bob = BROKER.create_profile('Bob', 'ha-bob')
        BROKER.link_web_profile('ha-alice', alice['key'])
        BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        base = '/jellyfin/Users/Me'
        for path in (base, f'/jellyfin/Users/{alice["id"]}/Items',
                     f'/jellyfin/Movies/Recommendations?UserId={alice["id"]}',
                     f'/jellyfin/Movies/Recommendations?userId={alice["id"].upper()}',
                     '/jellyfin/Items/123%25?foo&bar=baz'):
            token = BROKER.backend_web_authorization('ha-alice', path)
            self.assertIn(alice['id'], token)
            self.assertNotIn('admin', token.lower())
        for path in (f'/jellyfin/Users/{bob["id"]}/Items',
                     f'/jellyfin/Movies/Recommendations?UserId={bob["id"]}',
                     f'/jellyfin/Movies/Recommendations?user%49d={bob["id"]}',
                     f'/jellyfin/Movies/Recommendations?userIds={alice["id"]},{bob["id"]}',
                     f'/jellyfin/Movies/Recommendations?UserId={alice["id"]}&UserId={bob["id"]}',
                     '/jellyfin/Movies/Recommendations?UserId=',
                     f'/jellyfin/Users/%25{bob["id"]}',
                     'http://attacker.test/jellyfin/Users/Me',
                     '/elsewhere/Users/Me', ''):
            with self.subTest(path=path):
                self.assertRaises(ValueError, BROKER.backend_web_authorization,
                                  'ha-alice', path)
        self.assertIn('ha-alice', BROKER.WEB_SESSIONS,
                      'Rejected selectors must not change active HA identity')

    def test_server_session_expiry_and_policy_revocation_cannot_reuse_old_bearer(self):
        alice = BROKER.create_profile('Alice', 'ha-alice')
        BROKER.link_web_profile('ha-alice', alice['key'])
        BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        with BROKER.WEB_SESSION_LOCK:
            BROKER.WEB_SESSIONS['ha-alice']['expires'] = time.monotonic() - 1
        self.assertRaisesRegex(ValueError, 'Expired', BROKER.backend_web_authorization, 'ha-alice', '/jellyfin/Users/Me')
        self.assertEqual(len(self.fake.revoked), 1)
        BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        self.fake.accounts[alice['id']]['Policy']['IsDisabled'] = True
        with patch.object(BROKER, 'WEB_POLICY_RECHECK', -1):
            self.assertRaises(ValueError, BROKER.backend_web_authorization, 'ha-alice', '/jellyfin/Users/Me')
        self.assertEqual(len(self.fake.revoked), 2)
        self.assertNotIn('ha-alice', BROKER.WEB_SESSIONS)
        self.assertEqual(BROKER._load_web_links(), [{'ha_id': 'ha-alice', 'profile_key': alice['key']}])

    def test_real_http_link_form_self_identity_origin_action_replay_and_device_pairing(self):
        from urllib.parse import urlencode
        alice = BROKER.create_profile('Alice', 'ha-alice')
        bob = BROKER.create_profile('Bob', 'ha-bob')
        with ThreadingHTTPServer(('127.0.0.1', 0), BROKER.Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            self.addCleanup(worker.join, 1)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            def send(method, uid='ha-alice', data=None, origin='https://home.test:8123'):
                conn = http.client.HTTPConnection(*server.server_address, timeout=5)
                headers = {'X-Ingress-Path': '/api/hassio_ingress/example',
                           'X-Media-Ha-User-Id': uid,
                           'X-Forwarded-Host': 'home.test:8123',
                           'X-Forwarded-Proto': 'https'}
                payload = None if data is None else urlencode(data)
                if payload is not None:
                    headers.update({'Origin': origin, 'Content-Type': 'application/x-www-form-urlencoded'})
                conn.request(method, '/pair', payload, headers)
                response = conn.getresponse()
                result = response.status, response.read().decode()
                conn.close()
                return result
            status, page = send('GET')
            self.assertEqual(status, 200)
            select = re.search(r'<select id="web-profile"[^>]*>(.*?)</select>', page, re.S)
            self.assertIsNotNone(select)
            self.assertIn(alice['key'], select.group(1))
            self.assertNotIn(bob['key'], select.group(1))
            csrf = re.findall(r'name="csrf" value="([^"]+)"', page)[2]
            form = {'csrf': csrf, 'action': 'web-link', 'profile': alice['key']}
            self.assertEqual(send('POST', uid='ha-bob', data=form)[0], 403)
            self.assertEqual(send('POST', data=form)[0], 403)
            form = {**form, 'csrf': re.findall(r'name="csrf" value="([^"]+)"', send('GET')[1])[2]}
            self.assertEqual(send('POST', data=form, origin='https://evil.test')[0], 403)
            self.assertEqual(send('POST', data={**form, 'profile': bob['key']})[0], 503)
            self.assertFalse(self.links.exists())
            form = {**form, 'csrf': re.findall(r'name="csrf" value="([^"]+)"', send('GET')[1])[2]}
            self.assertEqual(send('POST', data={**form, 'action': 'pair', 'code': '123456'})[0], 403)
            form = {**form, 'csrf': re.findall(r'name="csrf" value="([^"]+)"', send('GET')[1])[2]}
            status, page = send('POST', data=form)
            self.assertEqual(status, 200)
            self.assertIn('Web profile linked', page)
            self.assertIn(alice['key'], page)
            self.assertEqual(send('POST', data=form)[0], 403)
            self.assertEqual(BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')['UserId'], alice['id'])
            code = BROKER._jellyfin_request('POST', '/QuickConnect/Initiate', device='ha-web-testnative-123')['Code']
            self.assertEqual(BROKER.authorize_viewer(code, alice['key']), True)
            self.assertEqual(self.fake.logins[-1], alice['id'])
            self.assertEqual(send('GET', uid='ha-bob')[0], 200)
            self.assertEqual(BROKER._load_web_links()[0]['ha_id'], 'ha-alice')
            status, page = send('GET', uid='ha-alice')
            self.assertEqual(status, 200)
            self.assertIn('Disconnect my Web profile', page)
            tokens = re.findall(r'name="csrf" value="([^"]+)"', page)
            self.assertEqual(len(tokens), 4, 'Expected pair/create/link/unlink tokens')
            unlink = {'csrf': tokens[3], 'action': 'web-unlink'}
            self.assertEqual(send('POST', uid='ha-bob', data=unlink)[0], 403)
            self.assertEqual(send('POST', uid='ha-alice', data=unlink)[0], 403)
            status, page = send('GET', uid='ha-alice')
            unlink = {'csrf': re.findall(r'name="csrf" value="([^"]+)"', page)[3],
                      'action': 'web-unlink'}
            self.assertEqual(send('POST', uid='ha-alice', data=unlink,
                                  origin='https://attacker.test')[0], 403)
            # Wrong-Origin requests must not consume a legitimate CSRF form.
            self.assertEqual(send('POST', uid='ha-alice', data={**unlink,
                                  'action': 'web-link', 'profile': alice['key']})[0], 403)
            status, page = send('GET', uid='ha-alice')
            unlink = {'csrf': re.findall(r'name="csrf" value="([^"]+)"', page)[3],
                      'action': 'web-unlink'}
            self.assertEqual(send('POST', uid='ha-alice', data={**unlink, 'profile': bob['key']})[0], 400)
            self.assertEqual(BROKER._load_web_links()[0]['ha_id'], 'ha-alice')
            status, page = send('GET', uid='ha-alice')
            unlink = {'csrf': re.findall(r'name="csrf" value="([^"]+)"', page)[3],
                      'action': 'web-unlink'}
            status, body = send('POST', uid='ha-alice', data=unlink)
            self.assertEqual(status, 200)
            self.assertIn('Web profile disconnected', body)
            self.assertEqual(send('POST', uid='ha-alice', data=unlink)[0], 403)
            self.assertEqual(BROKER._load_web_links(), [])
            self.assertNotIn('Disconnect my Web profile', send('GET', uid='ha-alice')[1])
            self.assertEqual(BROKER.authorize_viewer(
                BROKER._jellyfin_request('POST', '/QuickConnect/Initiate',
                                        device='ha-web-anothernative-123')['Code'],
                alice['key']), True, 'Unlink must preserve TV/phone pairing')

    def test_ingress_nginx_proxy_always_replaces_user_credentials(self):
        conf = (HERE / 'sso/jellyfin-ingress.conf').read_text()
        nginx = (HERE / 'sso/nginx.conf').read_text()
        for required in ('auth_request /__media_stack_jellyfin_auth;',
                         'proxy_set_header Authorization $jellyfin_backend_auth;',
                         'proxy_set_header X-Emby-Token "";',
                         'proxy_set_header X-Media-Request-Uri $request_uri;',
                         'proxy_set_header X-Api-Key "";',
                         'proxy_set_header Cookie "";',
                         'proxy_set_header X-Media-Ha-User-Id $http_x_remote_user_id;',
                         'internal;'):
            self.assertIn(required, conf)
        self.assertIn('jellyfin_safe_args', nginx)
        self.assertIn('jellyfin_sensitive_endpoint', nginx)
        # The route forwarded to Jellyfin is nginx's normalized $uri;
        # identity authorization sees raw $request_uri. Keep both parts
        # visible to these deliberate canonicalization regression tests.
        self.assertIn('map $uri $jellyfin_backend_path', nginx)
        self.assertIn('proxy_pass http://127.0.0.1:8096$jellyfin_backend_path?$jellyfin_safe_args;', conf)


if __name__ == '__main__':
    unittest.main()
