"""Offline adversarial harness for actual Seerr browser-cookie native acceptance.

This does not run Seerr; the 3.5.2 native disposable runner needs
operator-provisioned separate user cookies for genuine authorization proof.
"""
import unittest

from je_seerr import ExperienceError
from real_seerr import (verify_native_household_cookies,
                        verify_native_household_request_rights)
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


class NativeHouseholdRequestRightsTests(unittest.TestCase):
    """Synthetic-only responses. Native real Seerr must still be tested."""
    def setUp(self):
        self.calls = []
        self.created_status = 2
        self.created_http = 201
        self.created_owner = ALICE['id']
        self.list_http = 200
        self.list_items = [{
            'id': 91, 'status': 2,
            'requestedBy': {'id': ALICE['id']}}]
        self.approve_http = 409

    def api(self, method, path, *, cookie=None, data=None, key=None, user=None):
        if key is not None or user is not None:
            raise AssertionError('Positive role test illegally delegated admin key')
        if cookie not in (SID_A, SID_B):
            raise AssertionError('Unknown native Seerr cookie')
        self.calls.append((method, path, cookie, data))
        if method == 'POST' and path == '/request' and cookie == SID_A:
            if data != {'mediaType': 'movie', 'mediaId': 680, 'is4k': False}:
                raise AssertionError('Unexpected synthetic fixture media')
            return self.created_http, {
                'id': 91, 'status': self.created_status,
                'requestedBy': {'id': self.created_owner}}, []
        if method == 'GET' and path == '/request?take=20' and cookie == SID_B:
            return self.list_http, {'results': self.list_items}, []
        if (method == 'POST' and path == '/request/91/approve' and
                cookie == SID_B and data is None):
            return self.approve_http, {}, []
        raise AssertionError('Unexpected native role endpoint or wrong cookie')

    def verify(self, **overrides):
        return verify_native_household_request_rights(
            request_fn=self.api, allowed=ALICE, denied=BOB,
            allowed_cookie=SID_A, denied_cookie=SID_B, **overrides)

    def test_exact_positive_cookie_only_create_autoapprove_and_manage_route(self):
        evidence = self.verify()
        self.assertEqual(evidence['request_id'], 91)
        self.assertTrue(evidence['auto_approved'])
        self.assertTrue(evidence['other_member_management_checked'])
        self.assertEqual(
            [(method, path, cookie) for method, path, cookie, _ in self.calls],
            [('POST', '/request', SID_A),
             ('GET', '/request?take=20', SID_B),
             ('POST', '/request/91/approve', SID_B)])

    def test_not_autoapproved_or_wrong_creator_fails_before_management(self):
        for status, creator in ((1, 17), (3, 17), (2, 18), (True, 17)):
            with self.subTest(status=status, creator=creator):
                self.calls.clear()
                self.created_status, self.created_owner = status, creator
                with self.assertRaisesRegex(ExperienceError, 'not auto-approved'):
                    self.verify()
                self.assertEqual(len(self.calls), 1)

    def test_creation_failure_does_not_continue(self):
        self.created_http = 403
        with self.assertRaises(ExperienceError):
            self.verify()
        self.assertEqual(len(self.calls), 1)

    def test_manager_cannot_see_other_household_member(self):
        for item in ([], [{'id': 91, 'requestedBy': {'id': 18}}],
                     [{'id': 99, 'requestedBy': {'id': 17}}]):
            with self.subTest(item=item):
                self.calls.clear()
                self.list_items = item
                with self.assertRaisesRegex(ExperienceError, 'cannot see'):
                    self.verify()
                self.assertEqual(len(self.calls), 2)

    def test_manage_endpoint_must_reject_duplicate_approval_as_conflict(self):
        for status in (200, 201, 401, 403, 404, 500):
            with self.subTest(status=status):
                self.calls.clear()
                self.approve_http = status
                with self.assertRaisesRegex(ExperienceError, 'unsafe'):
                    self.verify()
                self.assertEqual(len(self.calls), 3)

    def test_invalid_fixture_ids_refused_without_network(self):
        for overrides in (
            {'media_id': True}, {'media_id': 0}, {'media_id': -1},
            {'allowed': {'id': 18}}, {'denied': {'id': True}},
        ):
            self.calls.clear()
            args = dict(request_fn=self.api, allowed=ALICE, denied=BOB,
                        allowed_cookie=SID_A, denied_cookie=SID_B)
            args.update(overrides)
            with self.subTest(overrides=overrides), self.assertRaises(ExperienceError):
                verify_native_household_request_rights(**args)
            self.assertEqual(self.calls, [])


if __name__ == '__main__':
    unittest.main()
