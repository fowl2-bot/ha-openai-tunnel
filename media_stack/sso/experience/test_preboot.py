import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from je_seerr import ExperienceError
from preboot import FILENAME, preboot, verify, SEAL

class PrebootTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.target = self.path / FILENAME

    def test_safe_flags_exist_before_first_boot(self):
        preboot(self.path)
        self.assertFalse(self.target.exists())
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE':'1'}):
            result = preboot(self.path, apply=True)
        self.assertTrue(result['changed_fields'])
        self.assertTrue(verify(self.path))
        self.assertEqual(preboot(self.path)['changed_fields'], [])
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)

    def test_preserve_other_settings_when_sealing_existing_config(self):
        self.target.write_text('<PluginConfiguration><CustomSetting>leave</CustomSetting>'
                               '<DisableScriptInjectionMiddleware>false</DisableScriptInjectionMiddleware>'
                               '</PluginConfiguration>')
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE':'1'}):
            preboot(self.path, apply=True)
        root = ET.parse(self.target).getroot()
        self.assertEqual(root.findtext('CustomSetting'), 'leave')
        self.assertTrue(verify(self.path))

    def test_restarter_keeps_enabled_server_side_seerr(self):
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE':'1'}):
            preboot(self.path, apply=True)
            tree = ET.parse(self.target)
            tree.getroot().find('JellyseerrEnabled').text = 'true'
            ET.indent(tree)
            tree.write(self.target, encoding='utf-8', xml_declaration=True)
            result = preboot(self.path, apply=True)
        self.assertNotIn('JellyseerrEnabled', result['changed_fields'])
        self.assertTrue(verify(self.path))
        self.assertEqual(ET.parse(self.target).getroot().findtext('JellyseerrEnabled'), 'true')

    def test_corrupt_config_fails_closed_without_changes(self):
        text = '<PluginConfiguration><DisableScriptInjectionMiddleware'
        self.target.write_text(text)
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE':'1'}):
            with self.assertRaises(ExperienceError):
                preboot(self.path, apply=True)
        self.assertEqual(self.target.read_text(), text)

    def test_symlink_and_duplicate_safety_values_fail(self):
        other = self.path / 'other'
        other.write_text('not a config')
        self.target.symlink_to(other)
        with self.assertRaises(ExperienceError):
            preboot(self.path)
        self.target.unlink()
        self.target.write_text('<PluginConfiguration><DisableBrandingMiddleware>true</DisableBrandingMiddleware>'
                               '<DisableBrandingMiddleware>false</DisableBrandingMiddleware></PluginConfiguration>')
        with self.assertRaises(ExperienceError):
            preboot(self.path)

    def test_hardens_world_readable_configuration(self):
        self.target.write_text('<PluginConfiguration />')
        self.target.chmod(0o644)
        with self.assertRaisesRegex(ExperienceError, 'readable'):
            verify(self.path)
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE':'1'}):
            result = preboot(self.path, apply=True)
        self.assertIn('file_permissions', result['changed_fields'])
        self.assertTrue(verify(self.path))
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)

    def test_jellyfin_uid_group_and_directory_are_sealed_before_start(self):
        uid, gid = os.geteuid(), os.getegid()
        self.path.chmod(0o755)
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            result = preboot(self.path, apply=True, owner_uid=uid, owner_gid=gid)
        self.assertIn('directory_permissions', result['changed_fields'])
        self.assertTrue(verify(self.path, owner_uid=uid, owner_gid=gid))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)
        self.path.chmod(0o750)
        with self.assertRaisesRegex(ExperienceError, 'directory'):
            verify(self.path, owner_uid=uid, owner_gid=gid)
        self.path.chmod(0o700)
        with self.assertRaises(ExperienceError):
            preboot(self.path, owner_uid=uid, owner_gid=None)
        with self.assertRaises(ExperienceError):
            preboot(self.path, owner_uid=True, owner_gid=gid)

    def test_nonroot_cannot_adopt_another_service_user_and_hardlinks_refused(self):
        other_uid = os.geteuid() + 1000
        if os.geteuid() != 0:
            with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
                with self.assertRaisesRegex(ExperienceError, 'root'):
                    preboot(self.path, apply=True, owner_uid=other_uid,
                            owner_gid=os.getegid())
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': '1'}):
            preboot(self.path, apply=True)
        link = self.path / 'outside-link.xml'
        os.link(self.target, link)
        with self.assertRaisesRegex(ExperienceError, 'Unexpected'):
            preboot(self.path)
        with self.assertRaisesRegex(ExperienceError, 'hardlinks'):
            verify(self.path)

    def test_parent_symlinks_not_followed(self):
        with tempfile.TemporaryDirectory() as directory:
            bridge = Path(directory) / 'bridge'
            bridge.symlink_to(self.path, target_is_directory=True)
            with self.assertRaisesRegex(ExperienceError, 'directory'):
                preboot(bridge)

    def test_no_write_without_disposable_flag(self):
        with patch.dict(os.environ, {'MEDIA_EXPERIENCE_DISPOSABLE': ''}):
            with self.assertRaises(ExperienceError):
                preboot(self.path, apply=True)
        self.assertFalse(self.target.exists())

    def test_verify_rejects_unsealed_and_invalid_xml(self):
        with self.assertRaises(ExperienceError):
            verify(self.path)
        self.target.write_text('<PluginConfiguration />')
        with self.assertRaises(ExperienceError):
            verify(self.path)
        self.target.write_text('<bad />')
        with self.assertRaises(ExperienceError):
            verify(self.path)

if __name__ == '__main__':
    unittest.main()
