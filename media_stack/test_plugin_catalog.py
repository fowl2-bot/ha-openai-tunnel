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

    def test_attested_je_plugin_disable_preserves_config_and_rollback(self):
        # Real 16 MiB patched DLL, not a synthetic placeholder. Exercise the
        # same persistent transaction manager used by the HA preview.
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import runtime as plugin_runtime
        with TemporaryDirectory() as temp:
            data = Path(temp) / 'data'
            data.mkdir()
            options = data / 'options.json'
            bundles = Path(temp) / 'bundles.json'
            item = dict(self.known['jellyfin-enhanced'], archive=str(self.bundle))
            bundles.write_text(json.dumps({'server_abi': '12.4.0.0', 'plugins': [item]}))
            opts = lambda chosen: options.write_text(json.dumps({'plugins': chosen}))
            managed = data / 'jellyfin/plugins/media-stack-jellyfin-enhanced'
            config = data / 'jellyfin/plugins/configurations/Jellyfin.Plugin.JellyfinEnhanced.xml'
            with patch.object(plugin_runtime, 'DATA', data):
                opts(['jellyfin-enhanced'])
                self.assertEqual(plugin_runtime.run('apply', options, bundles, data=data)['result'], 'changed')
                self.assertEqual(plugin_runtime.run('verify', options, bundles, data=data)['verified'], ['jellyfin-enhanced'])
                config.parent.mkdir(exist_ok=True)
                config.write_text('<PluginConfiguration><SeerrKey>preserve</SeerrKey></PluginConfiguration>')
                opts([])
                plugin_runtime.run('apply', options, bundles, data=data)
                self.assertFalse(managed.exists())
                self.assertTrue((data / 'internal/media-plugin-rollback/jellyfin-enhanced/Jellyfin.Plugin.JellyfinEnhanced.dll').is_file())
                self.assertIn('preserve', config.read_text())
                opts(['jellyfin-enhanced'])
                plugin_runtime.run('apply', options, bundles, data=data)
                self.assertEqual(plugin_runtime.run('verify', options, bundles, data=data)['verified'], ['jellyfin-enhanced'])
                self.assertIn('preserve', config.read_text())
                (managed / 'Jellyfin.Plugin.JellyfinEnhanced.dll').write_bytes(b'tampered')
                with self.assertRaisesRegex(plugin_runtime.PluginError, 'modified'):
                    plugin_runtime.run('verify', options, bundles, data=data)

    def test_no_unpinned_recommendation_engine_or_web_script_in_active_catalog(self):
        # The 2.1 build recipe is present, but no source-attested DLL pair is
        # available in DawnHA's local store to establish an immutable SHA256.
        # Never silently fall back to official web-injecting Reco+ binaries.
        self.assertNotIn('recoplus-server-only', self.known)
        self.assertNotIn('recoplus', self.known)
        review = HERE / 'sso/experience/package_recoplus_server_only.py'
        self.assertTrue(review.is_file())
        from subprocess import run
        result = run([sys.executable, str(review), '--help'], capture_output=True)
        self.assertEqual(result.returncode, 0)
        # Runtime archive cannot be inferred from a 2.1 CI recipe alone.
        self.assertFalse((HERE / 'plugins/vendor/recoplus-server-only-1.0.42.0.zip').exists())

    def test_new_je_resource_removal_patch_remains_review_only(self):
        # 2.1 tightened the source patch after the last attested JE ZIP was
        # built. We retain the existing verified artifact until an independent
        # .NET build proves the new assembly digest and resource audit.
        candidate = HERE / 'sso/experience/candidates/patch_je_server_only_v2.py'
        self.assertEqual(hashlib.sha256(candidate.read_bytes()).hexdigest(),
                         '35392ddd81623dea215c081cbed9a9211868835613544b1517dbcf459fe25309')
        original = HERE / 'sso/experience/patch_je_server_only.py'
        self.assertNotEqual(candidate.read_bytes(), original.read_bytes())
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), PINNED_PATCH)
        self.assertIn('EmbeddedResource', candidate.read_text())
        self.assertEqual(hashlib.sha256(self.bundle.read_bytes()).hexdigest(),
                         self.known['jellyfin-enhanced']['sha256'])

    def test_critical_startup_order_and_preview_only_onboarding(self):
        nix = (HERE / 'flake.nix').read_text()
        precheck = nix.index('media-stack-subtitle-onboarding --validate-options')
        apply = nix.index('media-stack-plugins apply', precheck)
        service = nix.index('runsvdir /etc/service', apply)
        self.assertLess(precheck, apply)
        self.assertLess(apply, service)
        self.assertIn('lib.optionals ssoPrototype', nix)
        self.assertIn('media-stack-subtitle-onboarding', nix)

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
