"""Offline fail-closed staging checks; no TV commands or network calls."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name('prepare-offline.sh')


class StagingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.blocked_gh_marker = self.dir / 'network-requested'
        fakebin = self.dir / 'bin'
        fakebin.mkdir()
        gh = fakebin / 'gh'
        gh.write_text('#!/bin/sh\n: > "' + str(self.blocked_gh_marker) + '"\nexit 99\n')
        gh.chmod(0o755)
        self.env = {**os.environ, 'PATH': str(fakebin) + ':' + os.environ['PATH']}

    def command(self, folder, *args):
        return subprocess.run(['bash', str(SCRIPT), str(folder), *args],
                              env=self.env, text=True, capture_output=True, timeout=20)

    def test_offline_missing_cache_fails_without_network(self):
        result = self.command(self.dir / 'fresh', '--offline')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Offline mode', result.stderr)
        self.assertFalse(self.blocked_gh_marker.exists())

    def test_reject_directory_symlink_without_network(self):
        actual = self.dir / 'actual'
        actual.mkdir()
        alias = self.dir / 'alias'
        alias.symlink_to(actual, target_is_directory=True)
        result = self.command(alias, '--offline')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('symlink destination', result.stderr)
        self.assertFalse(self.blocked_gh_marker.exists())

    def test_reject_artifact_symlink_without_network(self):
        folder = self.dir / 'cache'
        folder.mkdir()
        (folder / 'Apps2Samsung.Cli-v3.3.1-linux-x64.tar.gz').symlink_to('/etc/hosts')
        result = self.command(folder, '--offline')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('symlink artifact', result.stderr)
        self.assertFalse(self.blocked_gh_marker.exists())

    def test_cached_wrong_digest_fails_without_network(self):
        folder = self.dir / 'cache'
        folder.mkdir()
        (folder / 'Apps2Samsung.Cli-v3.3.1-linux-x64.tar.gz').write_text('tampered')
        result = self.command(folder, '--offline')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Refusing to replace', result.stderr)
        self.assertFalse(self.blocked_gh_marker.exists())

    def test_invalid_flags_fails_closed(self):
        result = self.command(self.dir / 'fresh', '--install')
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.blocked_gh_marker.exists())


if __name__ == '__main__':
    unittest.main()
