"""No production Seerr or Jellyfin; all mutations happen in a strict mock."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from je_seerr import ExperienceError
from profile_seerr import managed_profiles, private_json, link_profiles, SeerrAPI

UID_A = '11111111222233334444555555555555'
UID_B = 'aaaaaaaa111122223333444444444444'


def fixture():
    return {'version': 1, 'profiles': [
        {'key': 'p-' + '1' * 24, 'name': 'Alice', 'id': UID_A, 'created_by': 'ha-alice'},
        {'key': 'p-' + '2' * 24, 'name': 'Bob', 'id': UID_B, 'created_by': 'ha-bob'},
    ]}


def jellyfin(uid):
    return {'Id': uid, 'Name': {'%s' % UID_A: 'Media Stack - Alice',
                              UID_B: 'Media Stack - Bob'}[uid],
            'Policy': {'IsAdministrator': False, 'IsDisabled': False}}


class FakeSeerr:
    def __init__(self, default=0, accounts=None):
        self.default = default
        self.accounts = dict(accounts or {})
        self.operations = []

    def call(self, method, path, data=None):
        self.operations.append((method, path))
        if path == '/settings/main' and method == 'GET':
            return {'defaultPermissions': self.default}
        if path == '/user?take=1000' and method == 'GET':
            return {'results': list(self.accounts.values()),
                    'pageInfo': {'results': len(self.accounts), 'pages': 1}}
        if path == '/user/import-from-jellyfin' and method == 'POST':
            imported = []
            for uid in data['jellyfinUserIds']:
                user = {'id': len(self.accounts) + 2, 'jellyfinUserId': uid,
                        'permissions': self.default}
                self.accounts[uid] = user
                imported.append(user)
            return imported
        raise AssertionError(f'Unexpected Seerr call: {method} {path}')


class ProfileSyncTests(unittest.TestCase):
    def test_managed_profile_schema_matches_stream_2_2(self):
        self.assertEqual(managed_profiles(fixture()),
                         [(UID_A, 'Media Stack - Alice'), (UID_B, 'Media Stack - Bob')])
        old = fixture()
        old['version'] = True  # bool is not a valid version
        with self.assertRaises(ExperienceError):
            managed_profiles(old)
        old = fixture()
        old['profiles'][1]['id'] = old['profiles'][0]['id']
        with self.assertRaises(ExperienceError):
            managed_profiles(old)
        old = fixture()
        old['profiles'][0]['name'] = 'Scripty<script>'
        with self.assertRaises(ExperienceError):
            managed_profiles(old)
        old = fixture()
        old['profiles'][0]['extra'] = 'ignored?'
        with self.assertRaises(ExperienceError):
            managed_profiles(old)

    def test_default_seerr_permission_32_refuses_even_dry_run(self):
        seerr = FakeSeerr(default=32)
        with self.assertRaisesRegex(ExperienceError, 'NONE'):
            link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr)
        self.assertFalse(any(method == 'POST' for method, _ in seerr.operations))

    def test_apply_requires_disposable_fixture_and_dry_run_is_read_only(self):
        seerr = FakeSeerr()
        result = link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr)
        self.assertEqual(result['awaiting_link'], 2)
        self.assertFalse(any(method == 'POST' for method, _ in seerr.operations))
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': ''}):
            with self.assertRaisesRegex(ExperienceError, 'disposable'):
                link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr, apply=True)
        self.assertEqual(seerr.accounts, {})

    def test_two_users_linked_with_none_then_idempotent_and_preserve_permissions(self):
        seerr = FakeSeerr()
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            first = link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr, apply=True)
            self.assertEqual(first['imported_with_no_permissions'], 2)
            self.assertTrue(all(u['permissions'] == 0 for u in seerr.accounts.values()))
            seerr.accounts[UID_A]['permissions'] = 32  # explicit human grant after import
            second = link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr, apply=True)
        self.assertEqual(second['imported_with_no_permissions'], 0)
        self.assertEqual(second['preexisting_nonzero_permissions'], 1)
        self.assertTrue(second['manual_review_required'])
        self.assertEqual(seerr.accounts[UID_A]['permissions'], 32)
        self.assertEqual(sum(method == 'POST' for method, _ in seerr.operations), 1)

    def test_default_permission_changes_during_import_fail_closed(self):
        seerr = FakeSeerr()
        original = seerr.call
        def raced(method, path, data=None):
            result = original(method, path, data)
            if method == 'POST':
                seerr.default = 32
            return result
        seerr.call = raced
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            with self.assertRaisesRegex(ExperienceError, 'changed during import'):
                link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr, apply=True)
        # Detection is not rollback: never promote this disposable helper.
        self.assertEqual(len(seerr.accounts), 2)

    def test_raced_privileged_import_cannot_launder_rights_on_retry(self):
        seerr = FakeSeerr()
        original = seerr.call
        def permissions_changed_before_post(method, path, data=None):
            if method == 'POST' and path == '/user/import-from-jellyfin':
                seerr.default = 32
            return original(method, path, data)
        seerr.call = permissions_changed_before_post
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            with self.assertRaisesRegex(ExperienceError, 'request permissions'):
                link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr, apply=True)
        # A failed POST is not a rollback. Any later read must surface the
        # unexpectedly privileged accounts for manual review, without writes.
        self.assertEqual(len(seerr.accounts), 2)
        self.assertTrue(all(v['permissions'] == 32 for v in seerr.accounts.values()))
        before = list(seerr.operations)
        review = link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr)
        self.assertEqual(review['linked'], 2)
        self.assertEqual(review['preexisting_nonzero_permissions'], 2)
        self.assertTrue(review['manual_review_required'])
        self.assertFalse(any(method == 'POST' for method, _ in seerr.operations[len(before):]))

    def test_duplicate_import_response_rejected(self):
        seerr = FakeSeerr()
        original = seerr.call
        def duplicated(method, path, data=None):
            result = original(method, path, data)
            if method == 'POST':
                return [result[0], result[0]]
            return result
        seerr.call = duplicated
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            with self.assertRaisesRegex(ExperienceError, 'unauthorized'):
                link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr, apply=True)

    def test_existing_seerr_identity_works_with_nonzero_default_without_writing(self):
        seerr = FakeSeerr(default=32, accounts={
            UID_A: {'id': 7, 'jellyfinUserId': UID_A, 'permissions': 32},
            UID_B: {'id': 8, 'jellyfinUserId': UID_B, 'permissions': 0},
        })
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            result = link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr, apply=True)
        self.assertEqual(result['linked'], 2)
        self.assertEqual(result['preexisting_nonzero_permissions'], 1)
        self.assertTrue(result['manual_review_required'])
        self.assertFalse(any(path == '/settings/main' for _, path in seerr.operations))
        self.assertFalse(any(method == 'POST' for method, _ in seerr.operations))

    def test_mismatched_jellyfin_identity_admin_or_disabled_prevents_all_imports(self):
        for bad_policy in ({'IsAdministrator': True, 'IsDisabled': False},
                           {'IsAdministrator': False, 'IsDisabled': True},
                           {'IsAdministrator': False}):
            seerr = FakeSeerr(default=0)
            def wrong(uid):
                value = jellyfin(uid)
                if uid == UID_B:
                    value['Policy'] = bad_policy
                return value
            with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
                with self.assertRaisesRegex(ExperienceError, 'policy'):
                    link_profiles(fixture(), jellyfin=wrong, seerr=seerr, apply=True)
            self.assertEqual(seerr.operations, [])

    def test_importer_rejects_unexpected_permission_or_duplicate_account(self):
        seerr = FakeSeerr(default=0)
        real_call = seerr.call
        def unexpectedly_grants(method, path, data=None):
            response = real_call(method, path, data)
            if method == 'POST':
                response[0]['permissions'] = 32
            return response
        seerr.call = unexpectedly_grants
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            with self.assertRaisesRegex(ExperienceError, 'unauthorized'):
                link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr, apply=True)

        duplicate = FakeSeerr(default=0)
        real_call = duplicate.call
        def duplicated(method, path, data=None):
            data = real_call(method, path, data)
            if path == '/user?take=1000':
                data['results'].extend([{'id': 98, 'jellyfinUserId': UID_A,
                                         'permissions': 0},
                                        {'id': 99, 'jellyfinUserId': UID_A,
                                         'permissions': 0}])
                data['pageInfo']['results'] = len(data['results'])
            return data
        duplicate.call = duplicated
        with self.assertRaisesRegex(ExperienceError, 'Duplicate Seerr'):
            link_profiles(fixture(), jellyfin=jellyfin, seerr=duplicate)

    def test_seerr_pagination_or_truncation_fails_closed_before_import(self):
        for page_info, sliced in [
            ({'results': 2, 'pages': 2}, []),
            ({'results': 2, 'pages': 1}, []),
            ({'results': True, 'pages': 1}, []),
            ({'results': 0, 'pages': True}, []),
            ({'results': 0}, []),
            ({'results': 1, 'pages': 0}, [{'id': 7, 'jellyfinUserId': UID_A, 'permissions': 0}]),
            ({'results': 0, 'pages': 0, 'page': 2}, []),
        ]:
            with self.subTest(page_info=page_info):
                seerr = FakeSeerr()
                real_call = seerr.call
                def partial(method, path, data=None):
                    response = real_call(method, path, data)
                    if path == '/user?take=1000':
                        response['pageInfo'] = page_info
                        response['results'] = sliced
                    return response
                seerr.call = partial
                with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
                    with self.assertRaisesRegex(ExperienceError, 'incomplete'):
                        link_profiles(fixture(), jellyfin=jellyfin, seerr=seerr, apply=True)
                self.assertFalse(any(method == 'POST' for method, _ in seerr.operations))

    def test_private_profile_file_requires_regular_owned_single_link_and_private_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'profiles.json'
            path.write_text(json.dumps(fixture()))
            path.chmod(0o600)
            self.assertEqual(private_json(path), fixture())
            path.chmod(0o644)
            with self.assertRaises(ExperienceError):
                private_json(path)
            path.chmod(0o600)
            hardlink = path.with_suffix('.hardlink')
            os.link(path, hardlink)
            with self.assertRaises(ExperienceError):
                private_json(path)
            hardlink.unlink()
            symlink = path.with_suffix('.symlink')
            symlink.symlink_to(path)
            with self.assertRaises(ExperienceError):
                private_json(symlink)
            parent = Path(directory)
            parent.chmod(0o755)
            with self.assertRaises(ExperienceError):
                private_json(path)
            parent.chmod(0o700)

    def test_private_profile_file_denies_symlinked_ancestor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            actual = root / 'actual'
            private = actual / 'internal'
            private.mkdir(parents=True)
            private.chmod(0o700)
            file = private / 'profiles.json'
            file.write_text(json.dumps(fixture()))
            file.chmod(0o600)
            self.assertEqual(private_json(file), fixture())
            alias = root / 'alias'
            alias.symlink_to(actual, target_is_directory=True)
            with self.assertRaisesRegex(ExperienceError, 'Unsafe managed profile directory'):
                private_json(alias / 'internal/profiles.json')

    def test_remote_seerr_urls_and_unknown_keys_refused(self):
        for url in ('https://127.0.0.1:5055', 'http://127.0.0.1:5055/more',
                    'http://192.168.1.10:5055', 'http://a:b@127.0.0.1:5055'):
            with self.assertRaises(ExperienceError):
                SeerrAPI(url, 'a' * 32)
        with self.assertRaises(ExperienceError):
            SeerrAPI('http://127.0.0.1:5055', 'unverified')


if __name__ == '__main__':
    unittest.main()
