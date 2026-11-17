"""Test bootstrap without running Docker or modifying a HAOS installation."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bootstrap


HERE = Path(__file__).resolve().parent


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.data = root / "data"
        self.media = root / "media"
        self.env = {
            **os.environ,
            "MEDIA_STACK_DATA_DIR": str(self.data),
            "MEDIA_STACK_MEDIA_ROOT": str(self.media),
        }

    def run_bootstrap(self, success=True):
        result = subprocess.run(
            [sys.executable, str(HERE / "bootstrap.py")],
            text=True, capture_output=True, env=self.env,
        )
        if success and result.returncode != 0:
            self.fail(result.stderr)
        return result

    def test_creates_six_app_directories_and_media_paths(self):
        self.run_bootstrap()
        for name in ("sonarr", "radarr", "prowlarr", "qbittorrent", "jellyfin", "seerr"):
            self.assertTrue((self.data / name).is_dir())
            self.assertEqual((self.data / name).stat().st_mode & 0o7777, 0o700)
        for path in ("movies", "tv", "downloads"):
            self.assertTrue((self.media / path).is_dir())
        self.assertEqual(self.media.stat().st_mode & 0o7777, 0o2775)
        self.assertEqual((self.data / "status").stat().st_mode & 0o777, 0o755)
        self.assertEqual((self.data / "internal").stat().st_mode & 0o777, 0o700)

    def test_requires_persistent_media_mount_not_root_overlay(self):
        mountinfo = Path(self.tmp.name) / "mountinfo"
        overlay = "20 1 0:23 / / rw,relatime - overlay overlay rw\n"
        mountinfo.write_text(overlay)
        with self.assertRaisesRegex(RuntimeError, "Persistent media volume must be mounted"):
            bootstrap.require_mounted_media(Path("/media/media-stack"), mountinfo)
        for mount_point in ("/media", "/media/media-stack"):
            mountinfo.write_text(overlay + f"21 20 0:42 / {mount_point} rw - ext4 /dev/disk rw\n")
            bootstrap.require_mounted_media(Path("/media/media-stack"), mountinfo)
        mountinfo.write_text(overlay + "21 20 0:42 / /data rw - ext4 /dev/disk rw\n")
        with self.assertRaisesRegex(RuntimeError, "Persistent media volume must be mounted"):
            bootstrap.require_mounted_media(Path("/media/media-stack"), mountinfo)

    def test_preserves_existing_media_permissions(self):
        movies = self.media / "movies"
        movies.mkdir(parents=True)
        movies.chmod(0o700)
        self.run_bootstrap()
        self.assertEqual(movies.stat().st_mode & 0o7777, 0o700)
        for name in ("tv", "downloads"):
            self.assertTrue((self.media / name).is_dir())

    def test_upgrades_only_exact_legacy_media_parent_layout(self):
        self.media.mkdir()
        for name in ("downloads", "movies", "tv"):
            child = self.media / name
            child.mkdir()
            child.chmod(0o2775)
        original = self.media / "movies" / "keep.mkv"
        original.write_bytes(b"untouched")
        self.media.chmod(0o750)
        with (patch.object(bootstrap.os, "geteuid", return_value=0),
              patch.object(bootstrap.os, "chown") as chown):
            self.assertTrue(bootstrap.migrate_legacy_media_parent(
                self.media, legacy_uid=os.getuid(), legacy_gid=os.getgid(),
                media_gid=os.getgid()))
            chown.assert_called_once_with(self.media, 0, bootstrap.GROUP)
        self.assertEqual(self.media.stat().st_mode & 0o7777, 0o2775)
        self.assertEqual(original.read_bytes(), b"untouched")
        self.assertTrue(all((self.media / n).stat().st_mode & 0o7777 == 0o2775
                            for n in ("downloads", "movies", "tv")))

    def test_does_not_change_user_managed_media_root(self):
        self.media.mkdir()
        self.media.chmod(0o750)
        # Similar-looking parent but not the original app-created children.
        (self.media / "downloads").mkdir()
        with patch.object(bootstrap.os, "chown") as chown:
            self.assertFalse(bootstrap.migrate_legacy_media_parent(
                self.media, legacy_uid=os.getuid(), legacy_gid=os.getgid(),
                media_gid=os.getgid()))
        chown.assert_not_called()
        self.assertEqual(self.media.stat().st_mode & 0o7777, 0o750)

    def test_refuses_media_parent_symlink(self):
        outside = Path(self.tmp.name) / "external"
        outside.mkdir()
        self.media.symlink_to(outside, target_is_directory=True)
        result = self.run_bootstrap(success=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symlink", result.stderr.lower())
        self.assertEqual(list(outside.iterdir()), [])

    def test_existing_service_data_directory_is_restricted_on_restart(self):
        # Old images used group-readable 2770 directories; tighten them on
        # upgrades without changing their contents or the owning account.
        original = self.data / "sonarr"
        original.mkdir(parents=True)
        original.chmod(0o2770)
        marker = original / "private-config.xml"
        marker.write_text("existing config")
        self.run_bootstrap()
        self.assertEqual(original.stat().st_mode & 0o7777, 0o700)
        self.assertEqual(marker.read_text(), "existing config")

    def test_creates_separate_random_keys_once_without_logging(self):
        output = self.run_bootstrap()
        paths = [
            self.data / "internal" / f"{name}.key"
            for name in ("sonarr", "radarr", "prowlarr")
        ]
        values = [path.read_text().strip() for path in paths]
        self.assertEqual(len(set(values)), 3)
        self.assertTrue(all(len(v) == 64 for v in values))
        self.assertTrue(all(v not in output.stdout + output.stderr for v in values))
        self.run_bootstrap()
        self.assertEqual(values, [p.read_text().strip() for p in paths])

    def test_preserves_preexisting_app_configuration(self):
        self.run_bootstrap()
        config = self.data / "qbittorrent/qBittorrent/config/qBittorrent.conf"
        config.write_text("[Preferences]\nCustom=stay\n")
        self.run_bootstrap()
        self.assertEqual(config.read_text(), "[Preferences]\nCustom=stay\n")

    def test_new_qbittorrent_config_requires_local_auth(self):
        self.run_bootstrap()
        config = self.data / "qbittorrent/qBittorrent/config/qBittorrent.conf"
        self.assertIn("WebUI\\LocalHostAuth=false", config.read_text())

    def test_one_supervisor_password_initializes_all_web_credentials(self):
        chosen = "test-only-long-shared-password"
        self.data.mkdir()
        (self.data / "options.json").write_text(
            '{"auto_configure": true, "admin_password": "' + chosen + '"}'
        )
        result = self.run_bootstrap()
        self.assertNotIn(chosen, result.stdout + result.stderr)
        for name in ("jellyfin.admin-password", "arr.admin-password", "qbittorrent.password"):
            file = self.data / "internal" / name
            self.assertEqual(file.read_text().strip(), chosen)
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        (self.data / "options.json").write_text(
            '{"auto_configure": true, "admin_password": "different-long-password-value"}'
        )
        self.run_bootstrap()
        self.assertEqual(
            (self.data / "internal/jellyfin.admin-password").read_text().strip(), chosen
        )

    def test_supervisor_options_private_after_bootstrap(self):
        self.data.mkdir()
        options = self.data / "options.json"
        options.write_text('{"auto_configure": true, "admin_password": "safe-passphrase-123456"}')
        options.chmod(0o644)
        self.run_bootstrap()
        self.assertEqual(options.stat().st_mode & 0o7777, 0o600)

    def test_refuses_symlinked_supervisor_options(self):
        self.data.mkdir()
        outside = Path(self.tmp.name) / "external-options"
        outside.write_text('{"auto_configure": true}')
        (self.data / "options.json").symlink_to(outside)
        result = self.run_bootstrap(success=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symlink", result.stderr.lower())
        self.assertEqual(outside.read_text(), '{"auto_configure": true}')

    def test_supervisor_password_length_and_format_validated(self):
        self.data.mkdir()
        for invalid in ("short", " leading-or-trailing-whitespace ", "a" * 513):
            (self.data / "options.json").write_text(
                __import__("json").dumps({"auto_configure": True, "admin_password": invalid})
            )
            result = self.run_bootstrap(success=False)
            self.assertNotEqual(result.returncode, 0)

    def test_fails_closed_on_unexpected_key_contents(self):
        self.run_bootstrap()
        key = self.data / "internal/sonarr.key"
        key.write_text("unsafe existing key\n")
        result = self.run_bootstrap(success=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refusing to overwrite", result.stderr.lower())
        self.assertEqual(key.read_text(), "unsafe existing key\n")

    def test_refuses_symlink_to_external_credential(self):
        self.run_bootstrap()
        external = Path(self.tmp.name) / "outside"
        external.write_text("leave me alone")
        key = self.data / "internal/sonarr.key"
        key.unlink()
        key.symlink_to(external)
        result = self.run_bootstrap(success=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symlink", result.stderr.lower())
        self.assertEqual(external.read_text(), "leave me alone")


if __name__ == "__main__":
    unittest.main()
