"""Offline tests of the UNWIRED Seerr browser header contract."""
import unittest
from unittest.mock import Mock

from je_seerr import ExperienceError
from seerr_browser_headers import authorize_browser_headers
from test_seerr_per_request_contract import fixture, SID_A, SID_B

ORIGIN = 'https://ha.example.test'
SECRET = '_csrf=synthetic-csrf-secret'
TOKEN = 'synthetic-xsrf-token'
HEADERS = [
    ('Cookie', SID_A + '; ' + SECRET + '; XSRF-TOKEN=' + TOKEN + '; ha=unrelated'),
    ('Origin', ORIGIN), ('X-XSRF-TOKEN', TOKEN),
    ('Authorization', 'untrusted-browser-bearer'), ('X-Api-Key', 'untrusted-key'),
    ('X-Api-User', '18'), ('X-Forwarded-User', 'ha-bob'),
]


class BrowserHeadersTests(unittest.TestCase):
    def setUp(self):
        self.sessions, self.owner, self.jellyfin, self.whoami = fixture()
        self.whoami = Mock(side_effect=self.whoami)

    def call(self, headers=HEADERS, *, method='POST', enabled=True, ha='ha-alice'):
        return authorize_browser_headers(
            ha, method, headers, expected_origin=ORIGIN, csrf_enabled=enabled,
            resolve_ha=self.owner, jellyfin=self.jellyfin,
            sessions=self.sessions, whoami=self.whoami)

    def test_mutation_forwards_only_bound_sid_csrf_secret_and_header(self):
        self.assertEqual(self.call(), {
            'Cookie': SID_A + '; ' + SECRET, 'X-XSRF-TOKEN': TOKEN})
        self.whoami.assert_called_once_with(SID_A)

    def test_get_preserves_existing_secret_but_never_forwards_xsrf_header(self):
        self.assertEqual(self.call(method='GET'), {'Cookie': SID_A + '; ' + SECRET})
        self.assertEqual(self.call([('Cookie', SID_A)], method='HEAD'), {'Cookie': SID_A})

    def test_missing_cross_origin_or_duplicate_origin_rejected_before_whoami(self):
        base = [(k,v) for k,v in HEADERS if k != 'Origin']
        for tail in ([], [('Origin', 'null')], [('Origin', ORIGIN + '.evil')],
                     [('Origin', ORIGIN), ('origin', ORIGIN)],
                     [('Origin', ORIGIN + ', https://evil.test')]):
            with self.subTest(tail=tail), self.assertRaises(ExperienceError):
                self.call(base + tail)
        self.whoami.assert_not_called()

    def test_missing_ambiguous_or_malformed_csrf_rejected(self):
        for headers in (
            [(k,v) for k,v in HEADERS if k != 'X-XSRF-TOKEN'],
            HEADERS + [('x-xsrf-token', TOKEN)],
            [('Cookie', SID_A), ('Origin', ORIGIN), ('X-XSRF-TOKEN', TOKEN)],
            [('Cookie', SID_A + '; ' + SECRET + '; ' + SECRET),
             ('Origin', ORIGIN), ('X-XSRF-TOKEN', TOKEN)],
            [('Cookie', SID_A + '; _csrf=bad'),
             ('Origin', ORIGIN), ('X-XSRF-TOKEN', TOKEN)],
            [('Cookie', SID_A + '; ' + SECRET),
             ('Origin', ORIGIN), ('X-XSRF-TOKEN', TOKEN + ',evil')],
        ):
            with self.subTest(headers=headers), self.assertRaises(ExperienceError):
                self.call(headers)
        self.whoami.assert_not_called()

    def test_duplicate_cookie_headers_or_case_aliases_denied(self):
        for headers in (HEADERS + [('cookie', SID_A)],
                        [('Cookie', SID_A + '; Connect.Sid=alternate'), *HEADERS[1:]],
                        [('Cookie', SID_A + '; ' + SECRET + '; _CSRF=other-secret'), *HEADERS[1:]]):
            with self.assertRaises(ExperienceError):
                self.call(headers)
        self.whoami.assert_not_called()

    def test_foreign_sid_or_ha_stays_denied_even_with_valid_csrf_pair(self):
        with self.assertRaises(ExperienceError):
            self.call(ha='ha-bob')
        with self.assertRaises(ExperienceError):
            self.call([('Cookie', SID_B + '; ' + SECRET), *HEADERS[1:]])

    def test_disabled_unknown_csrf_or_unsupported_method_denied(self):
        for enabled in (False, None, 1, 'true'):
            with self.assertRaises(ExperienceError):
                self.call(enabled=enabled)
        for method in ('TRACE', 'CONNECT', 'post', 'GET\r\n'):
            with self.assertRaises(ExperienceError):
                self.call(method=method)
        self.whoami.assert_not_called()

    def test_other_member_has_independent_native_sid_and_csrf_pair(self):
        headers = [('Cookie', SID_B + '; _csrf=bob-native-secret'),
                   ('Origin', ORIGIN), ('X-XSRF-TOKEN', 'bob-native-token')]
        self.assertEqual(self.call(headers, ha='ha-bob'), {
            'Cookie': SID_B + '; _csrf=bob-native-secret',
            'X-XSRF-TOKEN': 'bob-native-token'})
        self.whoami.assert_called_once_with(SID_B)

    def test_forwarded_host_cannot_override_configured_origin(self):
        headers = [(k,v) for k,v in HEADERS if k != 'Origin']
        headers += [('Origin', 'https://evil.test'), ('Host', 'evil.test'),
                    ('X-Forwarded-Host', 'evil.test'), ('X-Forwarded-Proto', 'https')]
        with self.assertRaises(ExperienceError):
            self.call(headers)
        self.whoami.assert_not_called()

    def test_native_role_loss_still_denies_header_output(self):
        self.whoami.side_effect = None
        self.whoami.return_value = {'id': 17, 'jellyfinUserId':
            '11111111222233334444555555555555', 'permissions': 2}
        with self.assertRaises(ExperienceError):
            self.call()

    def test_header_injection_and_non_raw_mapping_denied(self):
        for headers in (dict(HEADERS), HEADERS + [('Ignored', 'x\r\nCookie: evil')],
                        HEADERS + [('Bad Name', 'x')]):
            with self.assertRaises(ExperienceError):
                self.call(headers)
        self.whoami.assert_not_called()


if __name__ == '__main__':
    unittest.main()
