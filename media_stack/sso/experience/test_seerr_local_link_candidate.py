"""Unwired local-create+QuickConnect proof: no real native Seerr operations."""
import unittest

from je_seerr import ExperienceError
from seerr_local_link_candidate import propose_local_qc_link

A = '11111111222233334444555555555555'
B = 'aaaaaaaa111122223333444444444444'


class StubSeerr:
    def __init__(self):
        self.users = []
        self.operations = []
        self.new_login = False
        self.default = 0
        self.local_login = True
        self.fault = None
        self.cookie = 'connect.sid=synthetic-private-fixture-cookie'
        self.outstanding = None

    def settings(self):
        self.operations.append(('settings',))
        return {'newPlexLogin': self.new_login, 'defaultPermissions': self.default,
                'localLogin': self.local_login}

    def call(self, method, path, data=None):
        self.operations.append((method, path))
        if method != 'GET' or path != '/user?take=1000' or data is not None:
            raise AssertionError('Untrusted or mutating administrative endpoint')
        return {'results': [r.copy() for r in self.users],
                'pageInfo': {'results': len(self.users),
                             'pages': 1 if self.users else 0}}

    def create_local(self, email, name, password, *, permissions):
        self.operations.append(('create_local', email, name, permissions))
        if not email.endswith('@example.invalid') or permissions != 0 or len(password) < 32:
            raise AssertionError('Unsafe local-account creation request')
        record = {'id': 19, 'email': email, 'permissions': 0, 'jellyfinUserId': None}
        self.users.append(record)
        if self.fault == 'grant-on-create':
            record['permissions'] = 32
        return record.copy() if self.fault != 'reply-lied' else dict(record, permissions=32)

    def login_local(self, email, password):
        self.operations.append(('login_local', email))
        self.outstanding = email
        return self.cookie

    def whoami(self, cookie):
        self.operations.append(('whoami',))
        self._cookie(cookie)
        account = next((r for r in self.users if r['email'] == self.outstanding), None)
        if self.fault == 'foreign-session':
            return dict(account, id=20)
        return account.copy()

    def initiate(self):
        self.operations.append(('initiate',))
        return {'code': '123456', 'secret': 'a' * 32}

    def link_cookie(self, cookie, user_id, secret):
        self.operations.append(('link_cookie', user_id))
        self._cookie(cookie)
        if user_id != 19 or secret != 'a' * 32:
            raise AssertionError('Foreign account or challenge')
        account = next(r for r in self.users if r['id'] == user_id)
        account['jellyfinUserId'] = A
        if self.fault == 'link-foreign':
            account['jellyfinUserId'] = B
        if self.fault == 'link-granted':
            account['permissions'] = 32
        return True

    def logout(self, cookie):
        self.operations.append(('logout',))
        self._cookie(cookie)
        return self.fault != 'logout-failed'

    def _cookie(self, cookie):
        if cookie != self.cookie:
            raise AssertionError('Foreign local cookie')


def resolver(ha):
    return {'ha_id': ha, 'id': A, 'name': 'Media Stack - Alice'}


def jellyfin(uid):
    return {'Id': A, 'Name': 'Media Stack - Alice',
            'Policy': {'IsAdministrator': False, 'IsDisabled': False}}


