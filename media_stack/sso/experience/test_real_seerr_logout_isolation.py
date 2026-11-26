"""Synthetic acceptance-contract tests, not native Seerr evidence."""
import unittest
from je_seerr import ExperienceError
from real_seerr import verify_native_logout_isolation
from test_real_seerr_cookie_boundary import ALICE, BOB, SID_A, SID_B

SID_A2 = 'connect.sid=actual-isolated-alice-second-cookie'


class LogoutIsolationTests(unittest.TestCase):
    def setUp(self):
        self.sessions = {SID_A: dict(ALICE), SID_A2: dict(ALICE), SID_B: dict(BOB)}
        self.calls = []
        self.logout_status = 200
        self.logout_body = {'status': 'ok'}
        self.remove = [SID_A2]
        self.after_logout_status = 403

    def request(self, method, path, *, cookie):
        self.calls.append((method, path, cookie))
        if (method, path) == ('GET', '/auth/me'):
            if cookie in self.sessions:
                return 200, self.sessions[cookie], []
            return self.after_logout_status, {}, []
        if (method, path, cookie) != ('POST', '/auth/logout', SID_A2):
            raise AssertionError('Unexpected native browser operation')
        for sid in self.remove:
            self.sessions.pop(sid, None)
        return self.logout_status, self.logout_body, []

    def verify(self, second=SID_A2):
        return verify_native_logout_isolation(
            request_fn=self.request, allowed=ALICE, denied=BOB,
            allowed_cookie=SID_A, denied_cookie=SID_B, second_cookie=second)

    def test_only_selected_browser_loses_session(self):
        self.assertTrue(self.verify())
        self.assertEqual(self.calls, [
            ('GET', '/auth/me', SID_A),
            ('GET', '/auth/me', SID_A2),
            ('GET', '/auth/me', SID_B),
            ('POST', '/auth/logout', SID_A2),
            ('GET', '/auth/me', SID_A2),
            ('GET', '/auth/me', SID_A),
            ('GET', '/auth/me', SID_B)])

    def test_duplicate_or_malformed_third_cookie_denied_before_request(self):
        for cookie in (SID_A, SID_B, '', 'connect.sid=bad'):
            with self.subTest(cookie=cookie), self.assertRaises(ExperienceError):
                self.verify(second=cookie)
            self.assertEqual(self.calls, [])

    def test_wrong_third_principal_denied_before_logout(self):
        self.sessions[SID_A2] = dict(BOB)
        with self.assertRaises(ExperienceError):
            self.verify()
        self.assertTrue(all(call[0] == 'GET' for call in self.calls))

    def test_successful_ack_without_logout_rejected(self):
        self.remove = []
        with self.assertRaises(ExperienceError):
            self.verify()

    def test_logout_that_revokes_other_browser_or_user_fails(self):
        for other in (SID_A, SID_B):
            with self.subTest(other=other):
                self.setUp()
                self.remove.append(other)
                with self.assertRaises(ExperienceError):
                    self.verify()

    def test_backend_error_is_not_logout_denial(self):
        self.after_logout_status = 500
        with self.assertRaises(ExperienceError):
            self.verify()

    def test_bad_acknowledgement_rejected(self):
        self.logout_body = {}
        with self.assertRaises(ExperienceError):
            self.verify()

    def test_native_role_change_detected_after_logout(self):
        real_request = self.request
        def request(method, path, *, cookie):
            response = real_request(method, path, cookie=cookie)
            if method == 'POST':
                self.sessions[SID_B]['permissions'] = 2
            return response
        self.request = request
        with self.assertRaises(ExperienceError):
            self.verify()
