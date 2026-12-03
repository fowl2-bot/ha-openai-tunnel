"""Unit tests for the coordinator-owned offline release attestation gate."""
from pathlib import Path
import tempfile
import unittest
import zipfile
import json
import hashlib
from plugins.release_audit import check_je_attestation, ReleaseBlocked
from sso.experience.test_clr_assets import fake_managed_assembly


class ReleaseAuditTests(unittest.TestCase):
    def test_matching_source_assembly_and_manifest_accepted(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            patch=root/'patch.py'
            zip_file=root/'plugin.zip'
            manifest=root/'manifest.json'
            patch.write_bytes(b'patched source')
            dll=fake_managed_assembly(['Jellyfin.Plugin.JellyfinEnhanced.js.server-rules.json', 'Server.Plugin'])
            provenance={'assembly_sha256': hashlib.sha256(dll).hexdigest(),
                        'source_patch_sha256': hashlib.sha256(patch.read_bytes()).hexdigest(),
                        'upstream_commit': 'a'*40}
            with zipfile.ZipFile(zip_file, 'w') as archive:
                archive.writestr('Jellyfin.Plugin.JellyfinEnhanced.dll', dll)
                archive.writestr('meta.json', '{}')
                archive.writestr('source-provenance.json', json.dumps(provenance))
            catalog={'plugins':[{'slug':'jellyfin-enhanced',
                                 'sha256':hashlib.sha256(zip_file.read_bytes()).hexdigest(),
                                 'source_commit':'a'*40, 'web_injection':False,
                                 'variant':'reviewed-server-only'}]}
            manifest.write_text(json.dumps(catalog))
            self.assertEqual(check_je_attestation(manifest,patch,zip_file)['je_patch_sha256'],
                             provenance['source_patch_sha256'])
            # Even self-consistent provenance cannot make non-PE data safe.
            original_dll = dll
            with zipfile.ZipFile(zip_file, 'w') as archive:
                archive.writestr('Jellyfin.Plugin.JellyfinEnhanced.dll', b'not managed')
                archive.writestr('meta.json', '{}')
                archive.writestr('source-provenance.json',
                                 json.dumps({**provenance, 'assembly_sha256':
                                             hashlib.sha256(b'not managed').hexdigest()}))
            catalog['plugins'][0]['sha256'] = hashlib.sha256(zip_file.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(catalog))
            with self.assertRaisesRegex(ReleaseBlocked, 'browser resources'):
                check_je_attestation(manifest, patch, zip_file)
            with zipfile.ZipFile(zip_file, 'w') as archive:
                archive.writestr('Jellyfin.Plugin.JellyfinEnhanced.dll', original_dll)
                archive.writestr('meta.json', '{}')
                archive.writestr('source-provenance.json', json.dumps(provenance))
            catalog['plugins'][0]['sha256'] = hashlib.sha256(zip_file.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(catalog))
            patch.write_bytes(b'second patch')
            with self.assertRaisesRegex(ReleaseBlocked, 'predates current hardened source patch'):
                check_je_attestation(manifest,patch,zip_file)
            patch.write_bytes(b'patched source')
            catalog['plugins'][0]['web_injection']=True
            manifest.write_text(json.dumps(catalog))
            with self.assertRaisesRegex(ReleaseBlocked, 'server-only'):
                check_je_attestation(manifest,patch,zip_file)


if __name__ == '__main__':
    unittest.main()
