"""Offline Seerr cookie/HA-user binding tests; no native Seerr is contacted."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock, patch

from je_seerr import ExperienceError
from seerr_session_binding import SeerrSessionBindings, one_sid_cookie
from seerr_household_policy import HOUSEHOLD_PERMISSIONS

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
                'permissions': HOUSEHOLD_PERMISSIONS}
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
                       COOKIE_A + '\r\nInjected: x', COOKIE_A + '\\evil', COOKIE_A + '❄',
                       COOKIE_A + '\x00', COOKIE_A + '\tOther=x', COOKIE_A + '\x7f'):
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
                        {'id': 18, 'jellyfinUserId': A, 'permissions': HOUSEHOLD_PERMISSIONS},
                        {'id': 17, 'jellyfinUserId': B, 'permissions': HOUSEHOLD_PERMISSIONS}):
            store, resolve, whoami = fixture()
            with self.subTest(changed=changed):
                with self.assertRaisesRegex(ExperienceError, 'revoked'):
                    store.authorize('ha-alice', COOKIE_A, resolve_ha=resolve,
                                    whoami=Mock(return_value=changed))
                with self.assertRaises(ExperienceError):
                    store.authorize('ha-alice', COOKIE_A, resolve_ha=resolve, whoami=whoami)

    def test_no_shared_principal_or_cookie_can_bind_two_ha_accounts(self):
        for candidate in (
                {'ha_id': 'ha-bob', 'jellyfin_user_id': B, 'seerr_user_id': 18,
                 'cookie': COOKIE_A},
                {'ha_id': 'ha-bob', 'jellyfin_user_id': B, 'seerr_user_id': 17,
                 'cookie': COOKIE_B},
                {'ha_id': 'ha-bob', 'jellyfin_user_id': A, 'seerr_user_id': 18,
                 'cookie': COOKIE_B}):
            store = SeerrSessionBindings(ttl=300)
            store.install({'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                           'seerr_user_id': 17, 'cookie': COOKIE_A})
            with self.subTest(candidate=candidate), self.assertRaisesRegex(
                    ExperienceError, 'another HA'):
                store.install(candidate)

    def test_same_ha_switch_requires_revocation_but_same_principal_can_rotate(self):
        store, resolve, whoami = fixture()
        with self.assertRaisesRegex(ExperienceError, 'explicit revocation'):
            store.install({'ha_id': 'ha-alice', 'jellyfin_user_id': B,
                           'seerr_user_id': 18, 'cookie': COOKIE_A})
        store.install({'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                       'seerr_user_id': 17, 'cookie': 'connect.sid=rotated-alice-private-cookie'})
        with self.assertRaisesRegex(ExperienceError, 'No current'):
            store.authorize('ha-alice', COOKIE_A, resolve_ha=resolve, whoami=whoami)
        store.revoke('ha-alice')
        store.install({'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                       'seerr_user_id': 17, 'cookie': COOKIE_A})
        self.assertEqual(store.authorize('ha-alice', COOKIE_A,
                                         resolve_ha=resolve, whoami=whoami), COOKIE_A)

    def test_rejected_collision_does_not_corrupt_previous_session(self):
        store, resolve, whoami = fixture()
        with self.assertRaisesRegex(ExperienceError, 'another HA'):
            store.install({'ha_id': 'ha-charlie', 'jellyfin_user_id': A,
                           'seerr_user_id': 19, 'cookie': COOKIE_B})
        self.assertEqual(store.authorize('ha-alice', COOKIE_A,
                                         resolve_ha=resolve, whoami=whoami), COOKIE_A)
        self.assertEqual(store.authorize('ha-bob', COOKIE_B,
                                         resolve_ha=resolve, whoami=whoami), COOKIE_B)

    def test_competing_ha_binds_have_only_one_winner(self):
        store = SeerrSessionBindings(ttl=300)
        barrier = Barrier(2)
        def bind(ha, cookie):
            barrier.wait(timeout=2)
            try:
                store.install({'ha_id': ha, 'jellyfin_user_id': A,
                               'seerr_user_id': 17, 'cookie': cookie})
                return True
            except ExperienceError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            left = pool.submit(bind, 'ha-alice', COOKIE_A)
            right = pool.submit(bind, 'ha-bob', COOKIE_B)
            self.assertEqual([left.result(), right.result()].count(True), 1)
        self.assertEqual(len(store._sessions), 1)

    def test_expired_binding_no_longer_claims_owner_identity(self):
        store = SeerrSessionBindings(ttl=1)
        with patch('seerr_session_binding.time.monotonic', return_value=100):
            store.install({'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                           'seerr_user_id': 17, 'cookie': COOKIE_A})
        with patch('seerr_session_binding.time.monotonic', return_value=102):
            store.install({'ha_id': 'ha-bob', 'jellyfin_user_id': A,
                           'seerr_user_id': 17, 'cookie': COOKIE_B})
        self.assertEqual(store._sessions['ha-bob'][2], 17)

    def test_old_owner_failure_never_revokes_new_cookie_rotation(self):
        store, resolve, whoami = fixture()
        rotated = 'connect.sid=newly-rotated-alice-session'
        def owner_switch_during_resolution(ha):
            store.install({'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                           'seerr_user_id': 17, 'cookie': rotated})
            return {'ha_id': 'ha-alice', 'id': B}
        with self.assertRaisesRegex(ExperienceError, 'link changed'):
            store.authorize('ha-alice', COOKIE_A,
                            resolve_ha=owner_switch_during_resolution,
                            whoami=whoami)
        self.assertEqual(store._sessions['ha-alice'][0], store._digest(rotated))
        self.assertEqual(store.authorize(
            'ha-alice', rotated, resolve_ha=resolve,
            whoami=lambda _: {'id': 17, 'jellyfinUserId': A,
                              'permissions': HOUSEHOLD_PERMISSIONS}), rotated)

    def test_old_invalid_whoami_never_revokes_new_verified_session(self):
        store, resolve, whoami = fixture()
        rotated = 'connect.sid=second-newly-rotated-alice-session'
        def revoked_during_whoami(old):
            self.assertEqual(old, COOKIE_A)
            store.install({'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                           'seerr_user_id': 17, 'cookie': rotated})
            return {'id': 17, 'jellyfinUserId': A, 'permissions': 2}
        with self.assertRaisesRegex(ExperienceError, 'revoked'):
            store.authorize('ha-alice', COOKIE_A,
                            resolve_ha=resolve, whoami=revoked_during_whoami)
        self.assertEqual(store._sessions['ha-alice'][0], store._digest(rotated))
        self.assertEqual(store.authorize(
            'ha-alice', rotated, resolve_ha=resolve,
            whoami=lambda _: {'id': 17, 'jellyfinUserId': A,
                              'permissions': HOUSEHOLD_PERMISSIONS}), rotated)

    def test_old_success_response_cannot_survive_concurrent_cookie_rotation(self):
        store, resolve, whoami = fixture()
        rotated = 'connect.sid=third-newly-rotated-alice-session'
        def replaced_during_whoami(old):
            store.install({'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                           'seerr_user_id': 17, 'cookie': rotated})
            return {'id': 17, 'jellyfinUserId': A,
                    'permissions': HOUSEHOLD_PERMISSIONS}
        with self.assertRaisesRegex(ExperienceError, 'changed during'):
            store.authorize('ha-alice', COOKIE_A,
                            resolve_ha=resolve, whoami=replaced_during_whoami)
        self.assertEqual(store._sessions['ha-alice'][0], store._digest(rotated))

    def test_same_cookie_same_tick_stale_failure_cannot_delete_reinstalled_binding(self):
        store = SeerrSessionBindings(ttl=300)
        def valid():
            return {'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                    'seerr_user_id': 17, 'cookie': COOKIE_A}
        with patch('seerr_session_binding.time.monotonic', return_value=100):
            store.install(valid())
            original = store._sessions['ha-alice']
            def same_cookie_reinstall(_):
                store.install(valid())
                replacement = store._sessions['ha-alice']
                self.assertIsNot(replacement, original)
                self.assertEqual(replacement, original)
                return {'ha_id': 'ha-alice', 'id': B}
            with self.assertRaisesRegex(ExperienceError, 'link changed'):
                store.authorize('ha-alice', COOKIE_A, resolve_ha=same_cookie_reinstall,
                                whoami=lambda _: None)
            self.assertIn('ha-alice', store._sessions)
            self.assertIsNot(store._sessions['ha-alice'], original)
            self.assertEqual(store.authorize(
                'ha-alice', COOKIE_A,
                resolve_ha=lambda _: {'ha_id': 'ha-alice', 'id': A},
                whoami=lambda _: {'id': 17, 'jellyfinUserId': A,
                                  'permissions': HOUSEHOLD_PERMISSIONS}), COOKIE_A)

    def test_same_cookie_same_tick_old_success_does_not_authorize_reinstalled_binding(self):
        store = SeerrSessionBindings(ttl=300)
        verified = {'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                    'seerr_user_id': 17, 'cookie': COOKIE_A}
        with patch('seerr_session_binding.time.monotonic', return_value=100):
            store.install(verified)
            original = store._sessions['ha-alice']
            def reinstall_on_valid_whoami(_):
                store.install(verified)
                self.assertIsNot(store._sessions['ha-alice'], original)
                self.assertEqual(store._sessions['ha-alice'], original)
                return {'id': 17, 'jellyfinUserId': A,
                        'permissions': HOUSEHOLD_PERMISSIONS}
            with self.assertRaisesRegex(ExperienceError, 'changed during'):
                store.authorize(
                    'ha-alice', COOKIE_A,
                    resolve_ha=lambda _: {'ha_id': 'ha-alice', 'id': A},
                    whoami=reinstall_on_valid_whoami)
            self.assertIn('ha-alice', store._sessions)

    def test_ttl_expiring_inside_whoami_denies_and_drops_binding(self):
        store = SeerrSessionBindings(ttl=1)
        with patch('seerr_session_binding.time.monotonic', return_value=100) as clock:
            store.install({'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                           'seerr_user_id': 17, 'cookie': COOKIE_A})
            def slow_whoami(_):
                clock.return_value = 102
                return {'id': 17, 'jellyfinUserId': A,
                        'permissions': HOUSEHOLD_PERMISSIONS}
            with self.assertRaisesRegex(ExperienceError, 'expired during'):
                store.authorize('ha-alice', COOKIE_A,
                                resolve_ha=lambda _: {'ha_id': 'ha-alice', 'id': A},
                                whoami=slow_whoami)
            self.assertNotIn('ha-alice', store._sessions)

    def test_ttl_expiring_inside_ha_resolution_denies_after_valid_whoami(self):
        store = SeerrSessionBindings(ttl=1)
        with patch('seerr_session_binding.time.monotonic', return_value=100) as clock:
            store.install({'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                           'seerr_user_id': 17, 'cookie': COOKIE_A})
            def slow_ha(_):
                clock.return_value = 102
                return {'ha_id': 'ha-alice', 'id': A}
            with self.assertRaisesRegex(ExperienceError, 'expired during'):
                store.authorize('ha-alice', COOKIE_A, resolve_ha=slow_ha,
                                whoami=lambda _: {'id': 17, 'jellyfinUserId': A,
                                                  'permissions': HOUSEHOLD_PERMISSIONS})
            self.assertNotIn('ha-alice', store._sessions)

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
