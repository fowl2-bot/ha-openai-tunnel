"""Offline read-only household roster gate; no Seerr network or mutation."""
import copy
import unittest

from je_seerr import ExperienceError
from seerr_dedicated_policy import validate_dedicated_household
from seerr_household_policy import (
    ADMIN, MANAGE_USERS, REQUEST, AUTO_APPROVE, MANAGE_REQUESTS,
    HOUSEHOLD_PERMISSIONS, require_household_permissions, require_household_settings)

ALICE = '11111111222233334444555555555555'
BOB = 'aaaaaaaa111122223333444444444444'
FOREIGN = 'ffffffff111122223333444444444444'


class FakeSeerr:
    def __init__(self):
        self.accounts = [
            {'id': 1, 'permissions': ADMIN, 'jellyfinUserId': None},
            {'id': 17, 'permissions': HOUSEHOLD_PERMISSIONS, 'jellyfinUserId': ALICE},
            {'id': 18, 'permissions': HOUSEHOLD_PERMISSIONS, 'jellyfinUserId': BOB}]
        self.defaults = {'newPlexLogin': False, 'defaultPermissions': HOUSEHOLD_PERMISSIONS}
        self.calls = []

    def settings(self):
        self.calls.append('settings')
        return self.defaults

    def call(self, method, path):
        self.calls.append((method, path))
        if method != 'GET' or path != '/user?take=1000':
            raise AssertionError('Dedicated policy attempted Seerr write')
        return {'results': copy.deepcopy(self.accounts),
                'pageInfo': {'pages': 1, 'page': 1, 'results': len(self.accounts)}}


class DedicatedSeerrPolicyTests(unittest.TestCase):
    def verify(self, seerr):
        return validate_dedicated_household(seerr, (ALICE, BOB))

    def test_exact_request_autoapprove_manage_requests_mask_and_no_admin(self):
        mask = HOUSEHOLD_PERMISSIONS
        self.assertEqual(mask, 176)
        self.assertEqual(mask & REQUEST, REQUEST)
        self.assertEqual(mask & AUTO_APPROVE, AUTO_APPROVE)
        self.assertEqual(mask & MANAGE_REQUESTS, MANAGE_REQUESTS)
        self.assertEqual(mask & ADMIN, 0)
        self.assertEqual(mask & MANAGE_USERS, 0)
        self.assertEqual(require_household_permissions(mask), mask)

    def test_owner_plus_two_known_household_members_readonly(self):
        s = FakeSeerr()
        result = self.verify(s)
        self.assertEqual((result['managed'], result['household_permissions']), (2, 176))
        self.assertEqual(s.calls, ['settings', ('GET', '/user?take=1000')])

    def test_missing_any_grant_or_unauthorized_extra_bits_denied(self):
        for rights in (0, REQUEST, MANAGE_REQUESTS, AUTO_APPROVE,
                       REQUEST | AUTO_APPROVE, REQUEST | MANAGE_REQUESTS,
                       HOUSEHOLD_PERMISSIONS | MANAGE_USERS,
                       HOUSEHOLD_PERMISSIONS | ADMIN,
                       HOUSEHOLD_PERMISSIONS | 4, -1, True):
            s = FakeSeerr()
            s.accounts[1]['permissions'] = rights
            with self.subTest(rights=rights), self.assertRaises(ExperienceError):
                self.verify(s)

    def test_unknown_unlinked_and_duplicate_accounts_denied(self):
        for foreign in (
            {'id': 19, 'permissions': HOUSEHOLD_PERMISSIONS, 'jellyfinUserId': FOREIGN},
            {'id': 19, 'permissions': HOUSEHOLD_PERMISSIONS, 'jellyfinUserId': ALICE},
            {'id': 19, 'permissions': 0, 'jellyfinUserId': None}):
            s = FakeSeerr()
            s.accounts.append(foreign)
            with self.subTest(foreign=foreign), self.assertRaises(ExperienceError):
                self.verify(s)

    def test_owner_bootstrap_required(self):
        for permission in (0, MANAGE_USERS, REQUEST):
            s = FakeSeerr()
            s.accounts[0]['permissions'] = permission
            with self.subTest(permission=permission), self.assertRaisesRegex(
                    ExperienceError, 'owner'):
                self.verify(s)

    def test_new_account_auto_enrollment_and_wrong_default_denied(self):
        for settings in (
            {'newPlexLogin': True, 'defaultPermissions': HOUSEHOLD_PERMISSIONS},
            {'newPlexLogin': False, 'defaultPermissions': 0},
            {'newPlexLogin': False, 'defaultPermissions': REQUEST},
            {'newPlexLogin': False, 'defaultPermissions': HOUSEHOLD_PERMISSIONS | ADMIN}):
            s = FakeSeerr()
            s.defaults = settings
            with self.subTest(settings=settings), self.assertRaises(ExperienceError):
                self.verify(s)
        self.assertEqual(require_household_settings(FakeSeerr().defaults)
                         ['defaultPermissions'], HOUSEHOLD_PERMISSIONS)

    def test_incomplete_pagination_or_missing_user_rejected(self):
        class Partial(FakeSeerr):
            def call(self, method, path):
                response = super().call(method, path)
                response['pageInfo']['pages'] = 2
                return response
        with self.assertRaisesRegex(ExperienceError, 'partial'):
            self.verify(Partial())
        s = FakeSeerr()
        s.accounts.pop()
        with self.assertRaisesRegex(ExperienceError, 'missing'):
            self.verify(s)

    def test_duplicate_household_id_and_foreign_approved_role_denied(self):
        s = FakeSeerr()
        with self.assertRaises(ExperienceError):
            validate_dedicated_household(s, (ALICE, ALICE))
        with self.assertRaises(ExperienceError):
            validate_dedicated_household(s, (ALICE, FOREIGN))
        self.assertFalse(any(isinstance(op, tuple) and op[0] != 'GET'
                             for op in s.calls))


if __name__ == '__main__':
    unittest.main()
