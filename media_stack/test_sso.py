"""Prototype-specific security checks that run without Docker."""
import importlib.util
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
            QBIT.configure(path)
            new = path.read_text()
            self.assertIn("WebUI\\Address=127.0.0.1", new)
            self.assertIn("WebUI\\Port=8081", new)
            self.assertIn("WebUI\\LocalHostAuth=false", new)
            self.assertIn("WebUI\\Password_PBKDF2=private-hash-untouched", new)
            self.assertIn("WebUI\\CSRFProtection=true", new)
            self.assertIn("WebUI\\HostHeaderValidation=true", new)
            QBIT.configure(path)
            self.assertEqual(path.read_text(), new)

    def test_unexpected_config_and_symlinks_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config"
            path.write_text("[Preferences]\nWebUI\\Address=0.0.0.0\n")
            with self.assertRaisesRegex(RuntimeError, "Unexpected"):
                QBIT.configure(path)
            link = Path(temp) / "symlink"
            link.symlink_to(path)
            with self.assertRaisesRegex(RuntimeError, "Unsafe"):
                QBIT.configure(link)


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
