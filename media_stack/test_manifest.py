"""HAOS port defaults must match the native dashboard launch links."""
import pathlib
import re
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import dashboard

HERE = pathlib.Path(__file__).resolve().parent


class ManifestTests(unittest.TestCase):
    def test_all_six_host_ports_published_by_default(self):
        config = (HERE / "config.yaml").read_text(encoding="utf-8")
        match = re.search(r"(?m)^ports:\s*\n(.*?)(?=^ports_description:)", config, re.S | re.M)
        self.assertIsNotNone(match, "Missing app ports section")
        declared = re.findall(r"(?m)^  (\d+)/tcp: (\d+)\s*$", match.group(1))
        expected = {str(port) for _, port in dashboard.SERVICES}
        self.assertEqual({inside for inside, _ in declared}, expected)
        self.assertEqual({outside for _, outside in declared}, expected)
        self.assertEqual(len(declared), 6)
        self.assertTrue(all(inside == outside for inside, outside in declared))


if __name__ == "__main__":
    unittest.main()
