"""Source-attested Jellyfin Enhanced and 2.3 optional plugin lock tests."""
import hashlib
import json
from pathlib import Path
import sys
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'plugins'))
from package_je_server_only import (PINNED_ASSEMBLY, PINNED_PATCH, PINNED_SOURCE,
                                    pack)
from runtime import validate_zip
from selected import selected


class PluginCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads((HERE / 'plugins/manifest.json').read_text())
        cls.known = {v['slug']: v for v in cls.catalog['plugins']}
        cls.bundle = HERE / 'plugins/vendor/je-server-only-12.16.0.0.zip'

    def test_opt_in_catalog_includes_only_pinned_safe_plugins(self):
        self.assertEqual(self.catalog['server_abi'], '12.4.0.0')
        self.assertEqual(len(self.known), len(self.catalog['plugins']))
        for name in ('playback-reporting', 'open-subtitles', 'tmdb-box-sets',
                     'theintrodb', 'fanart', 'thetvdb', 'jellyfin-enhanced'):
            self.assertIn(name, self.known)
        self.assertNotIn('intro-skipper', self.known)  # CPU budget/manifest required
        for candidate in self.known.values():
            self.assertIs(candidate['web_injection'], False)
            self.assertRegex(candidate['sha256'], '^[0-9a-f]{64}$')

    def test_committed_je_archive_is_source_attested_not_official_binary(self):
        item = self.known['jellyfin-enhanced']
        raw = self.bundle.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), item['sha256'])
        self.assertEqual(item['variant'], 'reviewed-server-only')
        self.assertEqual(item['source_commit'], PINNED_SOURCE)
        with zipfile.ZipFile(self.bundle) as archive:
            self.assertEqual(set(archive.namelist()), {
                'Jellyfin.Plugin.JellyfinEnhanced.dll', 'meta.json', 'source-provenance.json'})
            source = json.loads(archive.read('source-provenance.json'))
            dll = archive.read('Jellyfin.Plugin.JellyfinEnhanced.dll')
            self.assertEqual(hashlib.sha256(dll).hexdigest(), PINNED_ASSEMBLY)
            self.assertEqual(source['source_patch_sha256'], PINNED_PATCH)
            self.assertEqual(source['upstream_commit'], PINNED_SOURCE)
            self.assertEqual(source['assembly_sha256'], PINNED_ASSEMBLY)
            self.assertEqual(source['variant'], 'media-stack-server-only; web endpoints and injection removed')
        validate_zip(item, raw)
        self.assertNotEqual(item['sha256'], '2598d53fef00aa5c234c602cf0ee99ad216b83058d0d8e1d6531405479b9db2c')

    def test_package_builder_refuses_untrusted_input(self):
        with self.assertRaisesRegex(ValueError, 'Unreviewed'):
            pack(b'fake assembly', b'fake patch', {'upstream_commit': PINNED_SOURCE})

    def test_selection_exact_and_off_by_default(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'options.json'
            self.assertFalse(selected('jellyfin-enhanced', path))
            path.write_text('{"plugins":["jellyfin-enhanced"]}')
            self.assertTrue(selected('jellyfin-enhanced', path))
            path.write_text('{"plugins":["jellyfin-enhanced", "jellyfin-enhanced"]}')
            with self.assertRaisesRegex(ValueError, 'Invalid'):
                selected('jellyfin-enhanced', path)


if __name__ == '__main__':
    unittest.main()
