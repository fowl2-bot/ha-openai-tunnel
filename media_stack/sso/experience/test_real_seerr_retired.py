"""Host-only negative tests for obsolete, unactivated Seerr 3.0 runner."""
import pathlib
import subprocess
import sys
import unittest

from je_seerr import ExperienceError
import real_seerr


class RetiredNativeSeerrRunnerTests(unittest.TestCase):
    def test_main_fails_before_any_backend_http_or_import_even_disposable(self):
        # The module no longer imports HTTP, file readers, auth or Seerr
        # provisioning functions at all; even an explicit disposable flag
        # cannot resurrect the obsolete account-import logic.
        self.assertFalse(hasattr(real_seerr, 'request'))
        self.assertFalse(hasattr(real_seerr, 'link_profiles'))
        self.assertFalse(hasattr(real_seerr, 'private_secret'))
        with self.assertRaisesRegex(ExperienceError, 'RETIRED'):
            real_seerr.main(pathlib.Path('/does-not-exist'))

    def test_legacy_profile_apply_cli_refuses_before_reading_secrets(self):
        runner = pathlib.Path(real_seerr.__file__).with_name('profile_seerr.py')
        result = subprocess.run([sys.executable, '-B', str(runner),
                                 '--profiles-file', '/intentionally-missing/profiles.json',
                                 '--seerr-key-file', '/intentionally-missing/key',
                                 '--jellyfin-admin-password-file', '/intentionally-missing/admin',
                                 '--apply-disposable'],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn('RETIRED', result.stderr)
        self.assertNotIn('Traceback', result.stderr)

    def test_legacy_shell_launcher_has_early_unconditional_guard(self):
        script = pathlib.Path(real_seerr.__file__).with_name('docker-jellyfin.sh')
        lines = script.read_text().splitlines()
        first_actions = '\n'.join(lines[:16])
        self.assertIn('exit 2', first_actions)
        self.assertIn('RETIRED', first_actions)
        self.assertNotIn('mktemp', '\n'.join(lines[:4]))

    def test_legacy_cli_fails_before_opening_any_fixture(self):
        runner = pathlib.Path(real_seerr.__file__).resolve()
        result = subprocess.run([sys.executable, '-B', str(runner),
                                 '/intentionally-absent-private-fixture'],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn('RETIRED', result.stderr)
        self.assertNotIn('Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()
