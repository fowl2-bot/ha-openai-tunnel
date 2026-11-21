"""Fail-closed TheIntroDB gate, independent of Docker/Jellyfin."""
import json
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from plugins import runtime

MANIFEST = Path(__file__).parent / 'plugins' / 'manifest.json'
SAFE_ZIP = Path(__file__).parent / 'plugins' / 'vendor' / 'theintrodb-safe-1.3.1.0.zip'


class IntroPrebootTests(unittest.TestCase):
    def test_fresh_restart_and_invalid_selection_rejected_before_mutation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / 'bundles.json'
            bundle.write_text(json.dumps({'server_abi': '12.4.0.0', 'plugins': [
                {'slug': 'theintrodb', 'guid': 'c9e41b95-63e4-45e2-9db6-b83df21ae5e7',
                 'version': '1.3.1.0', 'target_abi': '12.0.0.0',
                 'sha256': 'a'*64, 'web_injection': False,
                 'archive': str(root / 'unused.zip')}]}))
            options = root / 'options.json'
            for requested in (['theintrodb'], ['theintrodb'], ['theintrodb', 'unknown']):
                options.write_text(json.dumps({'plugins': requested}))
                for command in ('plan', 'apply', 'verify'):
                    with self.subTest(requested=requested, command=command):
                        with self.assertRaises(runtime.PluginError):
                            runtime.run(command, options, bundle, data=root / 'data')
                        self.assertFalse((root / 'data').exists())

    def test_reviewed_artifact_lifecycle_and_restart(self):
        # Installer-only integration: actual compiled source-patched ZIP,
        # temporary isolated data, no network and no Jellyfin process.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            meta = json.loads(MANIFEST.read_text())
            intro = next(p for p in meta['plugins'] if p['slug'] == 'theintrodb')
            self.assertEqual(hashlib.sha256(SAFE_ZIP.read_bytes()).hexdigest(), intro['sha256'])
            intro['archive'] = str(SAFE_ZIP)
            bundles = root / 'bundles.json'
            bundles.write_text(json.dumps({'server_abi': meta['server_abi'], 'plugins': [intro]}))
            options = root / 'options.json'
            options.write_text(json.dumps({'plugins': ['theintrodb'], 'intro_libraries': ['TV Shows']}))
            data = root / 'data'
            with mock.patch.object(runtime, 'DATA', data):
                self.assertEqual(runtime.run('plan', options, bundles, data=data)['desired'], ['theintrodb'])
                self.assertFalse(data.exists())
                self.assertEqual(runtime.run('apply', options, bundles, data=data)['result'], 'changed')
                self.assertEqual(runtime.run('verify', options, bundles, data=data)['verified'], ['theintrodb'])
                self.assertEqual(runtime.run('apply', options, bundles, data=data)['result'], 'unchanged')
                # Existing pinned plugin bytes and managed marker must survive a
                # rejected restart with invalid settings (no fallback to all).
                marker = data / 'jellyfin/plugins/media-stack-theintrodb/.media-stack-managed.json'
                before = marker.read_bytes()
                for broken in ([], ['TV Shows', 'TV Shows'], ['../shared'], 'TV Shows'):
                    options.write_text(json.dumps({'plugins': ['theintrodb'], 'intro_libraries': broken}))
                    for command in ('plan', 'apply', 'verify'):
                        with self.subTest(broken=broken, command=command):
                            with self.assertRaises(runtime.PluginError):
                                runtime.run(command, options, bundles, data=data)
                            self.assertEqual(marker.read_bytes(), before)
                options.write_text(json.dumps({'plugins': ['theintrodb'], 'intro_libraries': ['TV Shows']}))
                self.assertEqual(runtime.run('verify', options, bundles, data=data)['verified'], ['theintrodb'])


    def test_unmanaged_upstream_cannot_load_when_not_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundles = root / 'bundles.json'
            bundles.write_text(json.dumps({'server_abi': '12.4.0.0', 'plugins': []}))
            options = root / 'options.json'
            options.write_text(json.dumps({'plugins': []}))
            data = root / 'data'
            plugins = data / 'jellyfin' / 'plugins'
            foreign = plugins / 'manually-installed-introdb'
            foreign.mkdir(parents=True)
            (foreign / 'meta.json').write_text(json.dumps({
                'guid': 'c9e41b95-63e4-45e2-9db6-b83df21ae5e7',
                'name': 'TheIntroDB', 'version': '1.3.1.0'}))
            with mock.patch.object(runtime, 'DATA', data):
                for command in ('apply', 'verify'):
                    with self.subTest(command=command):
                        with self.assertRaisesRegex(runtime.PluginError, 'Unmanaged TheIntroDB'):
                            runtime.run(command, options, bundles, data=data)
                self.assertTrue((foreign / 'meta.json').is_file())


    def test_upstream_release_not_accepted_even_with_library_names(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            meta = json.loads(MANIFEST.read_text())
            intro = next(p for p in meta['plugins'] if p['slug'] == 'theintrodb')
            intro['archive'] = str(SAFE_ZIP)
            for mutation in ({'variant': 'upstream'}, {'source_patch_sha256': '0' * 64},
                             {'sha256': 'a' * 64}):
                copied = dict(intro, **mutation)
                bundles = root / 'bundles.json'
                bundles.write_text(json.dumps({'server_abi': meta['server_abi'], 'plugins': [copied]}))
                options = root / 'options.json'
                options.write_text(json.dumps({'plugins': ['theintrodb'], 'intro_libraries': ['TV Shows']}))
                for command in ('plan', 'apply', 'verify'):
                    with self.subTest(mutation=mutation, command=command):
                        with self.assertRaises(runtime.PluginError):
                            runtime.run(command, options, bundles, data=root / 'data')
                        self.assertFalse((root / 'data').exists())


if __name__ == '__main__':
    unittest.main()
