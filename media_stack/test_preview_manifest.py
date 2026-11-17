"""Ensure the HA-integrated preview never publishes raw authentication bypass ports."""
from pathlib import Path
import re
import unittest

MANIFEST = Path(__file__).resolve().parent.parent / 'media_stack_sso/config.yaml'


class PreviewManifestTests(unittest.TestCase):
    def test_all_six_native_ports_closed_by_default(self):
        source = MANIFEST.read_text(encoding='utf-8')
        ports = re.findall(r'(?m)^  (\d+)/tcp: (\S+)$',
                           source.split('ports_description:')[0].split('ports:')[1])
        self.assertEqual(len(ports), 6)
        self.assertEqual({int(number) for number, _ in ports},
                         {5055, 8096, 8989, 7878, 9696, 8080})
        self.assertTrue(all(value == 'null' for _, value in ports))

    def test_ha_ingress_requires_administrator(self):
        source = MANIFEST.read_text(encoding='utf-8')
        self.assertIn('panel_admin: true', source)
        self.assertIn('ingress: true', source)
        self.assertIn('ingress_port: 8099', source)
        self.assertIn('slug: media_stack_sso', source)
        self.assertIn('haos-media-stack-{arch}', source)


if __name__ == '__main__':
    unittest.main()
