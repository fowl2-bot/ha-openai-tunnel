"""Host checks for the actual CSRF-enabled native Seerr session contract.

These are request/transport guards only. Live native CSRF middleware was
tested separately against the pinned OCI image under --network none.
"""
import unittest
from unittest.mock import patch

from je_seerr import ExperienceError
from real_seerr import (request, native_csrf_pair,
                        require_native_csrf_enabled,
                        verify_native_csrf_http)

A = 'connect.sid=actual-isolated-alice-seerr-cookie'
B = 'connect.sid=actual-isolated-bob-seerr-cookie'
CA = ('_csrf=alice-cookie-secret-123456', 'alice-salt-token-123456789')
CB = ('_csrf=bob-cookie-secret-987654', 'bob-salt-token-987654321')


class Response:
    def __init__(self, status=200, headers=None, payload=b'{}'):
        self.status = status
        self._headers = list(headers or [])
        self._payload = payload

    def getheaders(self):
        return self._headers

    def read(self, size):
        return self._payload[:size]


class Connection:
    def __init__(self, response):
        self.response = response
        self.calls = []
        self.closed = False

    def request(self, method, path, body=None, headers=None):
        self.calls.append((method, path, body, dict(headers or {})))

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class NativeCsrfTransportTests(unittest.TestCase):
    def get_connection(self, response):
        fake = Connection(response)
        return fake, patch('real_seerr.http.client.HTTPConnection',
                           return_value=fake)

    def test_session_mints_real_cookie_secret_and_decodes_token(self):
        fake, scope = self.get_connection(Response(headers=[
            ('Set-Cookie', '_csrf=abc%2Dnative-123456; HttpOnly; Secure'),
            ('set-cookie', 'XSRF-TOKEN=salt%2Dtoken-123456; Secure'),
        ]))
        with scope:
            pair = native_csrf_pair(A, require_present=True)
        self.assertEqual(pair, ('_csrf=abc%2Dnative-123456',
                                'salt-token-123456'))
        self.assertEqual(fake.calls[0][:2], ('GET', '/api/v1/auth/me'))
        self.assertEqual(fake.calls[0][3]['Cookie'], A)
        self.assertTrue(fake.closed)

    def test_missing_csrf_cookies_cannot_pass_enabled_gate(self):
        fake, scope = self.get_connection(Response())
        with scope, self.assertRaisesRegex(ExperienceError, 'both required'):
            native_csrf_pair(A, require_present=True)
        self.assertTrue(fake.closed)

    def test_preinitialization_may_have_csrf_off_but_never_claim_enabled(self):
        fake, scope = self.get_connection(Response())
        with scope:
            self.assertIsNone(native_csrf_pair())
        self.assertEqual(fake.calls[0][1], '/api/v1/settings/public')

    def test_partial_or_duplicate_csrf_cookies_fail_closed(self):
        cases = [
            [('Set-Cookie', '_csrf=abcde12345; HttpOnly')],
            [('Set-Cookie', 'XSRF-TOKEN=abcde12345; Secure')],
            [('Set-Cookie', '_csrf=abcde12345'),
             ('Set-Cookie', '_csrf=another12345'),
             ('Set-Cookie', 'XSRF-TOKEN=abcde12345')],
            [('Set-Cookie', '_csrf=abcde12345'),
             ('Set-Cookie', 'XSRF-TOKEN=%0AHeader%3Aevil')],
        ]
        for headers in cases:
            fake, scope = self.get_connection(Response(headers=headers))
            with self.subTest(headers=len(headers)), scope:
                with self.assertRaises(ExperienceError):
                    native_csrf_pair(A, require_present=True)
            self.assertTrue(fake.closed)

    def test_browser_post_contains_exact_csrf_pair_not_admin_delegation(self):
        fake, scope = self.get_connection(Response(status=403))
        with scope:
            status, body, cookies = request(
                'POST', '/request/123/approve', cookie=A, csrf=CA)
        self.assertEqual((status, body, cookies), (403, {}, []))
        method, path, body, headers = fake.calls[0]
        self.assertEqual((method, path), (
            'POST', '/api/v1/request/123/approve'))
        self.assertEqual(headers['Cookie'], A + '; ' + CA[0])
        self.assertEqual(headers['X-XSRF-TOKEN'], CA[1])
        self.assertNotIn('X-Api-Key', headers)
        self.assertNotIn('X-Api-User', headers)
        self.assertTrue(fake.closed)

    def test_malformed_csrf_header_never_attempts_network(self):
        for pair in ((CA[0], 'abc\r\nX-Api-Key:evil'),
                     ('_csrf=bad\r\nInjected:1', CA[1]),
                     ('_csrf=short', CA[1]),
                     ('_csrf=properlong12345', ''),
                     ('_csrf=properlong12345', True),
                     (CA[0], CA[1], 'unexpected')):
            with self.subTest(pair=repr(pair)), patch(
                    'real_seerr.http.client.HTTPConnection') as conn:
                with self.assertRaises(ExperienceError):
                    request('POST', '/request', cookie=A, csrf=pair)
                conn.assert_not_called()


class NativeCsrfAcceptanceTests(unittest.TestCase):
    def test_valid_session_csrf_gets_through_then_missing_and_wrong_denied(self):
        calls = []
        def api(method, path, *, cookie=None, csrf=None):
            self.assertEqual((method, path),
                             ('POST', '/request/2147483647/approve'))
            calls.append((cookie, csrf))
            if cookie == A and csrf == CA:
                return 404, {}, []
            if cookie == B and csrf == CB:
                return 404, {}, []
            return 403, {}, []
        self.assertTrue(verify_native_csrf_http(
            api, A, B, {A: CA, B: CB}))
        self.assertEqual(len(calls), 6)

    def test_csrf_mismatch_or_inactive_middleware_fails_acceptance(self):
        def api(method, path, *, cookie=None, csrf=None):
            return 404, {}, []  # Server accidentally lets POST bypass CSRF
        with self.assertRaises(ExperienceError):
            verify_native_csrf_http(api, A, B, {A: CA, B: CB})

    def test_bad_or_shared_user_context_fails_without_requests(self):
        for cookies, contexts in (
            ((A, A), {A: CA}),
            ((A, B), {A: CA, B: CA}),
            ((A, B), {A: CA}),
        ):
            with self.subTest(cookies=cookies, contexts=contexts):
                with patch('real_seerr.request') as api:
                    with self.assertRaises(ExperienceError):
                        verify_native_csrf_http(api, *cookies, contexts)
                    api.assert_not_called()

    def test_csrf_readback_requires_actual_boolean_true(self):
        for network in ({'csrfProtection': False},
                        {'csrfProtection': 1}, {}, None):
            with self.subTest(network=network):
                with self.assertRaises(ExperienceError):
                    require_native_csrf_enabled(
                        lambda *a, **k: (200, network, []), 'synthetic')
