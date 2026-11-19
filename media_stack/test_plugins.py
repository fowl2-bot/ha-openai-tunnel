"""Deterministic offline tests for opt-in Jellyfin plugin lifecycle and secret bridge."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent / 'plugins'))
import runtime as plugin
import seerr_key


class PluginsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / 'data'
        self.data.mkdir()
        self.opts = self.data / 'options.json'
        self.opts.write_text('{}')
        self.bundle_file = self.root / 'bundles.json'
        self.catalog = []
        self.patcher = patch.object(plugin, 'DATA', self.data)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def add_plugin(self, slug='report', version='19.0.0.0', target='12.0.0.0',
                   entries=None, web_injection=False):
        guid = f'{len(self.catalog) + 1:08x}-1111-1111-1111-111111111111'
        name = f'Test {slug}'
        meta = {'name': name, 'guid': guid, 'version': version, 'targetAbi': target}
        contents = {'meta.json': json.dumps(meta), 'Plugin.dll': 'synthetic DLL fixture'}
        if entries:
            contents.update(entries)
        raw_io = io.BytesIO()
        with zipfile.ZipFile(raw_io, 'w', zipfile.ZIP_DEFLATED) as z:
            for path, data in contents.items():
                z.writestr(path, data)
        raw = raw_io.getvalue()
        archive = self.root / f'{slug}.zip'
        archive.write_bytes(raw)
        p = dict(slug=slug, name=name, guid=guid, version=version,
                 target_abi=target, web_injection=web_injection,
                 sha256=hashlib.sha256(raw).hexdigest(), archive=str(archive))
        self.catalog.append(p)
        self.write_catalog()
        return p

    def write_catalog(self):
        self.bundle_file.write_text(json.dumps({'server_abi': '12.4.0.0', 'plugins': self.catalog}))

    def choose(self, *slugs):
        self.opts.write_text(json.dumps({'plugins': list(slugs)}))

    def execute(self, cmd='apply'):
        return plugin.run(cmd, self.opts, self.bundle_file, data=self.data)

    def managed(self, slug):
        return self.data / 'jellyfin/plugins' / ('media-stack-' + slug)

    def test_plan_is_read_only_and_never_loads_or_downloads_archive(self):
        self.add_plugin()
        self.choose('report')
        (self.root / 'report.zip').unlink()
        result = self.execute('plan')
        self.assertEqual(result['desired'], ['report'])
        self.assertFalse((self.data / 'jellyfin').exists())

    def test_selected_installs_and_verifies_idempotently(self):
        self.add_plugin()
        self.choose('report')
        self.assertEqual(self.execute()['result'], 'changed')
        marker = self.managed('report') / plugin.MARKER
        original = marker.read_bytes()
        self.assertEqual(self.execute()['result'], 'unchanged')
        self.assertEqual(marker.read_bytes(), original)
        self.assertEqual(self.execute('verify')['verified'], ['report'])
        self.assertTrue((self.managed('report') / 'Plugin.dll').is_file())
        self.assertIs(json.loads((self.managed('report') / 'meta.json').read_text())['autoUpdate'], False)

    def test_umask_027_still_allows_non_root_jellyfin_to_read_plugins(self):
        self.add_plugin(entries={'nested/helper.dll': 'test helper'})
        self.choose('report')
        original = os.umask(0o027)
        try:
            self.execute()
        finally:
            os.umask(original)
        parent = self.managed('report')
        # Plugin root needs temporary icon writes, not DLL replacement:
        # root-owned sticky root:media makes both possible without tampering.
        self.assertEqual(parent.stat().st_mode & 0o17777, 0o1770)
        if os.geteuid() == 0:
            self.assertEqual((parent.stat().st_uid, parent.stat().st_gid), (0, 2100))
        self.assertEqual((parent / 'nested').stat().st_mode & 0o777, 0o755)
        for name in ('Plugin.dll', 'nested/helper.dll', 'meta.json'):
            self.assertEqual((parent / name).stat().st_mode & 0o444, 0o444)
        self.assertEqual(self.execute('verify')['verified'], ['report'])

    def test_ignores_only_jellyfin_owned_icon_scratch_not_assembly_tamper(self):
        self.add_plugin()
        self.choose('report')
        self.execute()
        parent = self.managed('report')
        # Jellyfin creates temp files of this pattern when serving icon PNGs.
        icon = parent / 'jellyfin-plugin-playbackreporting.png.gwtzrdmf.wxp'
        icon.write_bytes(b'nonexecutable-image-scratch')
        if os.geteuid() == 0:
            os.chown(icon, 2105, 2100)
            self.assertEqual(self.execute('verify')['verified'], ['report'])
        else:
            with self.assertRaisesRegex(plugin.PluginError, 'modified'):
                self.execute('verify')
        # After writing the icon scratch, Jellyfin publishes the persistent
        # PNG. The immutable upstream ZIP holds only DLLs and meta.json.
        published_icon = parent / 'jellyfin-plugin-playbackreporting.png'
        published_icon.write_bytes(b'png image data')
        if os.geteuid() == 0:
            os.chown(published_icon, 2105, 2100)
            self.assertEqual(self.execute('verify')['verified'], ['report'])
        rogue = parent / 'rogue.dll'
        rogue.write_bytes(b'unpinned executable')
        with self.assertRaisesRegex(plugin.PluginError, 'modified'):
            self.execute('verify')

    def test_legacy_locked_directory_migrates_to_sticky_without_replacing_dll(self):
        self.add_plugin()
        self.choose('report')
        self.execute()
        parent = self.managed('report')
        original = (parent / 'Plugin.dll').read_bytes()
        parent.chmod(0o755)
        if os.geteuid() == 0:
            os.chown(parent, 0, 0)
        self.assertEqual(self.execute()['result'], 'unchanged')
        self.assertEqual(parent.stat().st_mode & 0o17777, 0o1770)
        self.assertEqual((parent / 'Plugin.dll').read_bytes(), original)

    def test_disabling_removes_only_managed_plugin_preserving_other_config(self):
        self.add_plugin()
        self.choose('report')
        self.execute()
        plugins = self.managed('report').parent
        user = plugins / 'custom-plugin'
        user.mkdir()
        (user / 'meta.json').write_text(json.dumps({'guid': 'unrelated'}))
        settings = plugins / 'configurations'
        settings.mkdir()
        (settings / 'PlaybackReporting.xml').write_text('preserve my settings')
        self.choose()
        self.assertEqual(self.execute()['result'], 'changed')
        self.assertFalse(self.managed('report').exists())
        self.assertEqual((settings / 'PlaybackReporting.xml').read_text(), 'preserve my settings')
        self.assertTrue(user.exists())
        self.assertTrue((self.data / 'internal/media-plugin-rollback/report/meta.json').is_file())

    def test_reverts_to_previous_image_pin_without_touching_configuration(self):
        p = self.add_plugin()
        self.choose('report')
        first_zip = (self.root / 'report.zip').read_bytes()
        first_version, first_hash = p['version'], p['sha256']
        self.execute()
        configs = self.managed('report').parent / 'configurations'
        configs.mkdir()
        (configs / 'report.xml').write_text('keep settings across downgrade')
        next_version = '20.0.0.0'
        p['version'] = next_version
        meta = dict(name=p['name'], guid=p['guid'], version=next_version, targetAbi=p['target_abi'])
        raw_io = io.BytesIO()
        with zipfile.ZipFile(raw_io, 'w') as archive:
            archive.writestr('meta.json', json.dumps(meta))
            archive.writestr('Plugin.dll', 'new version bytes')
        next_zip = raw_io.getvalue()
        (self.root / 'report.zip').write_bytes(next_zip)
        p['sha256'] = hashlib.sha256(next_zip).hexdigest()
        self.write_catalog()
        self.assertEqual(self.execute()['result'], 'changed')
        self.assertEqual(json.loads((self.managed('report') / 'meta.json').read_text())['version'], next_version)
        self.assertEqual(json.loads((self.data / 'internal/media-plugin-rollback/report/meta.json').read_text())['version'], first_version)
        # Reverting the immutable OCI image's pin returns the old archive and
        # automatically replaces the plugin binary; user settings survive.
        (self.root / 'report.zip').write_bytes(first_zip)
        p['version'], p['sha256'] = first_version, first_hash
        self.write_catalog()
        self.assertEqual(self.execute()['result'], 'changed')
        self.assertEqual(self.execute('verify')['verified'], ['report'])
        self.assertEqual((configs / 'report.xml').read_text(), 'keep settings across downgrade')

    def test_jellyfin_status_update_preserves_binary_integrity(self):
        self.add_plugin()
        self.choose('report')
        self.execute()
        meta = self.managed('report') / 'meta.json'
        doc = json.loads(meta.read_text())
        doc['status'] = 'Active'
        meta.write_text(json.dumps(doc))
        self.assertEqual(self.execute('verify')['verified'], ['report'])
        doc['autoUpdate'] = True
        meta.write_text(json.dumps(doc))
        with self.assertRaisesRegex(plugin.PluginError, 'identity/ABI'):
            self.execute('verify')
        doc['autoUpdate'] = False
        doc['version'] = '1.0.0.0'
        meta.write_text(json.dumps(doc))
        with self.assertRaisesRegex(plugin.PluginError, 'identity/ABI'):
            self.execute('verify')

    def test_invalid_digest_is_fail_closed_with_no_partial_upgrade(self):
        p = self.add_plugin()
        self.choose('report')
        self.execute()
        old = self.managed('report') / 'Plugin.dll'
        p['sha256'] = 'f' * 64
        self.write_catalog()
        with self.assertRaisesRegex(plugin.PluginError, 'SHA256'):
            self.execute()
        self.assertEqual(old.read_text(), 'synthetic DLL fixture')
        self.assertEqual(self.execute('plan')['desired'], ['report'])

    def test_bad_abi_or_web_injection_denied(self):
        self.add_plugin(target='13.0.0.0')
        self.choose('report')
        with self.assertRaisesRegex(plugin.PluginError, 'newer'):
            self.execute()
        self.catalog[0]['target_abi'] = '12.0.0.0'
        self.catalog[0]['web_injection'] = True
        self.write_catalog()
        with self.assertRaisesRegex(plugin.PluginError, 'Web-injecting'):
            self.execute()

    def test_invalid_options_and_conflicts_fail_before_install(self):
        self.add_plugin()
        for invalid in (['unknown'], ['report', 'report'], 'report', [1]):
            self.opts.write_text(json.dumps({'plugins': invalid}))
            with self.assertRaises(plugin.PluginError):
                self.execute()
        self.choose('report')
        foreign = self.data / 'jellyfin/plugins/user-plugin'
        foreign.mkdir(parents=True)
        (foreign / 'meta.json').write_text(json.dumps({'guid': self.catalog[0]['guid']}))
        with self.assertRaisesRegex(plugin.PluginError, 'Existing user-managed'):
            self.execute()

    def test_zip_traversal_and_zip_symlink_denied(self):
        self.add_plugin(entries={'../escape.dll': 'unsafe'})
        self.choose('report')
        with self.assertRaisesRegex(plugin.PluginError, 'Unsafe ZIP path'):
            self.execute()
        self.assertFalse((self.root / 'escape.dll').exists())

    def test_symlink_and_modified_install_denied(self):
        self.add_plugin()
        self.choose('report')
        self.execute()
        (self.managed('report') / 'Plugin.dll').write_text('tampered')
        with self.assertRaisesRegex(plugin.PluginError, 'modified'):
            self.execute()
        self.assertEqual((self.managed('report') / 'Plugin.dll').read_text(), 'tampered')
        self.assertFalse((self.data / 'internal/media-plugin-transaction').exists())

    def test_user_symlink_plugin_directory_fails_closed(self):
        self.add_plugin()
        self.choose('report')
        plugins = self.data / 'jellyfin/plugins'
        plugins.mkdir(parents=True)
        (plugins / 'user').symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(plugin.PluginError, 'symlink'):
            self.execute()

    def test_failed_second_archive_does_not_change_existing_plugins(self):
        self.add_plugin('report')
        self.add_plugin('subtitles')
        self.choose('report')
        self.execute()
        self.choose('report', 'subtitles')
        (self.root / 'subtitles.zip').write_bytes(b'bad')
        with self.assertRaisesRegex(plugin.PluginError, 'SHA256'):
            self.execute()
        self.assertEqual(self.execute('plan')['desired'], ['report', 'subtitles'])
        self.assertTrue(self.managed('report').is_dir())
        self.assertFalse(self.managed('subtitles').exists())

    def test_restart_recovery_before_first_move_does_not_remove_old(self):
        self.add_plugin()
        self.choose('report')
        self.execute()
        txn = self.data / 'internal/media-plugin-transaction'
        txn.mkdir()
        (txn / 'journal.json').write_text(json.dumps({'changed': ['report'], 'had_old': ['report']}))
        self.assertEqual(self.execute()['result'], 'unchanged')
        self.assertTrue(self.managed('report').exists())

    def test_restart_recovers_interrupted_migration(self):
        self.add_plugin()
        self.choose('report')
        self.execute()
        txn = self.data / 'internal/media-plugin-transaction'
        txn.mkdir()
        self.managed('report').rename(txn / 'old-report')
        (txn / 'journal.json').write_text(json.dumps({'changed': ['report'], 'had_old': ['report']}))
        self.assertEqual(self.execute()['result'], 'unchanged')
        self.assertTrue(self.managed('report').exists())

    def test_disable_then_reenable_preserves_config_and_archive(self):
        self.add_plugin()
        self.choose('report')
        self.execute()
        self.choose()
        self.execute()
        self.choose('report')
        self.execute()
        self.assertEqual(self.execute('verify')['verified'], ['report'])


class SeerrKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        self.internal = self.data / 'internal'
        self.internal.mkdir(mode=0o700)
        self.out = self.internal / 'seerr.key'

    def test_admin_cookie_to_settings_key_is_private_and_idempotent(self):
        secret = 'c2VlcnItY2ktdGVzdC1zZWNyZXQta2V5LTEyMzQ1Njc4OTA='
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.server.seen_password = json.loads(self.rfile.read(int(self.headers['Content-Length'])))['password']
                self.send_response(200)
                self.send_header('Set-Cookie', 'connect.sid=test-secret; HttpOnly; Path=/')
                self.end_headers()
            def do_GET(self):
                self.server.saw_cookie = self.headers.get('Cookie')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'apiKey': secret}).encode())
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        key = seerr_key.fetch_key('fake-long-test-admin-password', server.server_port)
        self.assertEqual(key, secret)
        self.assertEqual(server.seen_password, 'fake-long-test-admin-password')
        self.assertEqual(server.saw_cookie, 'connect.sid=test-secret')
        self.assertEqual(seerr_key.store_key(key, self.out), 'initialized')
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        self.assertEqual(seerr_key.store_key(key, self.out), 'preserved')
        with self.assertRaisesRegex(seerr_key.SeerrKeyError, 'rotation'):
            seerr_key.store_key('ZGlmZmVyZW50LWtleS1mb3ItY2ktdGVzdA==', self.out)
        self.assertEqual(self.out.read_text().strip(), secret)

    def test_missing_secret_or_symlink_never_overwrites(self):
        outside = self.data / 'outside'
        outside.write_text('preserved')
        self.out.symlink_to(outside)
        with self.assertRaisesRegex(seerr_key.SeerrKeyError, 'symlink'):
            seerr_key.store_key('fake-very-long-server-secret-key', self.out)
        self.assertEqual(outside.read_text(), 'preserved')


if __name__ == '__main__':
    unittest.main()
