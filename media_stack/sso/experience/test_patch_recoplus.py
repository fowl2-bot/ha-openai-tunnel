import tempfile
from pathlib import Path
import unittest

from patch_recoplus_server_only import CHANGES, PatchError, patch


class RecoPatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for rel, rules in CHANGES.items():
            target = self.root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('\n'.join(before for before, _ in rules))

    def test_server_only_patch_removes_client_hooks(self):
        self.assertEqual(patch(self.root, verify_commit=False), 4)
        for relative, rules in CHANGES.items():
            current = (self.root / relative).read_text()
            for before, after in rules:
                self.assertNotIn(before, current)
                self.assertIn(after, current)
        with self.assertRaises(PatchError):
            patch(self.root, verify_commit=False)

    def test_changed_upstream_refused_before_any_write(self):
        target = self.root / 'src/Jellyfin.Plugin.RecoPlus/Api/RecoController.cs'
        target.write_text('unexpected source')
        unchanged = self.root / 'src/Jellyfin.Plugin.RecoPlus/Plugin.cs'
        old = unchanged.read_text()
        with self.assertRaises(PatchError):
            patch(self.root, verify_commit=False)
        self.assertEqual(unchanged.read_text(), old)

    def test_refuses_unpinned_tree(self):
        with self.assertRaises(PatchError):
            patch(self.root)


if __name__ == '__main__':
    unittest.main()
