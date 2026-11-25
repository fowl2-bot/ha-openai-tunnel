"""Isolated real HTTP broker + fake Jellyfin API contract/security tests.

No HAOS installation, networked Jellyfin server, or account changes.
The disposable Docker smoke separately exercises the real Jellyfin 12 server.
"""
import http.client
from http.server import ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

BROKER_FILE = Path(__file__).resolve().parent / 'sso/jellyfin-login.py'
SPEC = importlib.util.spec_from_file_location('jellyfin_profile_broker', BROKER_FILE)
BROKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BROKER)
SHARED = '152ee2b4-29f9-4785-a922-1898d1a7cbe7'
ADMIN = '302ee2b4-29f9-4785-a922-1898d1a7cbe7'


class JellyfinStub:
    def __init__(self):
        self.users = {
            SHARED: {'Id': SHARED, 'Name': 'Media Stack Viewer',
                     'Policy': {'IsAdministrator': False, 'IsDisabled': False}},
            ADMIN: {'Id': ADMIN, 'Name': 'admin',
                    'Policy': {'IsAdministrator': True, 'IsDisabled': False}},
        }
        self.created = []
        self.codes = {}
        self.next_id = 10

    def request(self, method, path, token=None, payload=None, expected=200):
        assert token == 'test-admin-session'
        if method == 'GET' and path == '/Users':
            return list(self.users.values())
        if method == 'GET' and path.startswith('/Users/'):
            return self.users[path.removeprefix('/Users/')]
        if method == 'POST' and path == '/Users/New':
            assert len(payload['Password']) >= 32
            self.next_id += 1
            uid = f'{self.next_id:032x}'
            user = {'Id': uid, 'Name': payload['Name'],
                    'Policy': {'IsAdministrator': False, 'IsDisabled': False}}
            self.users[uid] = user
            self.created.append(user)
            return user
        if method == 'POST' and path.startswith('/QuickConnect/Authorize?'):
            from urllib.parse import parse_qs, urlsplit
            query = parse_qs(urlsplit(path).query)
            uid, code = query['userId'][0], query['code'][0]
            assert uid in self.users
            self.codes[code] = uid
            return True
        raise AssertionError(f'Unexpected Jellyfin request {method} {path}')


