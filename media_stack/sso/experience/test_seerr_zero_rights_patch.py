"""Host-only tests of an UNDEPLOYED Seerr v3.5.2 source-patch contract."""
import unittest

from je_seerr import ExperienceError
from verify_seerr_zero_rights_patch import (
    DEFAULT, ZERO, PATHS, PATCH_FILE, expected_edit, assert_exact_patch_edits, source_attestation)


class SeerrSourcePatchTests(unittest.TestCase):
    def test_exact_source_patch_only_alters_six_default_grants(self):
        patch = PATCH_FILE.read_text()
        self.assertEqual(sum(x.startswith('-') and x[1:].strip() == DEFAULT for x in patch.splitlines()), 6)
        self.assertEqual(sum(x.startswith('+') and x[1:].strip() == ZERO for x in patch.splitlines()), 6)
        self.assertEqual(patch.count('--- a/server/routes/'), 2)
        self.assertEqual(patch.count('+++ b/server/routes/'), 2)
        self.assertNotIn('-permissions: Permission.ADMIN,', patch)
        self.assertNotIn('+permissions: Permission.ADMIN,', patch)

    def test_unpinned_or_missing_archive_is_refused(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'not-source.tar.gz'
            with self.assertRaises(ExperienceError):
                source_attestation(file)
            file.write_bytes(b'not the pinned source archive')
            with self.assertRaisesRegex(ExperienceError, 'NOT pinned'):
                source_attestation(file)

    def test_original_owner_bootstrap_preserved_and_new_users_zero(self):
        for path in PATHS:
            original = ('new User({\n'+DEFAULT+'\n});\n') * 3
            if path.endswith('/auth.ts'):
                original += 'permissions: Permission.ADMIN,\n' * 2
            revised = expected_edit(path, original)
            self.assertTrue(assert_exact_patch_edits(path, original, revised))

    def test_fail_closed_if_upstream_creation_surface_changes(self):
        original = DEFAULT + '\n' + DEFAULT + '\n'
        for path in PATHS:
            with self.subTest(path=path), self.assertRaises(ExperienceError):
                expected_edit(path, original)

    def test_fail_closed_if_patch_mutates_bootstrap_or_other_fields(self):
        original = DEFAULT + '\n' + DEFAULT + '\n' + DEFAULT + '\n'
        path = 'server/routes/user/index.ts'
        expected = expected_edit(path, original)
        with self.assertRaisesRegex(ExperienceError, 'Unreviewed'):
            assert_exact_patch_edits(path, original, expected + '// unreviewed additional change\n')


if __name__ == '__main__':
    unittest.main()
