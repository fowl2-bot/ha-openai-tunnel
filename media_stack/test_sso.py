"""Prototype-specific security checks that run without Docker."""
import importlib.util
from unittest.mock import patch
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("qbit_sso", HERE / "sso/qbittorrent-local.py")
QBIT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(QBIT)


class QbittorrentSsoConfigTests(unittest.TestCase):
    def test_rebinds_only_webui_and_preserves_credentials_and_csrf(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "qBittorrent.conf"
            source = ("[Preferences]\nWebUI\\Address=0.0.0.0\nWebUI\\Port=8080\n"
                      "WebUI\\LocalHostAuth=false\nWebUI\\CSRFProtection=true\n"
                      "WebUI\\HostHeaderValidation=true\n"
                      "WebUI\\Password_PBKDF2=private-hash-untouched\n")
            path.write_text(source)
            QBIT.configure(path, marker=Path(temp) / "sso-managed")
            new = path.read_text()
            self.assertIn("WebUI\\Address=127.0.0.1", new)
            self.assertIn("WebUI\\Port=8081", new)
            self.assertIn("WebUI\\LocalHostAuth=false", new)
            self.assertIn("WebUI\\Password_PBKDF2=private-hash-untouched", new)
            self.assertIn("WebUI\\CSRFProtection=true", new)
            self.assertIn("WebUI\\HostHeaderValidation=true", new)
            QBIT.configure(path, marker=Path(temp) / "sso-managed")
            self.assertEqual(path.read_text(), new)

    def test_unexpected_config_and_symlinks_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config"
            path.write_text("[Preferences]\nWebUI\\Address=0.0.0.0\n")
            with self.assertRaisesRegex(RuntimeError, "Unexpected"):
                QBIT.configure(path, marker=Path(temp) / "sso-managed")
            link = Path(temp) / "symlink"
            link.symlink_to(path)
            with self.assertRaisesRegex(RuntimeError, "Unsafe"):
                QBIT.configure(link, marker=Path(temp) / "sso-managed")

    def test_qsettings_restart_normalization_reasserts_loopback_without_touching_secret(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'qBittorrent.conf'
            marker = Path(temp) / 'sso-managed'
            path.write_text('[Preferences]\nWebUI\\Address=0.0.0.0\nWebUI\\Port=8080\n'
                            'WebUI\\LocalHostAuth=false\nWebUI\\CSRFProtection=true\n'
                            'WebUI\\HostHeaderValidation=true\n'
                            'WebUI\\Password_PBKDF2=keep-this-hash\n')
            QBIT.configure(path, marker=marker)
            self.assertEqual(marker.stat().st_mode & 0o777, 0o600)
            # qBittorrent may serialize '*' or omit default-valued entries.
            original = path.read_text()
            path.write_text(original.replace('WebUI\\Address=127.0.0.1', 'WebUI\\Address=*')
                            .replace('WebUI\\Port=8081\n', '')
                            .replace('WebUI\\CSRFProtection=true\n', ''))
            QBIT.configure(path, marker=marker)
            updated = path.read_text()
            for key, (expected, _) in QBIT.SETTINGS.items():
                self.assertIn(key + '=' + expected, updated)
            self.assertIn('keep-this-hash', updated)
            self.assertNotIn('WebUI\\Address=*', updated)
            QBIT.configure(path, marker=marker)
            self.assertEqual(path.read_text(), updated)

    def test_unknown_or_duplicate_binding_fails_closed_with_no_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'qBittorrent.conf'
            marker = Path(temp) / 'sso-managed'
            base = ('[Preferences]\nWebUI\\Address=127.0.0.1\n'
                    'WebUI\\Port=8081\nWebUI\\LocalHostAuth=false\n'
                    'WebUI\\CSRFProtection=true\nWebUI\\HostHeaderValidation=true\n')
            path.write_text(base)
            QBIT.configure(path, marker=marker)
            for changed in (base.replace('WebUI\\Address=127.0.0.1', 'WebUI\\Address=10.0.0.2'),
                            base + 'WebUI\\Address=*\n',
                            base.replace('WebUI\\Port=8081', 'WebUI\\Port=9999')):
                path.write_text(changed)
                with self.assertRaises(RuntimeError):
                    QBIT.configure(path, marker=marker)
                self.assertEqual(path.read_text(), changed)

    def test_marker_missing_requires_complete_secure_config(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'qBittorrent.conf'
            path.write_text('[Preferences]\nWebUI\\Address=*\nWebUI\\Port=8080\n')
            with self.assertRaisesRegex(RuntimeError, 'missing'):
                QBIT.configure(path, marker=Path(temp) / 'sso-managed')
            self.assertFalse((Path(temp) / 'sso-managed').exists())


class SeerrNginxRewriteTests(unittest.TestCase):
    def test_rewrites_only_delimited_url_literals_not_regex_fragments(self):
        conf = (HERE / 'sso/seerr-ingress.conf').read_text()
        self.assertNotIn("sub_filter_types *;", conf)
        self.assertNotIn("sub_filter '/_next'", conf)
        self.assertNotIn("sub_filter '/api/v1'", conf)
        self.assertIn("/logo_", conf)
        self.assertIn("/api/v1", conf)
        self.assertIn("sub_filter '`/api/v1'", conf)
        self.assertIn('/sw.js', conf)
        self.assertIn('sub_filter_once off;', conf)


class JellyfinDeviceOnboardingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('jellyfin_viewer', HERE / 'sso/jellyfin-viewer.py')
        cls.viewer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.viewer)
        spec = importlib.util.spec_from_file_location('jellyfin_pair', HERE / 'sso/jellyfin-login.py')
        cls.pair = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.pair)

    def test_viewer_api_uses_supported_jellyfin12_auth_header(self):
        """Jellyfin 12 rejects X-Emby-Token even after successful login."""
        from unittest.mock import MagicMock
        response = MagicMock(status=200)
        response.read.return_value = b'[]'
        connection = MagicMock()
        connection.getresponse.return_value = response
        token = '0123456789abcdef0123456789abcdef'
        with patch.object(self.viewer.http.client, 'HTTPConnection', return_value=connection):
            self.assertEqual(self.viewer.request('GET', '/Users', token=token), [])
        args, _ = connection.request.call_args
        self.assertEqual(args[0:2], ('GET', '/Users'))
        headers = args[3]
        self.assertEqual(headers['Authorization'],
                         self.viewer.AUTH_HEADER + f', Token="{token}"')
        self.assertNotIn('X-Emby-Token', headers)

    def test_quick_connect_authorizes_viewer_with_supported_header(self):
        from unittest.mock import MagicMock
        responses = [MagicMock(status=200), MagicMock(status=200)]
        responses[0].read.return_value = json.dumps({
            'AccessToken': 'abcdef0123456789abcdef0123456789'}).encode()
        responses[1].read.return_value = b'true'
        connection = MagicMock()
        connection.getresponse.side_effect = responses
        viewer_id = '152ee2b4-29f9-4785-a922-1898d1a7cbe7'
        with tempfile.TemporaryDirectory() as root:
            id_file, secret_file = Path(root) / 'viewer-id', Path(root) / 'password'
            id_file.write_text(viewer_id)
            secret_file.write_text('a-private-admin-password-1234')
            with patch.object(self.pair, 'VIEWER_ID', id_file), \
                 patch.object(self.pair, 'PASSWORD', secret_file), \
                 patch.object(self.pair.http.client, 'HTTPConnection', return_value=connection):
                self.assertTrue(self.pair.authorize_viewer('123456'))
        calls = connection.request.call_args_list
        self.assertEqual(len(calls), 2)
        args, kwargs = calls[1]
        self.assertIn('userId=' + viewer_id, args[1])
        self.assertEqual(kwargs['headers']['Authorization'],
                         'MediaBrowser Client="Media Stack", Device="HA device pairing", '
                         'DeviceId="ha-pairing", Version="1.0", '
                         'Token="abcdef0123456789abcdef0123456789"')
        self.assertNotIn('X-Emby-Token', kwargs['headers'])

    def test_viewer_is_created_once_without_admin_privileges(self):
        with tempfile.TemporaryDirectory() as root:
            managed = Path(root) / 'viewer-id'
            user_id = '152ee2b4-29f9-4785-a922-1898d1a7cbe7'
            viewer = {'Name': self.viewer.VIEWER_NAME, 'Id': user_id,
                      'Policy': {'IsAdministrator': False, 'IsDisabled': False}}
            calls = []
            def api(method, path, **kwargs):
                calls.append((method, path))
                if path == '/Users':
                    return [] if not managed.exists() else [viewer]
                if path == '/Users/New':
                    assert kwargs['payload']['Name'] == self.viewer.VIEWER_NAME
                    assert len(kwargs['payload']['Password']) >= 32
                    return viewer
                self.fail('unexpected Jellyfin call')
            with patch.object(self.viewer, 'ID_FILE', managed), \
                 patch.object(self.viewer, 'admin_token', return_value='valid-admin-token'), \
                 patch.object(self.viewer, 'request', side_effect=api):
                self.viewer.ensure_viewer()
                self.viewer.ensure_viewer()
            self.assertEqual(managed.read_text().strip(), user_id)
            self.assertEqual(sum(path == '/Users/New' for _, path in calls), 1)

    def test_administrator_or_unmanaged_existing_viewer_refused(self):
        with tempfile.TemporaryDirectory() as root:
            managed = Path(root) / 'viewer-id'
            viewer = {'Name': self.viewer.VIEWER_NAME,
                      'Id': '152ee2b4-29f9-4785-a922-1898d1a7cbe7',
                      'Policy': {'IsAdministrator': True}}
            with patch.object(self.viewer, 'ID_FILE', managed), \
                 patch.object(self.viewer, 'admin_token', return_value='valid-admin-token'), \
                 patch.object(self.viewer, 'request', return_value=[viewer]):
                with self.assertRaisesRegex(self.viewer.JellyfinError, 'already exists'):
                    self.viewer.ensure_viewer()
                managed.write_text(viewer['Id'])
                with self.assertRaisesRegex(self.viewer.JellyfinError, 'non-administrator'):
                    self.viewer.ensure_viewer()

    def test_pairing_csrf_token_is_one_time_and_bound_to_ha_user(self):
        self.pair.PAIR_TOKENS.clear()
        token = self.pair.new_pair_token('ha-admin-one')
        self.assertFalse(self.pair.consume_pair_token(token, 'ha-admin-two'))
        self.assertFalse(self.pair.consume_pair_token(token, 'ha-admin-one'))
        token = self.pair.new_pair_token('ha-admin-one')
        self.assertTrue(self.pair.consume_pair_token(token, 'ha-admin-one'))
        self.assertFalse(self.pair.consume_pair_token(token, 'ha-admin-one'))
        with self.pair.PAIR_LOCK:
            self.pair.PAIR_TOKENS.clear()

    def test_pairing_page_never_exposes_admin_credentials(self):
        page = self.pair.pair_page('/api/hassio_ingress/mocktoken', 'random-token').decode()
        self.assertIn('Six-digit Quick Connect code', page)
        self.assertIn('non-admin', page)
        self.assertIn('name="csrf"', page)
        self.assertNotIn('admin-password', page)
        self.assertIsNotNone(self.pair.PAIR_CODE.fullmatch('123456'))
        for code in ('000000', '12345', '1234567', '1234ab', '123456\n'):
            self.assertIsNone(self.pair.PAIR_CODE.fullmatch(code), code)


class JellyfinBrokerPathTests(unittest.TestCase):
    def test_browser_bootstrap_no_stored_password_or_open_redirect(self):
        spec = importlib.util.spec_from_file_location("jellyfin_broker", HERE / "sso/jellyfin-login.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertIn("jellyfin_credentials", module.HTML)
        self.assertIn("window.location.replace(base + '/web/index.html#/home')", module.HTML)
        self.assertNotIn("admin-password", module.HTML)
        self.assertTrue(module.INGRESS.fullmatch("/api/hassio_ingress/opaque-token_2"))
        self.assertFalse(module.INGRESS.fullmatch("/api/hassio_ingress/../danger"))
        self.assertTrue(module.DEVICE.fullmatch("ha-ci-test-device-123"))
        self.assertFalse(module.DEVICE.fullmatch("x\r\nBad: header"))


class SeerrBrokerPathTests(unittest.TestCase):
    def test_ingress_path_rejects_open_redirect_and_cookie_injection(self):
        spec = importlib.util.spec_from_file_location("seerr_broker", HERE / "sso/seerr-login.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertIsNotNone(module.INGRESS.fullmatch("/api/hassio_ingress/mocktoken"))
        for bad in (
            "/api/hassio_ingress/mocktoken/extra",
            "/api/hassio_ingress/../x", "//evil", "http://bad.example",
            "/api/hassio_ingress/test\r\nSet-Cookie:bad=x",
            "/api/hassio_ingress/", "/api/hassio_ingress/" + "x" * 129,
        ):
            self.assertIsNone(module.INGRESS.fullmatch(bad), bad)


if __name__ == "__main__":
    unittest.main()
