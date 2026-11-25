"""Offline fail-closed fault injection for HA-owned Add Profile.

No real Jellyfin requests/accounts; native API calls are fully mocked and
all protected broker files live under a newly created private temp dir.
"""
import importlib.util
import io
from contextlib import redirect_stdout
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
        self.module.PROFILE_CREATE_AUDIT_FILE = base / 'jellyfin.profile-create-recovery.log'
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

    def test_pending_known_uid_reserves_last_capacity_slot(self):
        # 15 committed users + 1 native user whose private registry save
        # failed must occupy all 16 slots, so an unrelated new create cannot
        # strand the recoverable original behind the capacity check.
        for i in range(15):
            self.module.create_profile(f"User{i}", ALICE,
                                       chr(ord("D") + i) * 43)
        with patch.object(self.module, '_save_profiles',
                          side_effect=OSError('registry not committed')):
            with self.assertRaises(OSError):
                self.module.create_profile('Pending', BOB, OP1)
        self.assertEqual(len(self.module.list_profiles()), 15)
        self.assertEqual(self.native_posts(), 16)
        with self.assertRaisesRegex(ValueError, 'limit reached'):
            self.module.create_profile('Intruder', ALICE, OP2)
        self.assertEqual(self.native_posts(), 16)
        recovered = self.module.create_profile('Pending', BOB, OP1)
        self.assertEqual(recovered['name'], 'Pending')
        self.assertEqual(len(self.module.list_profiles()), 16)
        self.assertEqual(self.native_posts(), 16)

    def test_unknown_native_uid_reserves_slot_until_operator_recovery(self):
        for i in range(15):
            self.module.create_profile(f"User{i}", ALICE,
                                       chr(ord("D") + i) * 43)
        self.fail_after_post = True
        with self.assertRaisesRegex(ValueError, 'Lost native'):
            self.module.create_profile('Pending', BOB, OP1)
        self.assertEqual(self.native_posts(), 16)
        with self.assertRaisesRegex(ValueError, 'limit reached'):
            self.module.create_profile('Intruder', ALICE, OP2)
        self.assertEqual(self.native_posts(), 16)
        with self.assertRaisesRegex(ValueError, 'trusted recovery'):
            self.module.create_profile('Pending', BOB, OP1)

    def test_completed_journal_records_do_not_double_reserve_slots(self):
        for i in range(16):
            self.module.create_profile(f"User{i}", ALICE,
                                       chr(ord("D") + i) * 43)
        self.assertEqual(len(self.module.list_profiles()), 16)
        self.assertEqual(len(self.persisted_ops()), 16)
        with self.assertRaisesRegex(ValueError, 'limit reached'):
            self.module.create_profile('Next', BOB, OP1)
        existing = self.module.create_profile('User0', ALICE, "D" * 43)
        self.assertEqual(existing['name'], 'User0')
        self.assertEqual(self.native_posts(), 16)

    def test_operator_reconcile_unknown_uid_requires_exact_attested_identity(self):
        self.fail_after_post = True
        with self.assertRaises(ValueError):
            self.module.create_profile('Alice', ALICE, OP1)
        uid = next(iter(self.users))
        self.fail_after_post = False
        evidence = 'Manually verified Jellyfin create POST operation correlation'
        helper = self.module.reconcile_profile_create
        kwargs = {'confirmed_uid': uid, 'evidence': evidence}
        with self.assertRaisesRegex(ValueError, 'owner'):
            helper(OP1, BOB, uid, **kwargs)
        with self.assertRaisesRegex(ValueError, 'repeated UID'):
            helper(OP1, ALICE, uid, confirmed_uid='f' * 32,
                   evidence=evidence)
        with self.assertRaisesRegex(ValueError, 'repeated UID'):
            helper(OP1, ALICE, uid, confirmed_uid=uid, evidence='weak')
        summary = helper(OP1, ALICE, uid, **kwargs)
        self.assertTrue(summary['verified'])
        self.assertEqual(self.persisted_ops()[0]['id'], None)
        self.assertFalse(self.module.PROFILE_CREATE_AUDIT_FILE.exists())
        result = helper(OP1, ALICE, uid, **kwargs, apply=True)
        self.assertEqual(result['id'], uid)
        self.assertEqual(self.persisted_ops()[0]['id'], uid)
        audit = json.loads(self.module.PROFILE_CREATE_AUDIT_FILE.read_text().strip())
        self.assertEqual(audit['native_uid'], uid)
        self.assertEqual(audit['operation'], OP1)
        self.assertEqual(audit['creator'], ALICE)
        self.assertEqual(audit['event'], 'operator-approved-uid-binding')
        self.assertEqual(self.module.PROFILE_CREATE_AUDIT_FILE.stat().st_mode & 0o777,
                         0o600)
        with self.assertRaisesRegex(ValueError, 'already has'):
            helper(OP1, ALICE, uid, **kwargs, apply=True)
        recovered = self.module.create_profile('Alice', ALICE, OP1)
        self.assertEqual(recovered['id'], uid)
        self.assertEqual(self.native_posts(), 1)

    def test_operator_recovery_rejects_wrong_name_duplicate_and_admin(self):
        self.fail_after_post = True
        with self.assertRaises(ValueError):
            self.module.create_profile('Alice', ALICE, OP1)
        uid = next(iter(self.users))
        self.fail_after_post = False
        kwargs = {'confirmed_uid': uid,
                  'evidence': 'Independent Jellyfin creation log and exact UID confirmed',
                  'apply': True}
        self.rename = 'Different name'
        with self.assertRaisesRegex(ValueError, 'name mismatch'):
            self.module.reconcile_profile_create(OP1, ALICE, uid, **kwargs)
        self.rename = None
        self.admin = True
        with self.assertRaisesRegex(ValueError, 'non-admin'):
            self.module.reconcile_profile_create(OP1, ALICE, uid, **kwargs)
        self.admin = False
        self.users['2' * 32] = {
            'Id': '2' * 32, 'Name': 'Media Stack - Alice',
            'Policy': {'IsAdministrator': False, 'IsDisabled': False}}
        with self.assertRaisesRegex(ValueError, 'uniquely identified'):
            self.module.reconcile_profile_create(OP1, ALICE, uid, **kwargs)
        self.assertIsNone(self.persisted_ops()[0]['id'])
        self.assertFalse(self.module.PROFILE_CREATE_AUDIT_FILE.exists())

    def test_operator_recovery_audit_failure_cannot_bind_uid(self):
        self.fail_after_post = True
        with self.assertRaises(ValueError):
            self.module.create_profile('Alice', ALICE, OP1)
        self.fail_after_post = False
        uid = next(iter(self.users))
        audit = self.module.PROFILE_CREATE_AUDIT_FILE
        audit.symlink_to(self.module.PROFILES_FILE)
        with self.assertRaises(OSError):
            self.module.reconcile_profile_create(
                OP1, ALICE, uid, confirmed_uid=uid,
                evidence='Independent creation logs and UID verification', apply=True)
        self.assertIsNone(self.persisted_ops()[0]['id'])
        audit.unlink()
        with patch.object(self.module, '_recovery_audit',
                          side_effect=OSError('failed append fsync')):
            with self.assertRaises(OSError):
                self.module.reconcile_profile_create(
                    OP1, ALICE, uid, confirmed_uid=uid,
                    evidence='Independent creation logs and UID verification', apply=True)
        self.assertIsNone(self.persisted_ops()[0]['id'])

    def test_root_only_operator_cli_dry_run_and_explicit_apply(self):
        uid = '1' * 32
        summary = {'operation': OP1, 'created_by': ALICE,
                   'id': uid, 'verified': True}
        common = ['--operation', OP1, '--creator', ALICE,
                  '--native-uid', uid, '--confirm-native-uid', uid,
                  '--evidence', 'Independent Jellyfin creation event proof and UID']
        with (patch.object(self.module, 'reconcile_profile_create',
                           return_value=summary) as recovery,
              patch.object(self.module.os, 'geteuid', return_value=1001)):
            with self.assertRaisesRegex(ValueError, 'requires root'):
                self.module._operator_recovery_cli(common + ['--apply'])
            recovery.assert_not_called()
        with (patch.object(self.module, 'reconcile_profile_create',
                           return_value=summary) as recovery,
              patch.object(self.module.os, 'geteuid', return_value=0)):
            out = io.StringIO()
            with redirect_stdout(out):
                self.module._operator_recovery_cli(common)
            self.assertEqual(json.loads(out.getvalue())['status'],
                             'verified-only')
            self.assertFalse(recovery.call_args.kwargs['apply'])
            out = io.StringIO()
            with redirect_stdout(out):
                self.module._operator_recovery_cli(common + ['--apply'])
            self.assertEqual(json.loads(out.getvalue())['status'], 'bound')
            self.assertTrue(recovery.call_args.kwargs['apply'])
    def _new_uncertain_intent_without_native_side_effect(self, *, label='Alice',
                                                      owner=ALICE, operation=OP1):
        native = self.module._jellyfin_request

        def no_native_create(method, path, token=None, payload=None, **kwargs):
            if method == 'POST' and path == '/Users/New':
                raise OSError('synthetic process stopped before native POST')
            return native(method, path, token=token, payload=payload, **kwargs)

        with patch.object(self.module, '_jellyfin_request', side_effect=no_native_create):
            with self.assertRaisesRegex(OSError, 'before native POST'):
                self.module.create_profile(label, owner, operation)
        self.assertIsNone(self.persisted_ops()[-1]['id'])

    def test_no_effect_retirement_fences_stale_operation_and_releases_name(self):
        self._new_uncertain_intent_without_native_side_effect()
        self.assertEqual(self.native_posts(), 0)
        before = self.module.pending_profile_creates(ALICE)
        self.assertEqual(before, [
            {'operation': OP1, 'name': 'Alice', 'recoverable': False}])
        params = {
            'confirmed_operation': OP1,
            'evidence': 'Independent proof native create stopped before sending HTTP POST'
        }
        summary = self.module.retire_no_effect_profile_create(OP1, ALICE, **params)
        self.assertTrue(summary['verified_no_matching_name'])
        self.assertEqual(self.persisted_ops()[0]['state'], 'pending')
        self.assertFalse(self.module.PROFILE_CREATE_AUDIT_FILE.exists())
        summary = self.module.retire_no_effect_profile_create(
            OP1, ALICE, **params, apply=True)
        self.assertEqual(summary['operation'], OP1)
        row = self.persisted_ops()[0]
        self.assertEqual(row['state'], 'retired')
        self.assertEqual(row['id'], None)
        self.assertEqual(json.loads(self.module.PROFILE_CREATE_OPS_FILE.read_text())['version'], 2)
        self.assertEqual(self.module.pending_profile_creates(ALICE), [])
        audit = json.loads(self.module.PROFILE_CREATE_AUDIT_FILE.read_text().strip())
        self.assertEqual(audit['event'], 'operator-approved-no-effect-retirement')
        self.assertEqual(audit['operation'], OP1)
        self.assertEqual(audit['creator'], ALICE)
        self.assertEqual(self.module.PROFILE_CREATE_AUDIT_FILE.stat().st_mode & 0o777,
                         0o600)
        with self.assertRaisesRegex(ValueError, 'permanently retired'):
            self.module.create_profile('Alice', ALICE, OP1)
        with self.assertRaisesRegex(ValueError, 'permanently retired'):
            self.module.create_profile('Anything', BOB, OP1)
        with self.assertRaisesRegex(ValueError, 'already retired'):
            self.module.retire_no_effect_profile_create(
                OP1, ALICE, **params, apply=True)
        new = self.module.create_profile('Alice', BOB, OP2)
        self.assertEqual(new['id'], '0' * 31 + '1')
        self.assertNotEqual(new['key'], row['key'])
        self.assertEqual(self.native_posts(), 1)
        self.assertEqual(self.persisted_ops()[0]['state'], 'retired')
        self.assertEqual(self.persisted_ops()[1]['state'], 'pending')
        with self.assertRaisesRegex(ValueError, 'permanently retired'):
            self.module.create_profile('Alice', ALICE, OP1)

    def test_no_effect_retirement_releases_capacity_at_limit(self):
        for i in range(15):
            self.module.create_profile(f'User{i}', ALICE, chr(ord('D') + i) * 43)
        self._new_uncertain_intent_without_native_side_effect()
        with self.assertRaisesRegex(ValueError, 'limit reached'):
            self.module.create_profile('Extra', BOB, OP2)
        self.module.retire_no_effect_profile_create(
            OP1, ALICE, confirmed_operation=OP1,
            evidence='Independent request log shows no native POST was sent',
            apply=True)
        result = self.module.create_profile('Extra', BOB, OP2)
        self.assertEqual(result['name'], 'Extra')
        self.assertEqual(len(self.module.list_profiles()), 16)
        self.assertEqual(self.native_posts(), 16)
        with self.assertRaisesRegex(ValueError, 'permanently retired'):
            self.module.create_profile('Alice', ALICE, OP1)

    def test_no_effect_retirement_rejects_weak_proof_foreign_and_wrong_confirmation(self):
        self._new_uncertain_intent_without_native_side_effect()
        params = {
            'confirmed_operation': OP1,
            'evidence': 'Independent server logs prove that the POST did not run'
        }
        for owner, confirmation, evidence in [
            (BOB, OP1, params['evidence']),
            (ALICE, OP2, params['evidence']),
            (ALICE, OP1, 'name not found')
        ]:
            with self.subTest(owner=owner, confirmation=confirmation):
                with self.assertRaises(ValueError):
                    self.module.retire_no_effect_profile_create(
                        OP1, owner, confirmed_operation=confirmation,
                        evidence=evidence, apply=True)
        self.assertEqual(self.persisted_ops()[0]['state'], 'pending')
        self.assertEqual(self.module.pending_profile_creates(ALICE)[0]['operation'], OP1)
        self.assertFalse(self.module.PROFILE_CREATE_AUDIT_FILE.exists())

    def test_no_effect_retirement_refuses_known_native_identity_or_name(self):
        self.module.create_profile('Alice', ALICE, OP1)
        with self.assertRaisesRegex(ValueError, 'recorded native UID'):
            self.module.retire_no_effect_profile_create(
                OP1, ALICE, confirmed_operation=OP1, apply=True,
                evidence='Independent proof native user already has an identity')
        self._new_uncertain_intent_without_native_side_effect(
            label='Bob', owner=BOB, operation=OP2)
        uid = 'f' * 32
        self.users[uid] = {
            'Id': uid, 'Name': 'Media Stack - Bob',
            'Policy': {'IsAdministrator': False, 'IsDisabled': False}}
        with self.assertRaisesRegex(ValueError, 'still exists'):
            self.module.retire_no_effect_profile_create(
                OP2, BOB, confirmed_operation=OP2, apply=True,
                evidence='Independent request logs claim this was never sent')
        self.assertEqual(self.persisted_ops()[1]['state'], 'pending')
        self.assertFalse(self.module.PROFILE_CREATE_AUDIT_FILE.exists())

    def test_no_effect_retirement_audit_or_journal_failure_fails_closed(self):
        self._new_uncertain_intent_without_native_side_effect()
        params = {'confirmed_operation': OP1,
                  'evidence': 'Independent proof native client never sent create'}
        with patch.object(self.module, '_recovery_audit',
                          side_effect=OSError('audit persistence failure')):
            with self.assertRaisesRegex(OSError, 'audit persistence failure'):
                self.module.retire_no_effect_profile_create(
                    OP1, ALICE, **params, apply=True)
        self.assertEqual(self.persisted_ops()[0]['state'], 'pending')
        original = self.module._save_create_operations
        with patch.object(self.module, '_save_create_operations',
                          side_effect=OSError('journal persistence failure')):
            with self.assertRaisesRegex(OSError, 'journal persistence failure'):
                self.module.retire_no_effect_profile_create(
                    OP1, ALICE, **params, apply=True)
        self.assertEqual(self.persisted_ops()[0]['state'], 'pending')
        self.assertTrue(self.module.PROFILE_CREATE_AUDIT_FILE.exists())
        self.assertEqual(self.module.pending_profile_creates(ALICE)[0]['operation'], OP1)
        self.module.retire_no_effect_profile_create(OP1, ALICE, **params, apply=True)
        self.assertEqual(self.persisted_ops()[0]['state'], 'retired')
        self.assertEqual(self.module.pending_profile_creates(ALICE), [])

    def test_legacy_v1_create_journal_migrates_on_next_write(self):
        existing = self.module.create_profile('Alice', ALICE, OP1)
        path = self.module.PROFILE_CREATE_OPS_FILE
        raw = json.loads(path.read_text())
        self.assertEqual(raw['version'], 2)
        old = {'version': 1,
               'operations': [{k: v for k, v in record.items() if k != 'state'}
                              for record in raw['operations']]}
        path.write_text(json.dumps(old))
        self.assertEqual(self.module.create_profile('Alice', ALICE, OP1), existing)
        self.assertEqual(self.module._load_create_operations()[0]['state'], 'pending')
        self.module.create_profile('Bob', BOB, OP2)
        migrated = json.loads(path.read_text())
        self.assertEqual(migrated['version'], 2)
        self.assertTrue(all(row['state'] == 'pending' for row in migrated['operations']))
        self.assertEqual(self.native_posts(), 2)

    def test_malformed_retired_record_cannot_be_accepted(self):
        self._new_uncertain_intent_without_native_side_effect()
        p = self.module.PROFILE_CREATE_OPS_FILE
        raw = json.loads(p.read_text())
        raw['operations'][0]['state'] = 'retired'
        raw['operations'][0]['id'] = 'f' * 32
        p.write_text(json.dumps(raw))
        with self.assertRaisesRegex(ValueError, 'Invalid profile creation record'):
            self.module.create_profile('Bob', BOB, OP2)
        self.assertEqual(self.native_posts(), 0)

    def test_operator_retirement_cli_is_root_only_and_dry_run_by_default(self):
        uid = 'not exposed'
        params = ['--operation', OP1, '--confirm-operation', OP1,
                  '--creator', ALICE, '--evidence',
                  'Independent complete native request-log proof of no effect']
        response = {'operation': OP1, 'created_by': ALICE,
                    'name': 'Alice', 'verified_no_matching_name': True}
        with (patch.object(self.module.os, 'geteuid', return_value=1001),
              patch.object(self.module, 'retire_no_effect_profile_create',
                           return_value=response) as retire):
            with self.assertRaisesRegex(ValueError, 'requires root'):
                self.module._operator_retire_cli(params + ['--apply'])
            retire.assert_not_called()
        with (patch.object(self.module.os, 'geteuid', return_value=0),
              patch.object(self.module, 'retire_no_effect_profile_create',
                           return_value=response) as retire):
            out = io.StringIO()
            with redirect_stdout(out):
                self.module._operator_retire_cli(params)
            self.assertEqual(json.loads(out.getvalue())['status'], 'verified-only')
            self.assertFalse(retire.call_args.kwargs['apply'])
            out = io.StringIO()
            with redirect_stdout(out):
                self.module._operator_retire_cli(params + ['--apply'])
            self.assertEqual(json.loads(out.getvalue())['status'], 'retired')
            self.assertTrue(retire.call_args.kwargs['apply'])

    def test_pair_page_escapes_operation_and_label(self):
        page = self.module.pair_page('', create_token='csrfvalue',
                                      create_operation='op-token',
                                      create_label='Alice" onfocus="bad').decode()
        self.assertIn('name="operation" value="op-token"', page)
        self.assertIn('Alice&quot; onfocus=&quot;bad', page)
        self.assertNotIn('value="Alice" onfocus=', page)

if __name__ == '__main__':
    unittest.main()
