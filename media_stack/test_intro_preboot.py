"""Fail-closed TheIntroDB gate, independent of Docker/Jellyfin."""
import json
from pathlib import Path
import tempfile
import unittest
from plugins import runtime


class IntroPrebootTests(unittest.TestCase):
    def test_fresh_restart_and_invalid_selection_rejected_before_mutation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / 'bundles.json'
            bundle.write_text(json.dumps({'server_abi': '12.4.0.0', 'plugins': [
                {'slug': 'theintrodb', 'guid': 'c9e41b95-63e4-45e2-9db6-b83df21ae5e7',
                 'version': '1.3.1.0', 'target_abi': '12.0.0.0',
                 'sha256': 'a'*64, 'web_injection': False,
                 'archive': str(root / 'unused.zip')}]}))
            options = root / 'options.json'
            for requested in (['theintrodb'], ['theintrodb'], ['theintrodb', 'unknown']):
                options.write_text(json.dumps({'plugins': requested}))
                for command in ('plan', 'apply', 'verify'):
                    with self.subTest(requested=requested, command=command):
                        with self.assertRaises(runtime.PluginError):
                            runtime.run(command, options, bundle, data=root / 'data')
                        self.assertFalse((root / 'data').exists())


if __name__ == '__main__':
    unittest.main()
