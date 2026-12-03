"""Pin guards for server-only JE patch; actual pinned build runs in CI."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from patch_je_server_only import CHANGES, PatchError, patch_root


class PatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for rel, replacements in CHANGES.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('\n'.join(pair[0] for pair in replacements))

    def test_all_injection_paths_patched_exactly_once(self):
        self.assertEqual(patch_root(self.root, verify_commit=False), 6)
        for rel, replacements in CHANGES.items():
            text = (self.root / rel).read_text()
            for before, after in replacements:
                self.assertNotIn(before, text)
                self.assertIn(after, text)
        with self.assertRaises(PatchError):
            patch_root(self.root, verify_commit=False)

    def test_unrecognized_source_never_partially_mutates(self):
        file = self.root / 'Jellyfin.Plugin.JellyfinEnhanced/Services/StartupService.cs'
        file.write_text('different upstream')
        before = (self.root / 'Jellyfin.Plugin.JellyfinEnhanced/PluginServiceRegistrator.cs').read_text()
        with self.assertRaises(PatchError):
            patch_root(self.root, verify_commit=False)
        self.assertEqual((self.root / 'Jellyfin.Plugin.JellyfinEnhanced/PluginServiceRegistrator.cs').read_text(), before)

    def test_checkout_commit_guard(self):
        with self.assertRaises(Exception):
            patch_root(self.root)


if __name__ == '__main__':
    unittest.main()