class CandidatePreprovisionTests(unittest.TestCase):
    def provision(self, s, *, ha='ha-alice', owned=resolver, user=jellyfin,
                  authorize=lambda code, uid: True):
        return propose_local_qc_link(ha, resolve_ha=owned, jellyfin=user,
                                     seerr=s, authorize=authorize)

    def test_explicit_zero_create_then_owner_bound_link_and_logout(self):
        s = StubSeerr()
        result = self.provision(s)
        self.assertEqual((result['jellyfin_user_id'], result['seerr_user_id'],
                          result['permissions']), (A, 19, 0))
        self.assertEqual(s.users[0]['jellyfinUserId'], A)
        self.assertEqual(s.users[0]['permissions'], 0)
        self.assertEqual(sum(op[0] == 'create_local' for op in s.operations), 1)
        self.assertEqual(sum(op[0] == 'link_cookie' for op in s.operations), 1)
        self.assertEqual(sum(op[0] == 'logout' for op in s.operations), 1)
        self.assertFalse(any('/user/import' in str(op) for op in s.operations))

    def test_repeat_rejects_unowned_account_without_create_or_link(self):
        s = StubSeerr()
        self.provision(s)
        with self.assertRaisesRegex(ExperienceError, 'manual review'):
            self.provision(s)
        self.assertEqual(sum(op[0] == 'create_local' for op in s.operations), 1)

    def test_orphan_from_link_failure_cannot_be_adopted_on_retry(self):
        s = StubSeerr()
        with self.assertRaisesRegex(ExperienceError, 'refused'):
            self.provision(s, authorize=lambda code, uid: False)
        self.assertEqual(s.users[0]['permissions'], 0)
        self.assertEqual(s.users[0]['jellyfinUserId'], None)
        self.assertEqual(sum(op[0] == 'logout' for op in s.operations), 1)
        with self.assertRaisesRegex(ExperienceError, 'manual review'):
            self.provision(s)
        self.assertEqual(sum(op[0] == 'create_local' for op in s.operations), 1)

    def test_invalid_ha_or_jellyfin_principal_never_creates(self):
        for ha, owned, user in (
                ('ha-alice', lambda ha: dict(resolver(ha), ha_id='ha-bob'), jellyfin),
                ('ha-alice', resolver, lambda uid: dict(jellyfin(uid), Name='Other')),
                ('ha-alice', resolver, lambda uid: dict(jellyfin(uid),
                                                       Policy={'IsAdministrator': True,
                                                               'IsDisabled': False})),
                ('ha-bob\n', resolver, jellyfin)):
            s = StubSeerr()
            with self.subTest(ha=ha), self.assertRaises(ExperienceError):
                self.provision(s, ha=ha, owned=owned, user=user)
            self.assertFalse(any(op[0] == 'create_local' for op in s.operations))

    def test_default_rights_and_auto_create_policy_must_be_safe(self):
        for attr, value in (('new_login', True), ('default', 32), ('local_login', False)):
            s = StubSeerr()
            setattr(s, attr, value)
            with self.subTest(attr=attr), self.assertRaisesRegex(ExperienceError, 'Unsafe'):
                self.provision(s)
            self.assertFalse(any(op[0] == 'create_local' for op in s.operations))

    def test_overprivileged_create_detected_before_local_login(self):
        for fault in ('grant-on-create', 'reply-lied'):
            s = StubSeerr()
            s.fault = fault
            with self.subTest(fault=fault), self.assertRaises(ExperienceError):
                self.provision(s)
            self.assertFalse(any(op[0] == 'login_local' for op in s.operations))
            self.assertFalse(any(op[0] == 'link_cookie' for op in s.operations))

    def test_mismatched_link_and_privileged_link_refused_after_logout(self):
        for fault in ('link-foreign', 'link-granted', 'foreign-session'):
            s = StubSeerr()
            s.fault = fault
            with self.subTest(fault=fault), self.assertRaises(ExperienceError):
                self.provision(s)
            self.assertEqual(sum(op[0] == 'logout' for op in s.operations), 1)

    def test_logout_failure_blocks_acceptance(self):
        s = StubSeerr()
        s.fault = 'logout-failed'
        with self.assertRaisesRegex(ExperienceError, 'logout failed'):
            self.provision(s)
        self.assertEqual(s.users[0]['permissions'], 0)

    def test_prior_matching_ha_local_email_or_linked_jf_refuses(self):
        for seeded in ({'id': 4, 'email': 'safe@example.invalid',
                        'permissions': 0, 'jellyfinUserId': A},
                       {'id': 4, 'email': 'media-' + __import__('hashlib').sha256(
                            b'ha-alice').hexdigest()[:24] + '@example.invalid',
                        'permissions': 0, 'jellyfinUserId': None}):
            s = StubSeerr()
            s.users.append(seeded)
            with self.subTest(seeded=seeded), self.assertRaisesRegex(
                    ExperienceError, 'manual review'):
                self.provision(s)
            self.assertFalse(any(op[0] == 'create_local' for op in s.operations))


if __name__ == '__main__':
    unittest.main()
