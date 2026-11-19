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
from package_server_only import COMMIT, VERSION, DLL, ABI, VARIANT, GUID, package, read_regular


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.binary = self.root / DLL
        self.binary.write_bytes(b'MZ' + b'Fake synthetic PE payload for testing')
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
        with self.assertRaisesRegex(ExperienceError, 'PE assembly'):
            package(self.binary, self.proof, self.patchfile)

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
