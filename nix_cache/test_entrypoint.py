"""Host-only tests for the public key role configuration."""
import base64
import struct
import unittest

from entrypoint import render, canonical_key


def key(byte):
    blob = struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32) + bytes([byte]) * 32
    return "ssh-ed25519 " + base64.b64encode(blob).decode()


class ConfigTests(unittest.TestCase):
    def test_separate_forced_commands(self):
        config = render({"read_keys": [key(1) + " reader"], "publisher_keys": [key(2)]})
        self.assertEqual(config.splitlines(), [
            'restrict,command="/usr/local/bin/cache-serve read 15" ' + key(1),
            'restrict,command="/usr/local/bin/cache-serve publish 15" ' + key(2),
        ])

    def test_injected_options_and_newline_rejected(self):
        for raw in ('command="sh" ' + key(1), key(1) + "\n" + key(2),
                    "ssh-rsa AAAA", "ssh-ed25519 AAAA"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                canonical_key(raw)

    def test_duplicate_roles_rejected(self):
        with self.assertRaises(ValueError):
            render({"read_keys": [key(1)], "publisher_keys": [key(1) + " comment"]})

    def test_bad_options_and_empty_keys_rejected(self):
        for opts in ({}, {"read_keys": key(1)}, {"read_keys": [key(1)], "min_free_gib": True},
                     {"publisher_keys": [key(1)], "min_free_gib": 0}):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                render(opts)


if __name__ == "__main__":
    unittest.main()
