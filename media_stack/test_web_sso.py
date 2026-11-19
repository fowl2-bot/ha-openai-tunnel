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

    def request(self, method, path, token=None, payload=None, expected=200, device=None):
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
        auth_a = BROKER.backend_web_authorization('ha-alice')
        auth_b = BROKER.backend_web_authorization('ha-bob')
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
        self.assertRaisesRegex(ValueError, 'No active', BROKER.backend_web_authorization, 'ha-unknown')
        for policy in ({'IsAdministrator': True, 'IsDisabled': False},
                       {'IsAdministrator': False, 'IsDisabled': True},
                       {'IsAdministrator': False}):
            self.fake.accounts[uid]['Policy'] = policy
            with patch.object(BROKER, 'WEB_POLICY_RECHECK', -1):
                self.assertRaises(ValueError, BROKER.backend_web_authorization, 'ha-alice')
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
        self.assertRaisesRegex(ValueError, 'No active', BROKER.backend_web_authorization, 'ha-same')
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
                               'X-Media-Request-Method': 'GET'}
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
        self.assertRaisesRegex(ValueError, 'No active', BROKER.backend_web_authorization, 'ha-alice')
        merged = BROKER.new_web_session('ha-alice', 'ha-alice-browser-0001')
        self.assertEqual(merged['UserId'], alice['id'])
        self.assertEqual(merged['AccessToken'], BROKER.WEB_PLACEHOLDER)
        self.assertEqual(self.fake.logins[-1], alice['id'])
        self.assertIn(alice['id'], BROKER.backend_web_authorization('ha-alice'))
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
            self.assertRaises(ValueError, BROKER.backend_web_authorization, 'ha-alice')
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
            with self.assertRaisesRegex(ValueError, 'no longer belongs'):
                BROKER.backend_web_authorization('ha-alice')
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

    def test_ingress_nginx_proxy_always_replaces_user_credentials(self):
        conf = (HERE / 'sso/jellyfin-ingress.conf').read_text()
        nginx = (HERE / 'sso/nginx.conf').read_text()
        for required in ('auth_request /__media_stack_jellyfin_auth;',
                         'proxy_set_header Authorization $jellyfin_backend_auth;',
                         'proxy_set_header X-Emby-Token "";',
                         'proxy_set_header X-Api-Key "";',
                         'proxy_set_header Cookie "";',
                         'proxy_set_header X-Media-Ha-User-Id $http_x_remote_user_id;',
                         'internal;'):
            self.assertIn(required, conf)
        self.assertIn('jellyfin_safe_args', nginx)
        self.assertIn('jellyfin_sensitive_endpoint', nginx)


if __name__ == '__main__':
    unittest.main()
