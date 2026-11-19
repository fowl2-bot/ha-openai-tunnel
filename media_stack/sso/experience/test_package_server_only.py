"""Deterministic ZIP / 2.6 lock checks, without building .NET or touching HAOS."""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from je_seerr import ExperienceError
from test_clr_assets import fake_managed_assembly
from package_server_only import COMMIT, VERSION, DLL, ABI, VARIANT, GUID, package, read_regular, write_bundle, ARCHIVE


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.binary = self.root / DLL
        self.binary.write_bytes(fake_managed_assembly(['JE.server.status-vocabulary.json']))
        self.patchfile = self.root / 'patch.py'
        self.patchfile.write_text('synthetic source patch')
        self.proof = self.root / 'provenance.json'
        self.details = {
            'upstream_commit': COMMIT, 'upstream_version': VERSION, 'jellyfin_abi': '12.4',
            'variant': VARIANT, 'assembly_sha256': hashlib.sha256(self.binary.read_bytes()).hexdigest(),
            'source_patch_sha256': hashlib.sha256(self.patchfile.read_bytes()).hexdigest(),
        }
        self.proof.write_text(json.dumps(self.details))

    def test_repeated_builds_are_byte_identical_and_offline_manager_compatible(self):
        first, manifest = package(self.binary, self.proof, self.patchfile)
        second, new = package(self.binary, self.proof, self.patchfile)
        self.assertEqual(first, second)
        self.assertEqual(manifest, new)
        with ZipFile(io.BytesIO(first)) as archive:
            self.assertEqual(archive.namelist(), ['meta.json', DLL])
            self.assertEqual(archive.read(DLL), self.binary.read_bytes())
            meta = json.loads(archive.read('meta.json'))
            self.assertEqual((meta['guid'], meta['version'], meta['targetAbi']),
                             (GUID, VERSION, ABI))
            self.assertFalse(meta['autoUpdate'])
            self.assertTrue(all((i.date_time[:3] == (1980, 1, 1) and
                                 (i.external_attr >> 16) == 0o100644)
                                for i in archive.infolist()))
        self.assertFalse(manifest['plugins'][0]['web_injection'])
        self.assertEqual(manifest['plugins'][0]['sha256'], hashlib.sha256(first).hexdigest())

    def test_unpinned_binary_or_source_patch_cannot_be_packaged(self):
        for field, bad in [('variant', 'official-upstream'), ('upstream_commit', '0' * 40),
                           ('assembly_sha256', 'f' * 64),
                           ('source_patch_sha256', 'f' * 64),
                           ('jellyfin_abi', '12.2'), ('upstream_version', '12.0.0.0')]:
            proof = dict(self.details)
            proof[field] = bad
            self.proof.write_text(json.dumps(proof))
            with self.subTest(field=field), self.assertRaises(ExperienceError):
                package(self.binary, self.proof, self.patchfile)
        self.proof.write_text(json.dumps(self.details))
        self.binary.write_bytes(b'not a dotnet file')
        self.details['assembly_sha256'] = hashlib.sha256(self.binary.read_bytes()).hexdigest()
        self.proof.write_text(json.dumps(self.details))
        with self.assertRaisesRegex(ExperienceError, 'managed assembly'):
            package(self.binary, self.proof, self.patchfile)

    def test_valid_digest_provenance_cannot_authorize_embedded_browser_js(self):
        # A SHA/provenance record alone is not a security audit: a malicious
        # or stale compiler output can carry dangerous embedded Web assets.
        from test_clr_assets import fake_managed_assembly
        self.binary.write_bytes(fake_managed_assembly([
            'JE.server.status-vocabulary.json', 'Jellyfin.Plugin.JellyfinEnhanced.Web.admin.js']))
        self.details['assembly_sha256'] = hashlib.sha256(self.binary.read_bytes()).hexdigest()
        self.proof.write_text(json.dumps(self.details))
        with self.assertRaisesRegex(ExperienceError, 'browser JS/HTML'):
            package(self.binary, self.proof, self.patchfile)

    def test_bundle_pair_is_private_complete_and_never_overwrites(self):
        packed, lock = package(self.binary, self.proof, self.patchfile)
        directory = self.root / 'publish'
        directory.mkdir()
        target, manifest = write_bundle(directory, ARCHIVE, packed, 'lock.json', lock)
        self.assertEqual(target.read_bytes(), packed)
        self.assertEqual(json.loads(manifest.read_text())['plugins'][0]['archive'], str(target))
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertEqual(manifest.stat().st_mode & 0o777, 0o600)
        original = target.read_bytes()
        with self.assertRaisesRegex(ExperienceError, 'replace'):
            write_bundle(directory, ARCHIVE, b'new', 'lock.json', lock)
        self.assertEqual(target.read_bytes(), original)
        manifest.unlink()
        with self.assertRaisesRegex(ExperienceError, 'replace'):
            write_bundle(directory, ARCHIVE, b'new', 'lock.json', lock)
        target.unlink()
        manifest.symlink_to(self.proof)
        with self.assertRaisesRegex(ExperienceError, 'replace'):
            write_bundle(directory, ARCHIVE, b'new', 'lock.json', lock)
        self.assertFalse(target.exists())
        self.assertEqual(manifest.resolve(), self.proof)

    def test_rejects_symlink_and_hardlink_build_inputs(self):
        link = self.root / 'linked.dll'
        link.symlink_to(self.binary)
        with self.assertRaises(ExperienceError):
            package(link, self.proof, self.patchfile)
        link.unlink()
        os.link(self.binary, link)
        with self.assertRaises(ExperienceError):
            package(self.binary, self.proof, self.patchfile)


if __name__ == '__main__':
    unittest.main()
