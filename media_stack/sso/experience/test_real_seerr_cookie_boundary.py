"""Offline adversarial harness for actual Seerr browser-cookie native acceptance.

This does not run Seerr; the 3.5.2 native disposable runner needs
operator-provisioned separate user cookies for genuine authorization proof.
"""
import unittest

from je_seerr import ExperienceError
from real_seerr import verify_native_household_cookies
from seerr_household_policy import HOUSEHOLD_PERMISSIONS


A = '11111111222233334444555555555555'
B = 'aaaaaaaa111122223333444444444444'
ALICE = {'id': 17, 'permissions': HOUSEHOLD_PERMISSIONS, 'jellyfinUserId': A}
BOB = {'id': 18, 'permissions': HOUSEHOLD_PERMISSIONS, 'jellyfinUserId': B}
SID_A = 'connect.sid=actual-isolated-alice-seerr-cookie'
SID_B = 'connect.sid=actual-isolated-bob-seerr-cookie'


class SyntheticCookieAPI:
    def __init__(self):
        self.users = {SID_A: dict(ALICE), SID_B: dict(BOB)}
        self.calls = []
        self.settings_status = 403
        self.settings_get_status = 403
        self.users_status = 403

    def __call__(self, method, path, *, cookie=None, data=None, key=None, user=None):
        if key is not None or user is not None or cookie not in (SID_A, SID_B):
            raise AssertionError('Browser check used global key, X-Api-User or unknown cookie')
        self.calls.append((method, path, cookie))
        if method == 'GET' and path == '/auth/me':
            return (200, self.users[cookie], [])
        if method == 'GET' and path == '/settings/main':
            return (self.settings_get_status, {}, [])
        if method == 'POST' and path == '/settings/main':
            return (self.settings_status, {}, [])
        if method == 'PUT' and path.startswith('/user/'):
            return (self.users_status, {}, [])
        raise AssertionError('Unreviewed native browser endpoint')


class RealSeerrCookieBoundaryTests(unittest.TestCase):
    def verify(self, api=None, *, a=SID_A, b=SID_B):
        api = api or SyntheticCookieAPI()
        return verify_native_household_cookies(
            request_fn=api, allowed=ALICE, denied=BOB,
            allowed_cookie=a, denied_cookie=b)

    def test_two_distinct_genuine_user_cookies_no_admin_key_or_user_override(self):
        api = SyntheticCookieAPI()
        self.assertTrue(self.verify(api))
        self.assertEqual(len(api.calls), 8)
        self.assertEqual([call for call in api.calls if call[1] == '/auth/me'],
                         [('GET', '/auth/me', SID_A), ('GET', '/auth/me', SID_B)])

    def test_missing_shared_or_bad_cookie_refused_before_any_request(self):
        for a, b in (('', SID_B), (SID_A, ''), (SID_A, SID_A),
                     ('connect.sid=bad; X-Api-User=1', SID_B),
                     ('connect.sid=short', SID_B), (SID_A, SID_B + '\r\nAdmin: 1')):
            api = SyntheticCookieAPI()
            with self.subTest(a=a, b=b), self.assertRaises(ExperienceError):
                self.verify(api, a=a, b=b)
            self.assertEqual(api.calls, [])

    def test_cross_user_cookie_or_stale_jellyfin_link_fails_closed(self):
        api = SyntheticCookieAPI()
        api.users[SID_A] = dict(BOB)
        with self.assertRaisesRegex(ExperienceError, 'principal'):
            self.verify(api)
        self.assertEqual(api.calls, [('GET', '/auth/me', SID_A)])
        api = SyntheticCookieAPI()
        api.users[SID_A]['jellyfinUserId'] = B
        with self.assertRaisesRegex(ExperienceError, 'principal'):
            self.verify(api)

    def test_household_cookies_must_have_exact_role_and_no_admin(self):
        for role in (0, 32, 16, 128, 176 | 2, 176 | 8, 176 | 4, -1, True):
            api = SyntheticCookieAPI()
            api.users[SID_A]['permissions'] = role
            with self.subTest(role=role), self.assertRaises(ExperienceError):
                self.verify(api)

    def test_admin_only_settings_get_deny_is_not_dependent_on_csrf(self):
        api = SyntheticCookieAPI()
        api.settings_get_status = 200
        with self.assertRaisesRegex(ExperienceError, 'read Seerr admin settings'):
            self.verify(api)

    def test_settings_and_user_admin_must_deny_native_user_cookies(self):
        for setting_status, user_status in ((200, 403), (403, 200),
                                            (204, 403), (403, 302), (500, 403)):
            api = SyntheticCookieAPI()
            api.settings_status = setting_status
            api.users_status = user_status
            with self.subTest(setting_status=setting_status,
                              user_status=user_status), self.assertRaises(ExperienceError):
                self.verify(api)

    def test_rejected_native_denial_responses_do_not_expose_secrets(self):
        api = SyntheticCookieAPI()
        api.users[SID_B]['permissions'] = 2
        with self.assertRaises(ExperienceError):
            self.verify(api)
        self.assertEqual(len([c for c in api.calls if c[1] == '/settings/main']), 2)


if __name__ == '__main__':
    unittest.main()
