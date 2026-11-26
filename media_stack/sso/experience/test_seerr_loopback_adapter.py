"""Loopback HTTP protocol proof only. No Seerr/Jellyfin/HAOS or Docker."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import unittest

from je_seerr import ExperienceError
from seerr_loopback_adapter import LoopbackSeerr
from seerr_quickconnect_contract import prepare_existing_qc_session
from seerr_household_policy import HOUSEHOLD_PERMISSIONS

A = '11111111222233334444555555555555'
B = 'aaaaaaaa111122223333444444444444'
KEY = 'a' * 32


class SyntheticSeerr(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data, *, cookie=None, csrf=None):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        if cookie is not None:
            self.send_header('Set-Cookie', cookie)
        if csrf is not None:
            self.send_header('Set-Cookie', '_csrf=' + csrf + '; Path=/')
            self.send_header('Set-Cookie', 'XSRF-TOKEN=token-' + csrf + '; Path=/')
            if self.server.duplicate_csrf:
                self.send_header('Set-Cookie', '_csrf=duplicate-secret; Path=/')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ('/api/v1/settings/main', '/api/v1/settings/network', '/api/v1/user?take=1000'):
            if self.headers.get('X-Api-Key') != KEY or self.headers.get('Cookie'):
                return self.reply(403, {})
            if self.path == '/api/v1/settings/main':
                return self.reply(200, {'newPlexLogin': False, 'defaultPermissions': HOUSEHOLD_PERMISSIONS})
            if self.path == '/api/v1/settings/network':
                return self.reply(200, {'csrfProtection': self.server.csrf_enabled})
            records = self.server.records
            return self.reply(200, {'results': records,
                                    'pageInfo': {'pages': 1, 'results': len(records)}})
        if self.path == '/api/v1/settings/public':
            return self.reply(200, {}, csrf='anonymous-csrf-secret' if not self.server.omit_csrf else None)
        if self.path == '/api/v1/auth/me':
            if self.headers.get('X-Api-Key'):
                return self.reply(403, {})
            cookie = self.headers.get('Cookie')
            record = next((r for r in self.server.records
                           if cookie == 'connect.sid=isolated-user-' + str(r['id']) + '-cookie'
                           and cookie not in self.server.revoked), None)
            return self.reply(200, record, csrf='user-' + str(record['id']) + '-csrf-secret') if record else self.reply(self.server.denial_status, {'status': self.server.denial_status})
        return self.reply(404, {})

    def do_POST(self):
        parts = (self.headers.get('Cookie') or '').split('; ')
        cookie = next((p for p in parts if p.startswith('connect.sid=')), None)
        secret = 'anonymous-csrf-secret' if cookie is None else 'user-' + cookie.split('-')[-2] + '-csrf-secret'
        if '_csrf=' + secret not in parts or self.headers.get('X-XSRF-TOKEN') != 'token-' + secret:
            return self.reply(403, {})
        if self.path == '/api/v1/auth/logout':
            if self.headers.get('X-Api-Key') or not cookie:
                return self.reply(403, {})
            if cookie not in ('connect.sid=isolated-user-17-cookie',
                              'connect.sid=isolated-user-18-cookie'):
                return self.reply(401, {})
            if not self.server.false_logout:
                self.server.revoked.add(cookie)
            return self.reply(200, {'status': 'ok'})
        if self.headers.get('X-Api-Key') or cookie:
            return self.reply(403, {})
        if self.path == '/api/v1/auth/jellyfin/quickconnect/initiate':
            self.server.counter += 1
            code = f'{123450 + self.server.counter:06d}'
            secret = f'{self.server.counter:032x}'
            self.server.pending[secret] = {'code': code, 'uid': None}
            return self.reply(200, {'code': code, 'secret': secret})
        if self.path == '/api/v1/auth/jellyfin/quickconnect/authenticate':
            length = int(self.headers.get('Content-Length', '0'))
            secret = json.loads(self.rfile.read(length)).get('secret')
            pending = self.server.pending.get(secret)
            if not pending or not pending['uid']:
                return self.reply(403, {})
            record = next(r for r in self.server.records
                          if r['jellyfinUserId'] == pending['uid'])
            cookie = 'connect.sid=isolated-user-' + str(record['id']) + '-cookie'
            if self.server.corrupt_cookie:
                cookie = 'connect.sid=bad; Domain=untrusted.example'
            response_user = record.copy()
            if self.server.elevate_after_auth:
                record['permissions'] = 2
            return self.reply(200, response_user, cookie=cookie)
        self.server.mutations += 1
        return self.reply(404, {})


class LoopbackContractTests(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), SyntheticSeerr)
        server.records = [{'id': 17, 'jellyfinUserId': A, 'permissions': HOUSEHOLD_PERMISSIONS},
                          {'id': 18, 'jellyfinUserId': B, 'permissions': HOUSEHOLD_PERMISSIONS}]
        server.pending = {}
        server.counter = 0
        server.mutations = 0
        server.corrupt_cookie = False
        server.elevate_after_auth = False
        server.revoked = set()
        server.csrf_enabled = True
        server.omit_csrf = False
        server.duplicate_csrf = False
        server.false_logout = False
        server.denial_status = 403
        self.server = server
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.adapter = LoopbackSeerr(server.server_port, KEY)

    def identify(self, ha, uid, name):
        return lambda actor: {'ha_id': ha, 'id': uid, 'name': name} if actor == ha else None

    @staticmethod
    def jellyfin(uid, name):
        return lambda requested: {'Id': uid, 'Name': name,
                                   'Policy': {'IsAdministrator': False,
                                              'IsDisabled': False}}

    def authorize(self, code, uid):
        for pending in self.server.pending.values():
            if pending['code'] == code:
                pending['uid'] = uid
                return True
        return False

    def test_two_users_real_loopback_http_session_cookie_distinct(self):
        results = []
        for ha, uid, name, seerr_id in (('ha-alice', A, 'Media Stack - Alice', 17),
                                        ('ha-bob', B, 'Media Stack - Bob', 18)):
            outcome = prepare_existing_qc_session(
                ha, resolve_ha=self.identify(ha, uid, name),
                jellyfin=self.jellyfin(uid, name), seerr=self.adapter,
                authorize=self.authorize)
            self.assertEqual(outcome['seerr_user_id'], seerr_id)
            self.assertEqual(outcome['jellyfin_user_id'], uid)
            results.append(outcome['cookie'])
        self.assertNotEqual(*results)
        self.assertEqual(self.server.mutations, 0)
        self.assertEqual(len(self.server.records), 2)

    def test_wrong_cookie_or_permission_denied(self):
        self.server.records[0]['permissions'] = 2
        with self.assertRaisesRegex(ExperienceError, 'rights'):
            prepare_existing_qc_session(
                'ha-alice', resolve_ha=self.identify('ha-alice', A, 'Media Stack - Alice'),
                jellyfin=self.jellyfin(A, 'Media Stack - Alice'),
                seerr=self.adapter, authorize=self.authorize)
        self.assertEqual(self.server.counter, 0)
        self.assertEqual(self.server.mutations, 0)

    def test_bad_cookie_headers_rejected_after_native_auth(self):
        self.server.corrupt_cookie = True
        with self.assertRaisesRegex(ExperienceError, 'session cookie'):
            prepare_existing_qc_session(
                'ha-alice', resolve_ha=self.identify('ha-alice', A, 'Media Stack - Alice'),
                jellyfin=self.jellyfin(A, 'Media Stack - Alice'),
                seerr=self.adapter, authorize=self.authorize)

    def test_postauth_rights_elevation_logs_out_real_loopback_session(self):
        self.server.elevate_after_auth = True
        with self.assertRaisesRegex(ExperienceError, 'rights mismatched'):
            prepare_existing_qc_session(
                'ha-alice', resolve_ha=self.identify('ha-alice', A, 'Media Stack - Alice'),
                jellyfin=self.jellyfin(A, 'Media Stack - Alice'),
                seerr=self.adapter, authorize=self.authorize)
        cookie = 'connect.sid=isolated-user-17-cookie'
        self.assertIn(cookie, self.server.revoked)
        with self.assertRaisesRegex(ExperienceError, 'status'):
            self.adapter.whoami(cookie)
        self.assertEqual(self.server.mutations, 0)

    def test_normal_loopback_logout_and_denied_admin_key(self):
        outcome = prepare_existing_qc_session(
            'ha-alice', resolve_ha=self.identify('ha-alice', A, 'Media Stack - Alice'),
            jellyfin=self.jellyfin(A, 'Media Stack - Alice'),
            seerr=self.adapter, authorize=self.authorize)
        cookie = outcome['cookie']
        self.assertTrue(self.adapter.logout(cookie))
        self.assertIn(cookie, self.server.revoked)
        with self.assertRaises(ExperienceError):
            self.adapter.whoami(cookie)
        with self.assertRaises(ExperienceError):
            self.adapter._read('POST', '/auth/logout', actor='admin', cookie=cookie,
                               payload={})
        self.assertEqual(self.server.mutations, 0)

    def test_disabled_native_csrf_denies_before_challenge(self):
        self.server.csrf_enabled = False
        with self.assertRaisesRegex(ExperienceError, 'CSRF'):
            self.adapter.initiate()
        self.assertEqual(self.server.counter, 0)

    def test_missing_native_csrf_pair_denies_before_challenge(self):
        self.server.omit_csrf = True
        with self.assertRaisesRegex(ExperienceError, 'CSRF'):
            self.adapter.initiate()
        self.assertEqual(self.server.counter, 0)

    def test_duplicate_csrf_response_denies_before_challenge(self):
        self.server.duplicate_csrf = True
        with self.assertRaisesRegex(ExperienceError, 'Ambiguous native Seerr CSRF'):
            self.adapter.initiate()
        self.assertEqual(self.server.counter, 0)

    def test_csrf_disabled_after_login_refuses_unsafe_logout(self):
        outcome = prepare_existing_qc_session(
            'ha-alice', resolve_ha=self.identify('ha-alice', A, 'Media Stack - Alice'),
            jellyfin=self.jellyfin(A, 'Media Stack - Alice'),
            seerr=self.adapter, authorize=self.authorize)
        self.server.csrf_enabled = False
        with self.assertRaisesRegex(ExperienceError, 'CSRF'):
            self.adapter.logout(outcome['cookie'])
        self.assertNotIn(outcome['cookie'], self.server.revoked)

    def test_logout_success_response_without_revocation_is_not_success(self):
        outcome = prepare_existing_qc_session(
            'ha-alice', resolve_ha=self.identify('ha-alice', A, 'Media Stack - Alice'),
            jellyfin=self.jellyfin(A, 'Media Stack - Alice'),
            seerr=self.adapter, authorize=self.authorize)
        self.server.false_logout = True
        with self.assertRaises(ExperienceError):
            self.adapter.logout(outcome['cookie'])
        self.assertEqual(self.adapter.whoami(outcome['cookie'])['id'], 17)

    def test_backend_error_after_logout_does_not_prove_revocation(self):
        outcome = prepare_existing_qc_session(
            'ha-alice', resolve_ha=self.identify('ha-alice', A, 'Media Stack - Alice'),
            jellyfin=self.jellyfin(A, 'Media Stack - Alice'),
            seerr=self.adapter, authorize=self.authorize)
        self.server.denial_status = 500
        with self.assertRaises(ExperienceError):
            self.adapter.logout(outcome['cookie'])

    def test_no_admin_mutation_api_and_no_remote_address(self):
        with self.assertRaisesRegex(ExperienceError, 'read-only'):
            self.adapter.call('POST', '/user/import-from-jellyfin', {'jellyfinUserIds': [A]})
        with self.assertRaises(ExperienceError):
            self.adapter._read('GET', '/request')
        for port in (0, -1, True, 65536, '5055'):
            with self.subTest(port=port):
                with self.assertRaises(ExperienceError):
                    LoopbackSeerr(port, KEY)
        self.assertEqual(self.server.mutations, 0)


if __name__ == '__main__':
    unittest.main()
