"""Offline Seerr cookie/HA-user binding tests; no native Seerr is contacted."""
import unittest
from unittest.mock import Mock, patch

from je_seerr import ExperienceError
from seerr_session_binding import SeerrSessionBindings, one_sid_cookie

A = '11111111222233334444555555555555'
B = 'aaaaaaaa111122223333444444444444'
COOKIE_A = 'connect.sid=least-privileged-alice-token'
COOKIE_B = 'connect.sid=least-privileged-bob-token'


def fixture():
    store = SeerrSessionBindings(ttl=300)
    for ha, uid, sid, cookie in (('ha-alice', A, 17, COOKIE_A),
                                  ('ha-bob', B, 18, COOKIE_B)):
        store.install({'ha_id': ha, 'jellyfin_user_id': uid,
                       'seerr_user_id': sid, 'cookie': cookie})
    def resolver(ha):
        return {'ha_id': ha, 'id': A if ha == 'ha-alice' else B}
    def whoami(cookie):
        return {'id': 17 if cookie == COOKIE_A else 18,
                'jellyfinUserId': A if cookie == COOKIE_A else B,
                'permissions': 0}
    return store, resolver, whoami


class SeerrCookieBoundaryTests(unittest.TestCase):
    def test_two_ha_users_separate_and_only_sid_forwarded(self):
        store, resolve, whoami = fixture()
        self.assertEqual(store.authorize('ha-alice', 'other=x; ' + COOKIE_A,
                                         resolve_ha=resolve, whoami=whoami), COOKIE_A)
        self.assertEqual(store.authorize('ha-bob', COOKIE_B,
                                         resolve_ha=resolve, whoami=whoami), COOKIE_B)
        with self.assertRaisesRegex(ExperienceError, 'No current'):
            store.authorize('ha-bob', COOKIE_A, resolve_ha=resolve, whoami=whoami)
        with self.assertRaisesRegex(ExperienceError, 'No current'):
            store.authorize('ha-alice', COOKIE_B, resolve_ha=resolve, whoami=whoami)

    def test_missing_duplicate_or_injected_session_cookie_refused(self):
        for cookie in ('', 'other=x', COOKIE_A + '; ' + COOKIE_B,
                       COOKIE_A + '; connect.sid=attack-token',
                       COOKIE_A + '\r\nInjected: x', COOKIE_A + '\\evil', COOKIE_A + '❄'):
            with self.subTest(cookie=cookie):
                with self.assertRaises(ExperienceError):
                    one_sid_cookie(cookie)

    def test_ha_link_switch_forces_revocation(self):
        store, resolve, whoami = fixture()
        wrong = Mock(return_value={'ha_id': 'ha-alice', 'id': B})
        with self.assertRaisesRegex(ExperienceError, 'link changed'):
            store.authorize('ha-alice', COOKIE_A, resolve_ha=wrong, whoami=whoami)
        with self.assertRaisesRegex(ExperienceError, 'No current'):
            store.authorize('ha-alice', COOKIE_A, resolve_ha=resolve, whoami=whoami)

    def test_account_rights_elevated_or_session_principal_changed(self):
        for changed in ({'id': 17, 'jellyfinUserId': A, 'permissions': 2},
                        {'id': 18, 'jellyfinUserId': A, 'permissions': 0},
                        {'id': 17, 'jellyfinUserId': B, 'permissions': 0}):
            store, resolve, whoami = fixture()
            with self.subTest(changed=changed):
                with self.assertRaisesRegex(ExperienceError, 'revoked'):
                    store.authorize('ha-alice', COOKIE_A, resolve_ha=resolve,
                                    whoami=Mock(return_value=changed))
                with self.assertRaises(ExperienceError):
                    store.authorize('ha-alice', COOKIE_A, resolve_ha=resolve, whoami=whoami)

    def test_expiry_and_logout_drop_cookie_authorization(self):
        store, resolve, whoami = fixture()
        store.revoke('ha-alice')
        with self.assertRaises(ExperienceError):
            store.authorize('ha-alice', COOKIE_A, resolve_ha=resolve, whoami=whoami)
        store, resolve, whoami = fixture()
        with patch('seerr_session_binding.time.monotonic', return_value=10**15):
            with self.assertRaises(ExperienceError):
                store.authorize('ha-alice', COOKIE_A, resolve_ha=resolve, whoami=whoami)

    def test_cookie_hijack_and_ha_switch_never_rebind(self):
        store, resolve, whoami = fixture()
        store.revoke('ha-bob')
        with self.assertRaises(ExperienceError):
            store.authorize('ha-bob', COOKIE_A, resolve_ha=resolve, whoami=whoami)
        self.assertEqual(store.authorize('ha-alice', COOKIE_A,
                                         resolve_ha=resolve, whoami=whoami), COOKIE_A)


if __name__ == '__main__':
    unittest.main()
