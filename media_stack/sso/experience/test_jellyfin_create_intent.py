"""Offline fail-closed fault injection for HA-owned Add Profile.

No real Jellyfin requests/accounts; native API calls are fully mocked and
all protected broker files live under a newly created private temp dir.
"""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).parents[1] / 'jellyfin-login.py'
ALICE = 'trusted-ha-alice'
BOB = 'trusted-ha-bob'
OP1 = 'A' * 43
OP2 = 'B' * 43
OP3 = 'C' * 43


class AddProfileIntentTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('offline_ha_profile_broker', SOURCE)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.temp = tempfile.TemporaryDirectory(prefix='profile-creates-test-')
        base = Path(self.temp.name)
        base.chmod(0o700)
        self.module.PROFILES_FILE = base / 'jellyfin.profiles.json'
        self.module.PROFILE_CREATE_OPS_FILE = base / 'jellyfin.profile-creates.json'
        self.module._admin_token = lambda: 'fake-nonprod-admin-token-32-chars'
        self.users = {}
        self.calls = []
        self.rename = None
        self.fail_after_post = False
        self.disabled = False
        self.admin = False

        def mock_request(method, path, token=None, payload=None, **kwargs):
            self.calls.append((method, path))
            if method == 'GET' and path == '/Users':
                return list(self.users.values())
            if method == 'POST' and path == '/Users/New':
                uid = f'{len(self.users) + 1:032x}'
                self.users[uid] = {
                    'Id': uid, 'Name': payload['Name'],
                    'Policy': {'IsAdministrator': False, 'IsDisabled': False}}
                if self.fail_after_post:
                    raise ValueError('Lost native HTTP create response')
                return {'Id': uid}
            if method == 'GET' and path.startswith('/Users/'):
                uid = path.split('/')[-1]
                user = dict(self.users[uid])
                if self.rename is not None:
                    user['Name'] = self.rename
                user['Policy'] = {
                    'IsAdministrator': self.admin, 'IsDisabled': self.disabled}
                return user
            raise AssertionError(f'Unexpected native Jellyfin call {method} {path}')

        self.module._jellyfin_request = mock_request

    def tearDown(self):
        self.temp.cleanup()

    def native_posts(self):
        return sum(method == 'POST' and path == '/Users/New'
                   for method, path in self.calls)

    def persisted_ops(self):
        return json.loads(self.module.PROFILE_CREATE_OPS_FILE.read_text())['operations']

    def test_success_same_operation_replay_never_reissues_native_post(self):
        result = self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(result['id'], '0' * 31 + '1')
        self.assertEqual(result['name'], 'Alice')
        self.assertEqual(result['created_by'], ALICE)
        self.assertEqual(self.module.create_profile('Alice', ALICE, OP1), result)
        self.assertEqual(self.native_posts(), 1)
        self.assertEqual(self.module.list_profiles(), [result])
        self.assertEqual(len(self.persisted_ops()), 1)
        self.assertEqual(self.persisted_ops()[0]['id'], result['id'])

    def test_cross_owner_or_renamed_replay_denied(self):
        self.module.create_profile('Alice', ALICE, OP1)
        for creator, label in ((BOB, 'Alice'), (ALICE, 'Bob')):
            with self.subTest(creator=creator, label=label):
                with self.assertRaisesRegex(ValueError, 'different request'):
                    self.module.create_profile(label, creator, OP1)
        with self.assertRaisesRegex(ValueError, 'name already exists'):
            self.module.create_profile('Alice', BOB, OP2)
        self.assertEqual(self.native_posts(), 1)

    def test_lost_native_post_response_never_creates_duplicate_on_any_retry(self):
        self.fail_after_post = True
        with self.assertRaisesRegex(ValueError, 'Lost native'):
            self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(self.native_posts(), 1)
        self.assertIsNone(self.persisted_ops()[0]['id'])
        with self.assertRaisesRegex(ValueError, 'trusted recovery'):
            self.module.create_profile('Alice', ALICE, OP1)
        with self.assertRaisesRegex(ValueError, 'original operation'):
            self.module.create_profile('Alice', ALICE, OP2)
        self.assertEqual(self.native_posts(), 1)
        self.assertEqual(self.module.list_profiles(), [])

    def test_name_drift_after_native_create_never_commits_wrong_user(self):
        self.rename = 'Not the managed user'
        with self.assertRaisesRegex(ValueError, 'name changed'):
            self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(self.native_posts(), 1)
        self.assertEqual(self.module.list_profiles(), [])
        self.assertEqual(self.persisted_ops()[0]['id'], '0' * 31 + '1')
        with self.assertRaisesRegex(ValueError, 'name changed'):
            self.module.create_profile('Alice', ALICE, OP1)
        self.rename = None
        result = self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(result['id'], '0' * 31 + '1')
        self.assertEqual(self.native_posts(), 1)

    def test_fail_before_registry_save_recovers_exact_verified_native_user(self):
        save = self.module._save_profiles
        with patch.object(self.module, '_save_profiles',
                          side_effect=OSError('injected failure before rename')):
            with self.assertRaises(OSError):
                self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(len(self.users), 1)
        self.assertEqual(self.module.list_profiles(), [])
        self.assertEqual(self.module.create_profile('Alice', ALICE, OP1)['id'],
                         '0' * 31 + '1')
        self.assertEqual(self.native_posts(), 1)
        self.assertEqual(len(self.module.list_profiles()), 1)

    def test_ambiguous_registry_commit_after_directory_fsync_is_idempotent(self):
        save = self.module._save_profiles

        def committed_but_error(directory, profiles):
            save(directory, profiles)
            raise OSError('Directory sync returned ambiguous failure')

        with patch.object(self.module, '_save_profiles',
                          side_effect=committed_but_error):
            with self.assertRaises(OSError):
                self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(len(self.module.list_profiles()), 1)
        result = self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(self.module.list_profiles(), [result])
        self.assertEqual(self.native_posts(), 1)

    def test_create_uid_journal_save_failure_requires_trusted_recovery(self):
        save = self.module._save_create_operations
        calls = [0]

        def fail_second(directory, ops):
            calls[0] += 1
            if calls[0] == 2:
                raise OSError('UID intent write failed before replace')
            return save(directory, ops)

        with patch.object(self.module, '_save_create_operations',
                          side_effect=fail_second):
            with self.assertRaises(OSError):
                self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(self.native_posts(), 1)
        self.assertIsNone(self.persisted_ops()[0]['id'])
        with self.assertRaisesRegex(ValueError, 'trusted recovery'):
            self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(self.native_posts(), 1)

    def test_journal_prepare_failure_never_calls_native_create(self):
        with patch.object(self.module, '_save_create_operations',
                          side_effect=OSError('prepare write failed')):
            with self.assertRaises(OSError):
                self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(self.native_posts(), 0)

    def test_admin_and_disabled_policy_fail_closed_until_corrected(self):
        for field in ('disabled', 'admin'):
            with self.subTest(field=field):
                op, label = (OP1, 'Alice') if field == 'disabled' else (OP2, 'Bob')
                setattr(self, field, True)
                with self.assertRaisesRegex(ValueError, 'non-admin policy'):
                    self.module.create_profile(label, ALICE, op)
                self.assertEqual(len(self.module.list_profiles()), 0 if field == 'disabled' else 1)
                setattr(self, field, False)
                result = self.module.create_profile(label, ALICE, op)
                self.assertEqual(result['name'], label)
        self.assertEqual(self.native_posts(), 2)

    def test_registry_id_conflict_and_unmanaged_collision_never_adopt(self):
        self.module.create_profile('Alice', ALICE, OP1)
        with self.assertRaisesRegex(ValueError, 'name already exists'):
            self.module.create_profile('Alice', ALICE, OP2)
        self.users['0' * 31 + '2'] = {
            'Id': '0' * 31 + '2', 'Name': 'Media Stack - Bob',
            'Policy': {'IsDisabled': False, 'IsAdministrator': False}}
        with self.assertRaisesRegex(ValueError, 'unmanaged'):
            self.module.create_profile('Bob', BOB, OP2)
        self.assertEqual(self.native_posts(), 1)

    def test_invalid_operation_rejected_without_native_side_effect(self):
        for value in ('', 'tiny', '.', 'x\n' * 22,
                      123, '!' * 44, '<' * 44):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.module.create_profile('Alice', ALICE, value)
        self.assertEqual(self.native_posts(), 0)

    def test_private_create_journal_rejects_permission_symlink_and_hardlink(self):
        self.module.create_profile('Alice', ALICE, OP1)
        path = self.module.PROFILE_CREATE_OPS_FILE
        original = path.read_bytes()
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        path.chmod(0o644)
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            self.module.create_profile('Alice', ALICE, OP1)
        path.chmod(0o600)
        duplicate = path.with_name('additional-hardlink')
        import os
        os.link(path, duplicate)
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            self.module.create_profile('Alice', ALICE, OP1)
        duplicate.unlink()
        path.unlink()
        path.symlink_to(self.module.PROFILES_FILE)
        with self.assertRaises(OSError):
            self.module.create_profile('Alice', ALICE, OP1)
        path.unlink()
        path.write_bytes(original)
        path.chmod(0o600)
        self.assertEqual(self.module.create_profile('Alice', ALICE, OP1)['name'], 'Alice')
        self.assertEqual(self.native_posts(), 1)

    def test_private_journal_rejects_duplicate_claimed_identity(self):
        self.module.create_profile('Alice', ALICE, OP1)
        path = self.module.PROFILE_CREATE_OPS_FILE
        raw = json.loads(path.read_text())
        clone = dict(raw['operations'][0])
        clone['operation'] = OP2
        raw['operations'].append(clone)
        path.write_text(json.dumps(raw))
        with self.assertRaisesRegex(ValueError, 'Duplicate profile creation'):
            self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(self.native_posts(), 1)

    def test_operation_replay_never_accepts_changed_native_uid(self):
        original = self.module.create_profile('Alice', ALICE, OP1)
        self.users[original['id']]['Id'] = 'f' * 32
        with self.assertRaisesRegex(ValueError, 'non-admin policy'):
            self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(self.native_posts(), 1)

    def test_pending_uid_known_visible_only_to_creator_and_removed_on_recovery(self):
        with patch.object(self.module, '_save_profiles',
                          side_effect=OSError('registry not committed')):
            with self.assertRaises(OSError):
                self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(
            self.module.pending_profile_creates(ALICE), [
                {'operation': OP1, 'name': 'Alice', 'recoverable': True}])
        self.assertEqual(self.module.pending_profile_creates(BOB), [])
        self.assertNotIn('id', self.module.pending_profile_creates(ALICE)[0])
        self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(self.module.pending_profile_creates(ALICE), [])
        self.assertEqual(self.native_posts(), 1)

    def test_pending_unknown_uid_is_not_user_retryable(self):
        self.fail_after_post = True
        with self.assertRaises(ValueError):
            self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(
            self.module.pending_profile_creates(ALICE), [
                {'operation': OP1, 'name': 'Alice', 'recoverable': False}])
        page = self.module.pair_page(
            '', create_token='csrf', owner=ALICE, pending_creates=[
                {'operation': OP1, 'name': 'Alice', 'recoverable': False}]
        ).decode()
        self.assertIn('needs administrator recovery', page)
        self.assertNotIn('Resume profile: Alice', page)
        self.assertNotIn('name="operation" value="' + OP1 + '"', page)
        self.assertEqual(self.module.pending_profile_creates(BOB), [])

    def test_pair_page_escapes_operation_and_label(self):
        page = self.module.pair_page('', create_token='csrfvalue',
                                      create_operation='op-token',
                                      create_label='Alice" onfocus="bad').decode()
        self.assertIn('name="operation" value="op-token"', page)
        self.assertIn('Alice&quot; onfocus=&quot;bad', page)
        self.assertNotIn('value="Alice" onfocus=', page)

if __name__ == '__main__':
    unittest.main()
