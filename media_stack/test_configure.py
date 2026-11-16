"""Startup provisioning option, status and fail-closed regression tests."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import configure


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.data = root / "data"
        self.data.mkdir()
        self.options = self.data / "options.json"
        status = self.data / "status" / "provisioning.json"
        self.data_patch = patch.multiple(configure, DATA=self.data, OPTIONS=self.options, STATUS=status)
        self.data_patch.start()
        self.addCleanup(self.data_patch.stop)
        self.env_patch = patch.dict(os.environ, {}, clear=True)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def test_docker_without_supervisor_options_does_not_apply(self):
        self.assertFalse(configure.enabled())
        self.assertEqual(configure.main(), 0)
        self.assertEqual(json.loads(configure.STATUS.read_text()), {"status": "disabled"})

    def test_supervisor_option_controls_provisioning(self):
        self.options.write_text('{"auto_configure": true}')
        self.assertTrue(configure.enabled())
        self.options.write_text('{"auto_configure": false}')
        self.assertFalse(configure.enabled())

    def test_ci_environment_override_is_explicit_and_strict(self):
        self.options.write_text('{"auto_configure": false}')
        os.environ["MEDIA_STACK_AUTO_CONFIGURE"] = "true"
        self.assertTrue(configure.enabled())
        os.environ["MEDIA_STACK_AUTO_CONFIGURE"] = "invalid"
        with self.assertRaisesRegex(ValueError, "must be true or false"):
            configure.enabled()

    def test_unexpected_supervisor_option_type_rejected(self):
        for bad in ('{"auto_configure": "true"}', '{"auto_configure": 1}'):
            self.options.write_text(bad)
            with self.assertRaisesRegex(ValueError, "must be boolean"):
                configure.enabled()

    def test_status_is_atomic_and_contains_no_credentials(self):
        configure.status("waiting")
        configure.status("complete")
        self.assertEqual(json.loads(configure.STATUS.read_text()), {"status": "complete"})
        self.assertEqual(list(configure.STATUS.parent.iterdir()), [configure.STATUS])

    def test_status_refuses_symlink(self):
        outside = self.data / "outside"
        outside.write_text("must not change")
        configure.STATUS.parent.mkdir()
        configure.STATUS.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "symlinked"):
            configure.status("waiting")
        self.assertEqual(outside.read_text(), "must not change")


if __name__ == "__main__":
    unittest.main()
