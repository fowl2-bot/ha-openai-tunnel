"""Offline negative authorization tests for the HA-identity-bound Web proxy."""
import importlib.util
from pathlib import Path
import unittest

MODULE = Path(__file__).resolve().parents[1] / 'jellyfin-login.py'
spec = importlib.util.spec_from_file_location('jellyfin_login_test', MODULE)
broker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(broker)
A = '11111111222233334444555555555555'
B = 'aaaaaaaa111122223333444444444444'


class WebIdentityTests(unittest.TestCase):
    def test_own_user_routes_allowed(self):
        for uri in ('/jellyfin/Users/' + A, '/jellyfin/Users/Me',
                    '/jellyfin/Items?UserId=' + A,
                    '/jellyfin/Items?UserIds=' + A + ',' + A):
            with self.subTest(uri=uri):
                self.assertIsNone(broker._assert_web_request_identity(uri, A))

    def test_foreign_user_selectors_denied(self):
        for uri in ('/jellyfin/Users/' + B + '/Items',
                    '/jellyfin/Users/' + B.upper(),
                    '/jellyfin/Items?UserId=' + B,
                    '/jellyfin/Items?user_id=' + B,
                    '/jellyfin/Items?UserIds=' + A + ',' + B,
                    '/jellyfin/Items?UserId=' + A + '&UserId=' + B,
                    '/jellyfin/Users/%25' + '2f' + B,
                    '/jellyfin/%252fUsers%252f' + B,
                    '/jellyfin/%2555sers/' + B,
                    '/jellyfin/Users/../Users/' + B,
                    '/jellyfin/Users/%2e%2e/Users/' + B,
                    '/jellyfin/Users/a/../../Users/' + B,
                    '/jellyfin//Users/' + B,
                    '/jellyfin/Users%5c' + B,
                    'http://elsewhere/jellyfin/Users/' + A,
                    '/other/Users/' + A):
            with self.subTest(uri=uri):
                with self.assertRaises(ValueError):
                    broker._assert_web_request_identity(uri, A)


if __name__ == '__main__':
    unittest.main()
