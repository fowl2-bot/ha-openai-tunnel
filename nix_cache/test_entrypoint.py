"""Host-only tests for the public key role configuration."""
import base64
import struct
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch
import unittest

from entrypoint import render, canonical_key, verify_external_store, prepare_store, allow_store_traversal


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


class StorageTests(unittest.TestCase):
    DATA_MOUNT = "10 1 8:8 /supervisor/addons/data/local_nix_cache /data rw - ext4 /dev/sda8 rw"
    CACHE_MOUNT = "11 10 0:97 /@nix-cache /data/cache rw - btrfs /dev/sdb1 rw"

    def verify(self, *lines):
        return verify_external_store("\n".join(lines), Path("/data"), Path("/data/cache"))

    def test_dedicated_nested_mount(self):
        self.verify(self.DATA_MOUNT, self.CACHE_MOUNT)

    def test_missing_or_wrong_mount_rejected(self):
        for mount in ("", self.CACHE_MOUNT.replace("/@nix-cache", "/@library"),
                      self.CACHE_MOUNT.replace("/dev/sdb1", "/dev/sda8"),
                      self.CACHE_MOUNT.replace("0:97", "8:8"),
                      self.CACHE_MOUNT.replace("rw -", "ro -"),
                      self.CACHE_MOUNT.replace("btrfs", "ext4"),
                      self.CACHE_MOUNT + "\n" + self.CACHE_MOUNT):
            with self.subTest(mount=mount), self.assertRaises(ValueError):
                self.verify(self.DATA_MOUNT, mount)

    def test_missing_external_mount_does_not_create_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            with patch("entrypoint.os.chown") as chown:
                with self.assertRaises(ValueError):
                    prepare_store({}, data, "")
                chown.assert_not_called()
                self.assertFalse((data / "cache").exists())

    def test_explicit_private_test_store(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            with patch("entrypoint.os.chown") as chown:
                store = prepare_store({"require_external_store": False}, data, "")
                chown.assert_called_once()
                self.assertEqual(store, data / "cache")
                self.assertEqual(store.stat().st_mode & 0o777, 0o700)

    def test_symlink_and_non_boolean_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            (data / "cache").symlink_to(data)
            with patch("entrypoint.os.chown") as chown:
                with self.assertRaises(ValueError):
                    prepare_store({"require_external_store": False}, data, "")
                with self.assertRaises(ValueError):
                    prepare_store({"require_external_store": "false"}, data, "")
                chown.assert_not_called()


class DataTraversalTests(unittest.TestCase):
    def test_private_root_directory_gets_execute_only(self):
        import stat
        data = Mock()
        data.lstat.return_value = Mock(st_mode=stat.S_IFDIR | 0o700, st_uid=0)
        allow_store_traversal(data)
        data.chmod.assert_called_once_with(0o701)

    def test_existing_traversal_is_preserved(self):
        import stat
        data = Mock()
        data.lstat.return_value = Mock(st_mode=stat.S_IFDIR | 0o755, st_uid=0)
        allow_store_traversal(data)
        data.chmod.assert_not_called()

    def test_wrong_owner_or_symlink_fails(self):
        import stat
        for mode, uid in ((stat.S_IFDIR | 0o700, 10001), (stat.S_IFLNK | 0o777, 0)):
            data = Mock()
            data.lstat.return_value = Mock(st_mode=mode, st_uid=uid)
            with self.assertRaises(ValueError):
                allow_store_traversal(data)
            data.chmod.assert_not_called()


if __name__ == "__main__":
    unittest.main()
