"""Synthetic ZIP fixtures; no actual TV, install, or personal files required."""

import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile

MODULE = Path(__file__).with_name('inspect_wgt.py')
spec = importlib.util.spec_from_file_location('inspect_wgt', MODULE)
inspector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inspector)

XML = '''<?xml version="1.0" encoding="UTF-8"?>
<widget xmlns="http://www.w3.org/ns/widgets" xmlns:tizen="http://tizen.org/ns/widgets"
        id="http://jellyfin.org/Jellyfin" version="0.1.0">
  <access origin="*" subdomains="true"/>
  <content src="index.html"/>
  <tizen:application id="AprZAARz4r.Jellyfin" required_version="2.3" />
  <tizen:privilege name="http://tizen.org/privilege/tv.inputdevice" />
</widget>'''


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / 'sample.wgt'

    def package(self, *files, manifest=XML):
        with zipfile.ZipFile(self.path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('config.xml', manifest)
            archive.writestr('index.html', '<html><body>Test content</body></html>')
            for name, contents in files:
                archive.writestr(name, contents)

    def test_metadata_is_offline_and_no_compatibility_claim_without_target(self):
        self.package()
        info = inspector.inspect_package(self.path)
        self.assertEqual(info['minimum_tizen_api'], '2.3')
        self.assertEqual(info['minimum_api_satisfied'], None)
        self.assertEqual(info['app_id'], 'AprZAARz4r.Jellyfin')
        self.assertEqual(len(info['sha256']), 64)
        self.assertIn('http://tizen.org/privilege/tv.inputdevice', info['privileges'])
        self.assertTrue(any('wildcard' in warning for warning in info['warnings']))
        self.assertTrue(any('does not authenticate' in warning for warning in info['warnings']))

    def test_reject_incompatible_minimum(self):
        self.package(manifest=XML.replace('required_version="2.3"', 'required_version="7.0"'))
        info = inspector.inspect_package(self.path, '6.0')
        self.assertFalse(info['minimum_api_satisfied'])
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(inspector.main([str(self.path), '--target-tizen', '6.0']), 1)

    def test_accept_minimum_but_not_claim_real_runtime_compatibility(self):
        self.package()
        self.assertTrue(inspector.inspect_package(self.path, '6.0')['minimum_api_satisfied'])

    def test_missing_manifest(self):
        with zipfile.ZipFile(self.path, 'w') as archive:
            archive.writestr('index.html', '<html/>')
        with self.assertRaisesRegex(inspector.PackageError, 'Missing Tizen'):
            inspector.inspect_package(self.path)

    def test_missing_html(self):
        with zipfile.ZipFile(self.path, 'w') as archive:
            archive.writestr('config.xml', XML)
        with self.assertRaisesRegex(inspector.PackageError, 'entrypoint'):
            inspector.inspect_package(self.path)

    def test_reject_traversal_and_symlink(self):
        self.package(('../escape.txt', 'evil'))
        with self.assertRaisesRegex(inspector.PackageError, 'Unsafe'):
            inspector.inspect_package(self.path)
        import stat
        link = zipfile.ZipInfo('evil-link')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.package(('unused.txt', 'ok'))
        with zipfile.ZipFile(self.path, 'a') as archive:
            archive.writestr(link, 'index.html')
        with self.assertRaisesRegex(inspector.PackageError, 'Symlink'):
            inspector.inspect_package(self.path)

    def test_reject_duplicate_path(self):
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore', message='Duplicate name:')
            self.package(('index.html', '<body>duplicate</body>'))
        with self.assertRaisesRegex(inspector.PackageError, 'Duplicate'):
            inspector.inspect_package(self.path)

    def test_reject_bad_manifest(self):
        self.package(manifest='<bad>')
        with self.assertRaisesRegex(inspector.PackageError, 'Invalid Tizen'):
            inspector.inspect_package(self.path)

    def test_reject_high_compression_ratio(self):
        self.package(('bomb.txt', 'A' * 1_100_000))
        with self.assertRaisesRegex(inspector.PackageError, 'compression ratio'):
            inspector.inspect_package(self.path)

    def test_reject_non_wgt(self):
        self.path.write_bytes(b'not an archive')
        with self.assertRaisesRegex(inspector.PackageError, 'Not a readable'):
            inspector.inspect_package(self.path)


if __name__ == '__main__':
    unittest.main()
