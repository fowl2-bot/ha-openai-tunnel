"""Offline checks for trusted household Seerr account pre-enrolment.

The real integration runner must never write Seerr accounts, even under
MEDIA_EXPERIENCE_DISPOSABLE=1. These synthetic tests do not run native Seerr.
"""
import ast
import inspect
import os
from pathlib import Path
import tempfile
import textwrap
from unittest.mock import patch
import unittest
from je_seerr import ExperienceError
from real_seerr import (existing_household_profiles, main as real_native_main,
                        require_native_csrf_enabled)
from seerr_household_policy import HOUSEHOLD_PERMISSIONS
from test_profile_seerr import fixture, jellyfin, UID_A, UID_B


class ReadOnlySeerr:
    def __init__(self, *, perms=(HOUSEHOLD_PERMISSIONS, HOUSEHOLD_PERMISSIONS), default=HOUSEHOLD_PERMISSIONS, allow_new=False):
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
        return existing_household_profiles(
            fixture(), jellyfin=jf, seerr=seerr,
            allowed_id=allowed, denied_id=denied)

    def test_native_csrf_setting_must_be_explicit_true(self):
        for setting in ({'csrfProtection': False}, {'csrfProtection': 1},
                        {'csrfProtection': 'true'}, {'csrfProtection': None},
                        {}, [], None):
            calls = []
            def api(method, path, *, key=None):
                calls.append((method, path, key))
                return 200, setting, []
            with self.subTest(setting=setting), self.assertRaisesRegex(
                    ExperienceError, 'CSRF is disabled'):
                require_native_csrf_enabled(api, 'synthetic-disposable-key')
            self.assertEqual(calls, [('GET', '/settings/network',
                                      'synthetic-disposable-key')])

    def test_native_csrf_setting_true_passes_read_only(self):
        def api(method, path, *, key=None):
            self.assertEqual((method, path, key), (
                'GET', '/settings/network', 'synthetic-disposable-key'))
            return 200, {'csrfProtection': True}, []
        self.assertTrue(require_native_csrf_enabled(
            api, 'synthetic-disposable-key'))

    def test_native_csrf_network_get_requires_administrator_access(self):
        def api(method, path, *, key=None):
            return 403, {}, []
        with self.assertRaisesRegex(ExperienceError, 'network configuration'):
            require_native_csrf_enabled(api, 'synthetic-disposable-key')

    def test_native_runner_requires_csrf_gate_before_user_cookie_mutations(self):
        source = inspect.getsource(real_native_main)
        self.assertIn('require_native_csrf_enabled(', source)
        self.assertLess(source.index('require_native_csrf_enabled('),
                        source.index('verify_native_household_cookies('))
        self.assertLess(source.index('require_native_csrf_enabled('),
                        source.index('verify_native_pending_management('))

    def test_every_native_state_change_includes_csrf_and_admin_cookie(self):
        # Audits the ENTIRE main() AST, not a cherry-picked list of calls.
        # The real Seerr 3.5.2 CSRF middleware is enabled on acceptance.
        # Auth startup uses startup_csrf; authenticated admin mutations
        # additionally carry the actual admin connect.sid plus its XSRF pair.
        tree = ast.parse(textwrap.dedent(inspect.getsource(real_native_main)))
        mutations = []
        admin_mutations = []
        for call in ast.walk(tree):
            if (not isinstance(call, ast.Call) or
                    not isinstance(call.func, ast.Name) or
                    call.func.id != 'request' or len(call.args) < 2 or
                    not isinstance(call.args[0], ast.Constant) or
                    call.args[0].value not in ('POST', 'PUT', 'PATCH', 'DELETE')):
                continue
            kwargs = {word.arg: word.value for word in call.keywords}
            mutations.append(call.lineno)
            self.assertIn('csrf', kwargs,
                          f'Native Seerr mutation line {call.lineno} omits XSRF pair')
            if 'key' in kwargs:
                admin_mutations.append(call.lineno)
                self.assertIn('cookie', kwargs,
                              f'Admin mutation line {call.lineno} omits cookie')
                self.assertIsInstance(kwargs['cookie'], ast.Name)
                self.assertEqual(kwargs['cookie'].id, 'cookie')
                self.assertIsInstance(kwargs['csrf'], ast.Name)
                self.assertEqual(kwargs['csrf'].id, 'admin_csrf')
        self.assertGreaterEqual(len(mutations), 7)
        self.assertGreaterEqual(len(admin_mutations), 6)

    def test_real_native_runner_never_creates_seerr_users_or_reenables_import(self):
        # Unknown Jellyfin users must never automatically receive household
        # MANAGE_REQUESTS. The native test runner may not import or create.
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

    def test_native_browser_authorization_uses_actual_user_cookies_not_api_key(self):
        source = inspect.getsource(real_native_main)
        # Operator-supplied distinct user sessions are mandatory even
        # before the disposable native runner first contacts Seerr.
        self.assertIn("private_secret(root / 'ci-allowed-seerr-cookie')", source)
        self.assertIn("private_secret(root / 'ci-denied-seerr-cookie')", source)
        self.assertIn("private_secret(root / 'ci-allowed-second-seerr-cookie')", source)
        self.assertLess(source.index("private_secret(root / 'ci-allowed-second-seerr-cookie')"),
                        source.index("request('GET', '/settings/public')"))
        self.assertLess(source.index("require_native_csrf_enabled("),
                        source.index("verify_native_logout_isolation("))
        self.assertIn('verify_native_csrf_http(', source)
        self.assertIn('csrf_pairs = {', source)
        self.assertIn('native_csrf_pair(allowed_cookie,', source)
        self.assertIn('native_csrf_pair(denied_cookie,', source)
        self.assertLess(source.index('verify_native_csrf_http('),
                        source.index('verify_native_household_cookies('))
        self.assertIn('csrf=csrf_pairs[cookie]', source)
        self.assertIn('request_fn=browser_request', source)
        self.assertIn('verify_native_household_cookies(', source)
        self.assertIn('verify_native_household_request_rights(', source)
        self.assertIn('verify_native_pending_management(', source)
        self.assertLess(source.index('verify_native_household_request_rights('),
                        source.index('verify_native_pending_management('))
        self.assertLess(source.index('verify_native_pending_management('),
                        source.index("data={'permissions': 0}"))
        self.assertLess(source.index('verify_native_household_cookies('),
                        source.index('verify_native_household_request_rights('))
        self.assertLess(source.index('verify_native_household_request_rights('),
                        source.index("data={'permissions': 0}"))
        browser_verify = ast.parse(textwrap.dedent(inspect.getsource(
            __import__('real_seerr').verify_native_household_cookies)))
        browser_calls = [
            node for node in ast.walk(browser_verify)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == 'request_fn'
        ]
        self.assertEqual(len(browser_calls), 4)
        for call in browser_calls:
            keyword_args = {word.arg for word in call.keywords}
            self.assertIn('cookie', keyword_args)
            self.assertNotIn('key', keyword_args)
            self.assertNotIn('user', keyword_args)

    def test_missing_native_browser_cookies_refuses_before_network(self):
        with tempfile.TemporaryDirectory(prefix='native-seerr-private-') as directory:
            root = Path(directory)
            for key in ('ci-admin-password', 'ci-allowed-token', 'ci-denied-token'):
                file = root / key
                file.write_text('fixture-private-secret-never-sent')
                file.chmod(0o600)
            with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
                with patch('real_seerr.request') as network:
                    with self.assertRaisesRegex(ExperienceError, 'Unable to open private secret'):
                        real_native_main(root)
                    network.assert_not_called()

    def test_two_trusted_household_members_with_no_writes(self):
        seerr = ReadOnlySeerr()
        allowed, denied = self.verify(seerr)
        self.assertEqual((allowed['id'], denied['id']), (17, 18))
        self.assertEqual((allowed['permissions'], denied['permissions']), (176, 176))
        self.assertTrue(seerr.operations)
        self.assertFalse(any(method != 'GET' for method, _ in seerr.operations))

    def test_missing_one_or_both_always_refuses_pre_grant(self):
        for present in ([], [{'id': 17, 'jellyfinUserId': UID_A, 'permissions': HOUSEHOLD_PERMISSIONS}]):
            seerr = ReadOnlySeerr()
            seerr.override = present
            with self.subTest(present=len(present)):
                with self.assertRaisesRegex(ExperienceError, 'pre-provisioned'):
                    self.verify(seerr)
                self.assertFalse(any(method != 'GET' for method, _ in seerr.operations))

    def test_incorrect_household_role_or_admin_bit_refuses(self):
        for perms in ((32, 176), (176, 32), (178, 176), (176, 184), (176, -1)):
            seerr = ReadOnlySeerr(perms=perms)
            with self.subTest(perms=perms), self.assertRaises(ExperienceError):
                self.verify(seerr)
            self.assertFalse(any(method != 'GET' for method, _ in seerr.operations))

    def test_unsafe_new_login_and_permissions_defaults_refused(self):
        for default, allow_new in ((32, False), (176, True), (32, True)):
            seerr = ReadOnlySeerr(default=default, allow_new=allow_new)
            with self.subTest(default=default, allow_new=allow_new):
                with self.assertRaisesRegex(ExperienceError, 'onboarding/default'):
                    self.verify(seerr)
                self.assertFalse(any(method != 'GET' for method, _ in seerr.operations))

    def test_replayed_missing_accounts_never_creates_any_users(self):
        seerr = ReadOnlySeerr()
        seerr.override = []
        for _ in range(3):
            with self.assertRaises(ExperienceError):
                self.verify(seerr)
        self.assertEqual(seerr.accounts[0]['permissions'], HOUSEHOLD_PERMISSIONS)
        self.assertFalse(any(method != 'GET' for method, _ in seerr.operations))

    def test_duplicate_id_or_wrong_jellyfin_or_profile_ownership_rejected(self):
        for records in (
            [{'id': 17, 'jellyfinUserId': UID_A, 'permissions': HOUSEHOLD_PERMISSIONS},
             {'id': 18, 'jellyfinUserId': UID_A, 'permissions': HOUSEHOLD_PERMISSIONS}],
            [{'id': 17, 'jellyfinUserId': UID_B, 'permissions': HOUSEHOLD_PERMISSIONS},
             {'id': 18, 'jellyfinUserId': UID_B, 'permissions': HOUSEHOLD_PERMISSIONS}],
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
