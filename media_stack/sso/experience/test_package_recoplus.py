"""Offline ZIP provenance and deterministic package shape for Reco+."""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from je_seerr import ExperienceError
from test_clr_assets import fake_managed_assembly
from package_recoplus_server_only import (
    SOURCE_COMMIT, VERSION, GUID, PLUGIN, ENGINE, ABI, VARIANT, package,
)


class RecoPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plugin = self.root / PLUGIN
        self.engine = self.root / ENGINE
        self.plugin.write_bytes(fake_managed_assembly(['RecoPlus.Plugin']))
        self.engine.write_bytes(fake_managed_assembly(['RecoPlus.Engine']))
        self.patch = Path(__file__).with_name('patch_recoplus_server_only.py')
        self.provenance = self.root / 'provenance.json'
        self.record = {
            'upstream_commit': SOURCE_COMMIT, 'upstream_version': VERSION,
            'jellyfin_abi': '12.4', 'variant': VARIANT,
            'plugin_sha256': hashlib.sha256(self.plugin.read_bytes()).hexdigest(),
            'engine_sha256': hashlib.sha256(self.engine.read_bytes()).hexdigest(),
            'source_patch_sha256': hashlib.sha256(self.patch.read_bytes()).hexdigest(),
        }
        self.provenance.write_text(json.dumps(self.record))

    def build(self):
        return package(self.plugin, self.engine, self.provenance, self.patch)

    def test_deterministic_two_assembly_server_only_archive(self):
        first, lock = self.build()
        second, unchanged = self.build()
        self.assertEqual(first, second)
        self.assertEqual(lock, unchanged)
        self.assertFalse(lock['plugins'][0]['web_injection'])
        self.assertEqual(lock['plugins'][0]['sha256'], hashlib.sha256(first).hexdigest())
        with ZipFile(io.BytesIO(first)) as archive:
            self.assertEqual(archive.namelist(), ['meta.json', PLUGIN, ENGINE])
            self.assertEqual(archive.read(PLUGIN), self.plugin.read_bytes())
            self.assertEqual(archive.read(ENGINE), self.engine.read_bytes())
            meta = json.loads(archive.read('meta.json'))
            self.assertEqual((meta['guid'], meta['version'], meta['targetAbi']),
                             (GUID, VERSION, ABI))
            self.assertEqual(meta['assemblies'], [PLUGIN, ENGINE])
            self.assertIs(meta['autoUpdate'], False)
            self.assertEqual({x.date_time[:3] for x in archive.infolist()}, {(1980, 1, 1)})

    def test_unverified_patch_or_modified_engines_refused(self):
        for key in ('upstream_commit', 'upstream_version', 'variant', 'jellyfin_abi',
                    'plugin_sha256', 'engine_sha256', 'source_patch_sha256'):
            with self.subTest(key=key):
                record = dict(self.record)
                record[key] = 'wrong'
                self.provenance.write_text(json.dumps(record))
                with self.assertRaisesRegex(ExperienceError, 'mismatch'):
                    self.build()
        self.provenance.write_text(json.dumps(self.record))
        self.engine.write_bytes(b'bad-bytes')
        with self.assertRaisesRegex(ExperienceError, 'mismatch'):
            self.build()

    def test_valid_digest_provenance_cannot_authorize_embedded_browser_html(self):
        from test_clr_assets import fake_managed_assembly
        self.plugin.write_bytes(fake_managed_assembly([
            'RecoPlus.Plugin', 'Jellyfin.Plugin.RecoPlus.Web.configPage.html']))
        self.record['plugin_sha256'] = hashlib.sha256(self.plugin.read_bytes()).hexdigest()
        self.provenance.write_text(json.dumps(self.record))
        with self.assertRaisesRegex(ExperienceError, 'browser JS/HTML'):
            self.build()

    def test_forged_self_consistent_patch_is_refused(self):
        evil = self.root / 'unreviewed-patch.py'
        evil.write_text('fake browser safety transform')
        record = dict(self.record)
        record['source_patch_sha256'] = hashlib.sha256(evil.read_bytes()).hexdigest()
        self.provenance.write_text(json.dumps(record))
        with self.assertRaisesRegex(ExperienceError, 'mismatch'):
            package(self.plugin, self.engine, self.provenance, evil)

    def test_symlink_and_hardlink_rejected(self):
        link = self.root / 'reused-engine.dll'
        link.symlink_to(self.engine)
        with self.assertRaises(ExperienceError):
            package(self.plugin, link, self.provenance, self.patch)
        link.unlink()
        os.link(self.plugin, link)
        with self.assertRaises(ExperienceError):
            self.build()


if __name__ == '__main__':
    unittest.main()
