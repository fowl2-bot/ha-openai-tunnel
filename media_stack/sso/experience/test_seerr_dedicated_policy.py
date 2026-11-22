"""No real Seerr: deny unknown accounts and existing grants on dedicated use."""
import copy
import unittest
from je_seerr import ExperienceError
from seerr_dedicated_policy import validate_dedicated_household

ALICE = '11111111222233334444555555555555'
BOB = 'aaaaaaaa111122223333444444444444'
FOREIGN = 'ffffffff111122223333444444444444'


class FakeSeerr:
    def __init__(self):
        self.accounts = [
            {'id': 1, 'permissions': 2, 'jellyfinUserId': None},
            {'id': 17, 'permissions': 0, 'jellyfinUserId': ALICE},
            {'id': 18, 'permissions': 0, 'jellyfinUserId': BOB}]
        self.defaults = {'newPlexLogin': False, 'defaultPermissions': 0}
        self.calls = []

    def settings(self):
        self.calls.append('settings')
        return self.defaults

    def call(self, method, path):
        self.calls.append((method, path))
        if method != 'GET' or path != '/user?take=1000':
            raise AssertionError('Dedicated policy attempted Seerr write')
        return {'results': copy.deepcopy(self.accounts),
                'pageInfo': {'pages': 1, 'page': 1,
                             'results': len(self.accounts)}}


class DedicatedSeerrPolicyTests(unittest.TestCase):
    def verify(self, seerr, grants=()):
        return validate_dedicated_household(seerr, (ALICE, BOB), grants)

    def test_existing_owner_and_two_zero_rights_users_pass_readonly(self):
        s = FakeSeerr()
        self.assertEqual(self.verify(s)['managed'], 2)
        self.assertEqual(s.calls, ['settings', ('GET', '/user?take=1000')])

    def test_explicit_request_only_grant_accepts_one_user(self):
        s = FakeSeerr()
        s.accounts[1]['permissions'] = 32
        self.assertEqual(self.verify(s, (ALICE,))['approved_requests'], 1)
        s.accounts[1]['permissions'] = 8
        with self.assertRaises(ExperienceError):
            self.verify(s, (ALICE,))

    def test_rejects_unexpected_nonzero_privilege_and_owner_missing(self):
        for rights in (1, 2, 8, 32, 40, -1):
            s = FakeSeerr()
            s.accounts[2]['permissions'] = rights
            with self.subTest(rights=rights), self.assertRaisesRegex(
                    ExperienceError, 'permissions'):
                self.verify(s)
        s = FakeSeerr()
        s.accounts.pop(0)
        with self.assertRaises(ExperienceError):
            self.verify(s)

    def test_rejects_unmanaged_and_duplicate_linked_users(self):
        for foreign in (
            {'id': 19, 'permissions': 0, 'jellyfinUserId': FOREIGN},
            {'id': 19, 'permissions': 0, 'jellyfinUserId': ALICE},
            {'id': 19, 'permissions': 0, 'jellyfinUserId': None}):
            s = FakeSeerr()
            s.accounts.append(foreign)
            with self.subTest(foreign=foreign), self.assertRaises(ExperienceError):
                self.verify(s)

    def test_rejects_unowned_login_defaults_and_malformed_pagination(self):
        for change in (
            {'newPlexLogin': True, 'defaultPermissions': 0},
            {'newPlexLogin': False, 'defaultPermissions': 32}):
            s = FakeSeerr()
            s.defaults = change
            with self.subTest(change=change), self.assertRaisesRegex(
                    ExperienceError, 'login policy'):
                self.verify(s)
        class Partial(FakeSeerr):
            def call(self, method, path):
                result = super().call(method, path)
                result['pageInfo']['pages'] = 2
                return result
        with self.assertRaisesRegex(ExperienceError, 'partial'):
            self.verify(Partial())

    def test_rejects_mismatched_approved_grants_and_duplicates(self):
        s = FakeSeerr()
        for grants in ((FOREIGN,), (ALICE, ALICE)):
            with self.subTest(grants=grants), self.assertRaises(ExperienceError):
                self.verify(s, grants)

    def test_owner_admin_bootstrap_is_required(self):
        s = FakeSeerr()
        s.accounts[0]['permissions'] = 0
        with self.assertRaisesRegex(ExperienceError, 'owner'):
            self.verify(s)

    def test_missing_household_account_is_not_auto_created(self):
        s = FakeSeerr()
        s.accounts.pop()
        with self.assertRaisesRegex(ExperienceError, 'missing'):
            self.verify(s)
        self.assertFalse(any(isinstance(c, tuple) and c[0] != 'GET' for c in s.calls))


if __name__ == '__main__':
    unittest.main()
