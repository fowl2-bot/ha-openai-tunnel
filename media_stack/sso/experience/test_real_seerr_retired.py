"""Host-only negative tests for obsolete, unactivated Seerr 3.0 runner."""
import os
import pathlib
import subprocess
import sys
import unittest
from unittest.mock import patch

from je_seerr import ExperienceError
import real_seerr


class RetiredNativeSeerrRunnerTests(unittest.TestCase):
    def test_replacement_native_runner_requires_disposable_opt_in(self):
        # The 3.1 native runner replaces the retired 3.0 entrypoint.
        # Without explicit opt-in, refuse before reading credentials or HTTP.
        with patch.dict(os.environ, {}, clear=True), \
                patch.object(real_seerr, 'private_secret') as secret, \
                patch.object(real_seerr, 'request') as request:
            with self.assertRaisesRegex(ExperienceError, 'disposable-only'):
                real_seerr.main(pathlib.Path('/does-not-exist'))
            secret.assert_not_called()
            request.assert_not_called()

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
                                env={k: v for k, v in os.environ.items()
                                     if k != 'MEDIA_EXPERIENCE_DISPOSABLE'},
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertIn('disposable-only', result.stderr)
        self.assertNotIn('Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()
