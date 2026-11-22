"""Offline checks for a native fixture's pre-existing zero-rights Seerr gate.

The real integration runner must never write Seerr accounts, even under
MEDIA_EXPERIENCE_DISPOSABLE=1. These synthetic tests do not run native Seerr.
"""
import ast
import inspect
import textwrap
import unittest
from je_seerr import ExperienceError
from real_seerr import existing_zero_rights_profiles, main as real_native_main
from test_profile_seerr import fixture, jellyfin, UID_A, UID_B


class ReadOnlySeerr:
    def __init__(self, *, perms=(0, 0), default=0, allow_new=False):
        self.settings = {'defaultPermissions': default, 'newPlexLogin': allow_new}
        self.accounts = [
            {'id': 17, 'jellyfinUserId': UID_A, 'permissions': perms[0]},
            {'id': 18, 'jellyfinUserId': UID_B, 'permissions': perms[1]},
        ]
        self.operations = []
        self.override = None

    def call(self, method, path, data=None):
        self.operations.append((method, path))
        if method != 'GET' or data is not None:
            raise AssertionError('Native preprovision gate attempted Seerr mutation')
        if path == '/settings/main':
            return self.settings
        if path == '/user?take=1000':
            records = self.accounts if self.override is None else self.override
            return {'pageInfo': {'results': len(records), 'pages': 1}, 'results': records}
        raise AssertionError(f'Unexpected native Seerr call {method} {path}')


class NativePreprovisionSafetyTests(unittest.TestCase):
    def verify(self, seerr, *, allowed=UID_A, denied=UID_B, jf=jellyfin):
        return existing_zero_rights_profiles(
            fixture(), jellyfin=jf, seerr=seerr,
            allowed_id=allowed, denied_id=denied)

    def test_real_native_runner_never_creates_seerr_users_or_reenables_import(self):
        # Preserve source-backed ISSUE-21 safety. Seerr v3.5.2 POST /user
        # ignores req.body.permissions and reads mutable global defaults;
        # /user/import-from-jellyfin uses the same unsafe default.
        tree = ast.parse(textwrap.dedent(inspect.getsource(real_native_main)))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id == 'request':
                if len(node.args) < 2:
                    continue
                method, path = node.args[:2]
                if (isinstance(method, ast.Constant) and method.value == 'POST'
                        and isinstance(path, ast.Constant) and
                        path.value in ('/user', '/user/import-from-jellyfin')):
                    self.fail('Native Seerr runner writes accounts through non-atomic endpoint')
            if isinstance(node.func, ast.Name) and node.func.id == 'link_profiles':
                self.assertTrue(any(
                    word.arg == 'apply' and isinstance(word.value, ast.Constant)
                    and word.value.value is False
                    for word in node.keywords),
                    'Native Seerr runner must never call auto-import apply=True')

    def test_exact_two_users_preprovisioned_none_with_no_writes(self):
        seerr = ReadOnlySeerr()
        allowed, denied = self.verify(seerr)
        self.assertEqual((allowed['id'], denied['id']), (17, 18))
        self.assertEqual((allowed['permissions'], denied['permissions']), (0, 0))
        self.assertTrue(seerr.operations)
        self.assertFalse(any(method != 'GET' for method, _ in seerr.operations))

    def test_missing_one_or_both_always_refuses_pre_grant(self):
        for present in ([], [{'id': 17, 'jellyfinUserId': UID_A, 'permissions': 0}]):
            seerr = ReadOnlySeerr()
            seerr.override = present
            with self.subTest(present=len(present)):
                with self.assertRaisesRegex(ExperienceError, 'pre-provisioned'):
                    self.verify(seerr)
                self.assertFalse(any(method != 'GET' for method, _ in seerr.operations))

    def test_preexisting_grant_or_admin_bit_refuses(self):
        for perms in ((32, 0), (0, 32), (2, 0), (0, 2), (0, -1)):
            seerr = ReadOnlySeerr(perms=perms)
            with self.subTest(perms=perms), self.assertRaises(ExperienceError):
                self.verify(seerr)
            self.assertFalse(any(method != 'GET' for method, _ in seerr.operations))

    def test_unsafe_new_login_and_permissions_defaults_refused(self):
        for default, allow_new in ((32, False), (0, True), (32, True)):
            seerr = ReadOnlySeerr(default=default, allow_new=allow_new)
            with self.subTest(default=default, allow_new=allow_new):
                with self.assertRaisesRegex(ExperienceError, 'auto-login creation'):
                    self.verify(seerr)
                self.assertFalse(any(method != 'GET' for method, _ in seerr.operations))

    def test_replayed_missing_accounts_never_creates_any_users(self):
        seerr = ReadOnlySeerr()
        seerr.override = []
        for _ in range(3):
            with self.assertRaises(ExperienceError):
                self.verify(seerr)
        self.assertEqual(seerr.accounts[0]['permissions'], 0)
        self.assertFalse(any(method != 'GET' for method, _ in seerr.operations))

    def test_duplicate_id_or_wrong_jellyfin_or_profile_ownership_rejected(self):
        for records in (
            [{'id': 17, 'jellyfinUserId': UID_A, 'permissions': 0},
             {'id': 18, 'jellyfinUserId': UID_A, 'permissions': 0}],
            [{'id': 17, 'jellyfinUserId': UID_B, 'permissions': 0},
             {'id': 18, 'jellyfinUserId': UID_B, 'permissions': 0}],
        ):
            seerr = ReadOnlySeerr()
            seerr.override = records
            with self.assertRaises(ExperienceError):
                self.verify(seerr)
        with self.assertRaisesRegex(ExperienceError, 'Duplicate native'):
            self.verify(ReadOnlySeerr(), allowed=UID_A, denied=UID_A)
        def wrong_jellyfin(uid):
            value = jellyfin(uid)
            value['Name'] = 'Someone else'
            return value
        with self.assertRaisesRegex(ExperienceError, 'identity'):
            self.verify(ReadOnlySeerr(), jf=wrong_jellyfin)


if __name__ == '__main__':
    unittest.main()