class MediaFixtureTests(unittest.TestCase):
    def test_original_avi_fixture_has_two_indexed_uncompressed_frames(self):
        import struct
        spec = importlib.util.spec_from_file_location(
            'media_fixture', BROKER_FILE.with_name('create-fixture.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        content = module.avi_fixture()
        self.assertEqual(content[:4], b'RIFF')
        self.assertEqual(struct.unpack_from('<I', content, 4)[0], len(content) - 8)
        self.assertEqual(content[8:12], b'AVI ')
        self.assertIn(b'vidsDIB ', content)
        self.assertEqual(content.count(b'00db'), 4)  # 2 frame chunks + 2 indexes
        self.assertIn(b'idx1', content)


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        directory = Path(self.temp.name)
        self.file = directory / 'jellyfin.profiles.json'
        self.create_ops_file = directory / 'jellyfin.profile-creates.json'
        self.create_audit_file = directory / 'jellyfin.profile-create-recovery.log'
        self.viewer = directory / 'jellyfin.viewer-id'
        self.password = directory / 'admin-password'
        self.viewer.write_text(SHARED + '\n', encoding='ascii')
        self.viewer.chmod(0o600)
        self.password.write_text('test-password-not-the-real-one', encoding='ascii')
        self.password.chmod(0o600)
        self.jellyfin = JellyfinStub()
        self.patchers = [
            patch.object(BROKER, 'PROFILES_FILE', self.file),
            patch.object(BROKER, 'PROFILE_CREATE_OPS_FILE', self.create_ops_file),
            patch.object(BROKER, 'PROFILE_CREATE_AUDIT_FILE', self.create_audit_file),
            patch.object(BROKER, 'VIEWER_ID', self.viewer),
            patch.object(BROKER, 'PASSWORD', self.password),
            patch.object(BROKER, '_admin_token', return_value='test-admin-session'),
            patch.object(BROKER, '_jellyfin_request', side_effect=self.jellyfin.request),
        ]
        for p in self.patchers:
            p.start()
            self.addCleanup(p.stop)
        with BROKER.PAIR_LOCK:
            BROKER.PAIR_TOKENS.clear()

    def test_explicit_profiles_have_distinct_validated_non_admin_identities(self):
        one = BROKER.create_profile('Alice', 'ha-parent')
        two = BROKER.create_profile('Bob', 'ha-parent')
        self.assertEqual({p['name'] for p in BROKER.list_profiles()}, {'Alice', 'Bob'})
        self.assertNotEqual(one['id'], two['id'])
        self.assertNotEqual(one['id'], SHARED)
        self.assertEqual(one['created_by'], 'ha-parent')
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertEqual(self.file.stat().st_nlink, 1)
        self.assertNotIn('Password', self.file.read_text())
        self.assertEqual(len(self.jellyfin.created), 2)
        self.assertTrue(BROKER.authorize_viewer('111111', one['key']))
        self.assertTrue(BROKER.authorize_viewer('222222', two['key']))
        self.assertTrue(BROKER.authorize_viewer('333333', 'shared'))
        self.assertEqual(self.jellyfin.codes,
                         {'111111': one['id'], '222222': two['id'], '333333': SHARED})
        self.assertEqual(BROKER.list_profiles(), [one, two])

    def test_unknown_disabled_admin_and_renamed_accounts_fail_closed(self):
        one = BROKER.create_profile('Child', 'ha-parent')
        with self.assertRaisesRegex(ValueError, 'Unknown'):
            BROKER.authorize_viewer('111111', ADMIN)
        for policy in [{'IsAdministrator': True, 'IsDisabled': False},
                       {'IsAdministrator': False, 'IsDisabled': True},
                       {'IsAdministrator': False},
                       {}]:
            self.jellyfin.users[one['id']]['Policy'] = policy
            with self.assertRaisesRegex(ValueError, 'verified non-admin'):
                BROKER.authorize_viewer('111111', one['key'])
        self.jellyfin.users[one['id']]['Policy'] = {
            'IsAdministrator': False, 'IsDisabled': False}
        self.jellyfin.users[one['id']]['Name'] = 'Renamed'
        with self.assertRaisesRegex(ValueError, 'renamed'):
            BROKER.authorize_viewer('111111', one['key'])
        self.assertEqual(self.jellyfin.codes, {})

    def test_unmanaged_collision_and_duplicate_casefold_refused(self):
        BROKER.create_profile('Alice', 'ha-parent')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            BROKER.create_profile('alice', 'ha-parent')
        self.jellyfin.users['ffffffffffffffffffffffffffffffff'] = {
            'Id': 'ffffffffffffffffffffffffffffffff',
            'Name': 'MEDIA STACK - Stranger',
            'Policy': {'IsAdministrator': False, 'IsDisabled': False}}
        with self.assertRaisesRegex(ValueError, 'unmanaged'):
            BROKER.create_profile('stranger', 'ha-parent')
        for bad in ('../secrets', '<script>', ' ', 'ends ', 'x'*33, ''):
            with self.assertRaises(ValueError, msg=bad):
                BROKER.create_profile(bad, 'ha-parent')
        self.assertEqual(len(self.jellyfin.created), 1)

    def test_simultaneous_duplicate_creation_is_serialized(self):
        barrier = threading.Barrier(6)
        outcome = []
        guard = threading.Lock()
        def create(index):
            barrier.wait()
            try:
                BROKER.create_profile('Someone', f'ha-{index}')
                result = 'created'
            except ValueError:
                result = 'refused'
            with guard:
                outcome.append(result)
        threads = [threading.Thread(target=create, args=(i,)) for i in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
            self.assertFalse(thread.is_alive())
        self.assertEqual(outcome.count('created'), 1)
        self.assertEqual(len(self.jellyfin.created), 1)
        self.assertEqual(len(BROKER.list_profiles()), 1)

    def test_private_state_rejects_corruption_permissions_symlinks_hardlinks_and_version(self):
        BROKER.create_profile('Alice', 'ha-parent')
        original = self.file.read_bytes()
        self.file.write_bytes(b'{"version":1,"profiles":[')
        with self.assertRaisesRegex(ValueError, 'Corrupt'):
            BROKER.list_profiles()
        self.file.write_text('{"version":2,"profiles":[]}')
        with self.assertRaisesRegex(ValueError, 'version'):
            BROKER.list_profiles()
        self.file.write_bytes(original)
        self.file.chmod(0o644)
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            BROKER.list_profiles()
        self.file.chmod(0o600)
        other = self.file.with_name('hardlink')
        os.link(self.file, other)
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            BROKER.list_profiles()
        other.unlink()
        self.file.unlink()
        self.file.symlink_to(self.viewer)
        with self.assertRaises(OSError):
            BROKER.list_profiles()
        self.file.unlink()
        self.file.write_bytes(original)
        self.file.chmod(0o600)
        self.file.parent.chmod(0o750)
        with self.assertRaisesRegex(ValueError, 'Unsafe managed profile directory'):
            BROKER.create_profile('Bob', 'ha-parent')
        self.file.parent.chmod(0o700)

    def test_replace_failure_does_not_leave_partially_written_identity(self):
        # The new durable journal MUST survive a profile-registry rename
        # failure and permit replay only under the same owner-bound op.
        original_replace = BROKER.os.replace
        operation = 'R' * 43

        def fail_registry_only(src, dst, **kwargs):
            if dst == self.file.name:
                raise OSError('simulated registry rename crash')
            return original_replace(src, dst, **kwargs)

        with patch.object(BROKER.os, 'replace', side_effect=fail_registry_only):
            with self.assertRaisesRegex(OSError, 'simulated registry rename crash'):
                BROKER.create_profile('Unfinished', 'ha-parent', operation)
        self.assertEqual(BROKER.list_profiles(), [])
        self.assertEqual(len(list(self.file.parent.glob('.jellyfin.profiles.*.tmp'))), 0)
        self.assertEqual(len(self.jellyfin.created), 1)
        self.assertEqual(json.loads(self.create_ops_file.read_text())['operations'][0]['id'],
                         self.jellyfin.created[0]['Id'])
        with self.assertRaisesRegex(ValueError, 'original operation'):
            BROKER.create_profile('Unfinished', 'ha-parent')
        recovered = BROKER.create_profile('Unfinished', 'ha-parent', operation)
        self.assertEqual(recovered['id'], self.jellyfin.created[0]['Id'])
        self.assertEqual(len(self.jellyfin.created), 1)

    def test_form_tokens_user_action_expiration_and_one_use(self):
        token = BROKER.new_pair_token('ha-one', 'pair')
        self.assertFalse(BROKER.consume_pair_token(token, 'ha-two', 'pair'))
        self.assertFalse(BROKER.consume_pair_token(token, 'ha-one', 'pair'))
        token = BROKER.new_pair_token('ha-one', 'create')
        self.assertFalse(BROKER.consume_pair_token(token, 'ha-one', 'pair'))
        token = BROKER.new_pair_token('ha-one', 'create')
        self.assertTrue(BROKER.consume_pair_token(token, 'ha-one', 'create'))
        self.assertFalse(BROKER.consume_pair_token(token, 'ha-one', 'create'))
        token = BROKER.new_pair_token('ha-one')
        with BROKER.PAIR_LOCK:
            owner, purpose, _ = BROKER.PAIR_TOKENS[token]
            BROKER.PAIR_TOKENS[token] = (owner, purpose, time.monotonic() - 1)
        self.assertFalse(BROKER.consume_pair_token(token, 'ha-one'))

    def test_server_http_end_to_end_profile_choice_and_cross_origin_csrf(self):
        with ThreadingHTTPServer(('127.0.0.1', 0), BROKER.Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            self.addCleanup(worker.join, 1)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            def send(method, path, user='ha-admin', origin='https://dawnha.local:8123',
                     data=None):
                conn = http.client.HTTPConnection(*server.server_address, timeout=5)
                headers = {
                    'X-Ingress-Path': '/api/hassio_ingress/token',
                    'X-Media-Ha-User-Id': user,
                    'X-Forwarded-Host': 'dawnha.local:8123',
                    'X-Forwarded-Proto': 'https',
                }
                payload = None if data is None else urlencode(data)
                if payload is not None:
                    headers['Content-Type'] = 'application/x-www-form-urlencoded'
                    headers['Origin'] = origin
                conn.request(method, path, payload, headers)
                response = conn.getresponse()
                result = response.status, response.read().decode()
                conn.close()
                return result
            import re
            status, page = send('GET', '/pair')
            self.assertEqual(status, 200)
            self.assertIn('Media Stack Viewer (shared history)', page)
            csrf_pair = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
            csrf_create = re.findall(r'name="csrf" value="([^"]+)"', page)[1]
            operation = re.search(r'name="operation" value="([^"]+)"', page).group(1)
            self.assertEqual(send('POST', '/pair', user='ha-other',
                                  data={'csrf': csrf_create, 'action': 'create', 'name': 'Kid', 'operation': operation})[0], 403)
            self.assertEqual(send('POST', '/pair',
                                  data={'csrf': csrf_create, 'action': 'create', 'name': 'Kid', 'operation': operation})[0], 403)
            status, page = send('GET', '/pair')
            csrf_create = re.findall(r'name="csrf" value="([^"]+)"', page)[1]
            operation = re.search(r'name="operation" value="([^"]+)"', page).group(1)
            self.assertEqual(send('POST', '/pair', origin='https://attacker.example',
                                  data={'csrf': csrf_create, 'action': 'create', 'name': 'Kid', 'operation': operation})[0], 403)
            self.assertEqual(send('POST', '/pair',
                                  data={'csrf': csrf_create, 'action': 'pair',
                                        'profile': 'shared', 'code': '123456'})[0], 403)
            status, page = send('GET', '/pair')
            csrf_create = re.findall(r'name="csrf" value="([^"]+)"', page)[1]
            operation = re.search(r'name="operation" value="([^"]+)"', page).group(1)
            status, page = send('POST', '/pair',
                                data={'csrf': csrf_create, 'action': 'create', 'name': 'Kid', 'operation': operation})
            self.assertEqual(status, 200)
            self.assertIn('Profile created', page)
            self.assertNotIn('admin-password', page)
            kid = BROKER.list_profiles()[0]
            self.assertIn(f'value="{kid["key"]}" selected', page)
            csrf_pair = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
            status, page = send('POST', '/pair',
                                data={'csrf': csrf_pair, 'action': 'pair',
                                      'profile': kid['key'], 'code': '123456'})
            self.assertEqual(status, 200)
            self.assertIn('Device authorized', page)
            self.assertEqual(self.jellyfin.codes['123456'], kid['id'])
            self.assertEqual(send('POST', '/pair',
                                  data={'csrf': csrf_pair, 'action': 'pair',
                                        'profile': kid['key'], 'code': '123456'})[0], 403)
            # Full real local broker HTTP retry: one-shot CSRF rotates while
            # owner-bound operation remains stable after a native POST that
            # succeeded but local private registry persistence failed.
            status, page = send('GET', '/pair')
            csrf_create = re.findall(r'name="csrf" value="([^"]+)"', page)[1]
            creation_op = re.search(r'name="operation" value="([^"]+)"', page).group(1)
            posts_before = len(self.jellyfin.created)
            with patch.object(BROKER, '_save_profiles',
                              side_effect=OSError('registry failure after native creation')):
                status, error_page = send('POST', '/pair', data={
                    'csrf': csrf_create, 'action': 'create',
                    'operation': creation_op, 'name': 'Recoverable'})
            self.assertEqual(status, 503)
            self.assertIn('Creation not confirmed', error_page)
            self.assertIn('name="operation" value="' + creation_op + '"', error_page)
            self.assertIn('value="Recoverable"', error_page)
            self.assertEqual(len(self.jellyfin.created), posts_before + 1)
            refreshed_csrf = re.findall(
                r'name="csrf" value="([^"]+)"', error_page)[1]
            self.assertNotEqual(refreshed_csrf, csrf_create)
            # Simulate a completely lost error response / browser reload:
            # the owner gets a new purpose-scoped one-use CSRF for the
            # SAME persisted operation, not a fresh native create.
            status, other_page = send('GET', '/pair', user='ha-other')
            self.assertEqual(status, 200)
            self.assertNotIn('Resume profile: Recoverable', other_page)
            status, refreshed = send('GET', '/pair')
            self.assertEqual(status, 200)
            self.assertIn('Resume profile: Recoverable', refreshed)
            self.assertIn('name="operation" value="' + creation_op + '"', refreshed)
            csrf_resume = re.findall(
                r'name="csrf" value="([^"]+)"', refreshed)[2]
            self.assertNotEqual(csrf_resume, refreshed_csrf)
            status, replay_page = send('POST', '/pair', data={
                'csrf': csrf_resume, 'action': 'create',
                'operation': creation_op, 'name': 'Recoverable'})
            self.assertEqual(status, 200)
            self.assertIn('Profile created', replay_page)
            self.assertEqual(len(self.jellyfin.created), posts_before + 1)
            self.assertEqual(len(BROKER.list_profiles()), 2)

            # Another native POST may have definitely failed before sending
            # any bytes. It must remain owner-only pending until a root
            # operator audits independent no-effect evidence. Afterwards the
            # browser's stale operation must NEVER create a native account.
            status, page = send('GET', '/pair')
            old_csrf = re.findall(r'name="csrf" value="([^"]+)"', page)[1]
            retired_op = re.search(r'name="operation" value="([^"]+)"', page).group(1)
            native = self.jellyfin.request

            def fail_pre_send(method, path, token=None, payload=None, expected=200):
                if method == 'POST' and path == '/Users/New':
                    raise OSError('synthetic native POST never started')
                return native(method, path, token=token, payload=payload, expected=expected)

            with patch.object(BROKER, '_jellyfin_request', side_effect=fail_pre_send):
                status, error_page = send('POST', '/pair', data={
                    'csrf': old_csrf, 'action': 'create',
                    'name': 'NeverCreated', 'operation': retired_op})
            self.assertEqual(status, 503)
            self.assertIn('Creation not confirmed', error_page)
            status, page = send('GET', '/pair')
            self.assertIn('needs administrator recovery', page)
            self.assertNotIn('Resume profile: NeverCreated', page)
            status, other_page = send('GET', '/pair', user='ha-other')
            self.assertNotIn('NeverCreated', other_page)
            original_creations = len(self.jellyfin.created)
            evidence = 'Independent transport audit proves native POST was never sent'
            preflight = BROKER.retire_no_effect_profile_create(
                retired_op, 'ha-admin', confirmed_operation=retired_op,
                evidence=evidence)
            self.assertTrue(preflight['verified_no_matching_name'])
            self.assertEqual(BROKER._load_create_operations()[-1]['state'], 'pending')
            BROKER.retire_no_effect_profile_create(
                retired_op, 'ha-admin', confirmed_operation=retired_op,
                evidence=evidence, apply=True)
            self.assertEqual(BROKER._load_create_operations()[-1]['state'], 'retired')
            self.assertTrue(self.create_audit_file.exists())
            status, page = send('GET', '/pair')
            self.assertNotIn('NeverCreated', page)
            csrf_create = re.findall(r'name="csrf" value="([^"]+)"', page)[1]
            self.assertEqual(send('POST', '/pair', data={
                'csrf': csrf_create, 'action': 'create',
                'name': 'NeverCreated', 'operation': retired_op})[0], 503)
            self.assertEqual(len(self.jellyfin.created), original_creations)
            status, fresh_page = send('GET', '/pair')
            fresh_op = re.search(r'name="operation" value="([^"]+)"', fresh_page).group(1)
            self.assertNotEqual(fresh_op, retired_op)
            fresh_csrf = re.findall(r'name="csrf" value="([^"]+)"', fresh_page)[1]
            status, result_page = send('POST', '/pair', data={
                'csrf': fresh_csrf, 'action': 'create',
                'name': 'NeverCreated', 'operation': fresh_op})
            self.assertEqual(status, 200)
            self.assertIn('Profile created', result_page)
            self.assertEqual(len(self.jellyfin.created), original_creations + 1)
            with self.assertRaisesRegex(ValueError, 'permanently retired'):
                BROKER.create_profile('NeverCreated', 'ha-admin', retired_op)

            status, page = send('GET', '/pair', user='')
            self.assertEqual(status, 403)
            status, page = send('GET', '/evil')
            self.assertEqual(status, 403)


if __name__ == '__main__':
    unittest.main()
