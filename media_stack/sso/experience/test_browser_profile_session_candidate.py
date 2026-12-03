"""Offline adversarial tests for UNWIRED per-browser Netflix-like profile candidate."""
import unittest
from unittest.mock import patch

from browser_profile_session_candidate import (
    BrowserProfileSessions, ProfileSessionDenied)

A = '11111111222233334444555555555555'
B = 'aaaaaaaa111122223333444444444444'
PA = 'p-' + 'a' * 24
PB = 'p-' + 'b' * 24
H1 = 'trusted-ha-alice'
H2 = 'trusted-ha-bob'


class Fake:
    def __init__(self):
        self.now = 100.0
        self.profiles = {
            (H1, PA): (A, 'Media Stack - Alice'),
            (H1, PB): (B, 'Media Stack - Child'),
            (H2, PA): (A, 'Media Stack - Alice'),
        }
        self.token_index = 0
        self.tokens = {}
        self.revoked = []
        self.issue_error = False
        self.revoke_error = False
        self.policy_drift_during_issue = False
        self.session = BrowserProfileSessions(
            resolve=self.resolve, issue=self.issue, revoke=self.revoke,
            clock=lambda: self.now, ttl=120)

    def resolve(self, ha, key):
        identity = self.profiles.get((ha, key))
        if not identity:
            raise ProfileSessionDenied('Unowned or deleted household profile')
        return identity

    def issue(self, uid, device):
        if self.issue_error:
            raise RuntimeError('Jellyfin unavailable')
        self.token_index += 1
        token = 'private-native-token-' + str(self.token_index).zfill(24)
        self.tokens[token] = (uid, device)
        if self.policy_drift_during_issue:
            self.profiles.pop((H1, PB), None)
        return {'token': token, 'user_id': uid}

    def revoke(self, token, device):
        self.revoked.append((token, device))
        if self.revoke_error:
            raise RuntimeError('Native Jellyfin logout failed')
        self.tokens.pop(token, None)

    def open(self, *, ha=H1, profile=PA, device='browser--1'):
        return self.session.open(ha, profile, device=device)

    def authorize(self, receipt, *, ha=H1, gen=None, uri_id=A):
        return self.session.authorize(
            ha, receipt['session'],
            gen if gen is not None else receipt['generation'],
            assert_uri=lambda expected: self.assert_uri(expected, uri_id), route_nonce=receipt['route_nonce'])

    @staticmethod
    def assert_uri(expected, selected):
        if expected != selected:
            raise ProfileSessionDenied('Cross-user Jellyfin URI')


class BrowserProfileCandidateTests(unittest.TestCase):
    def setUp(self):
        self.f = Fake()

    def test_new_handle_has_no_jellyfin_bearer_and_default_owned(self):
        a = self.f.open()
        self.assertEqual(set(a), {'session', 'generation', 'csrf', 'user_id', 'route_nonce'})
        self.assertEqual(a['user_id'], A)
        self.assertEqual(self.f.authorize(a), next(iter(self.f.tokens)))
        self.assertTrue(len(a['session']) >= 32)
        self.assertNotIn('private-native-token-', repr(a))

    def test_route_nonce_required_for_all_bound_operations(self):
        a = self.f.open()
        for nonce in (None, '', 'F' * 32, 'a' * 31, a['session'], '0' * 32):
            with self.subTest(nonce=nonce):
                for call in (
                    lambda: self.f.session.authorize(H1, a['session'], 1,
                        route_nonce=nonce, assert_uri=lambda _: self.fail('URI guard reached')),
                    lambda: self.f.session.picker_context(H1, a['session'], 1, route_nonce=nonce),
                    lambda: self.f.session.switch(H1, a['session'], 1, a['csrf'], PB, route_nonce=nonce),
                    lambda: self.f.session.close(H1, a['session'], 1, a['csrf'], route_nonce=nonce),
                ):
                    with self.assertRaises(ProfileSessionDenied):
                        call()
        self.assertEqual(self.f.revoked, [])
        self.assertIsInstance(self.f.authorize(a), str)

    def test_logout_reopen_and_restart_do_not_alias_route(self):
        a = self.f.open()
        self.f.session.close(H1, a['session'], 1, a['csrf'], route_nonce=a['route_nonce'])
        b = self.f.open(profile=PB)
        restarted = Fake()
        c = restarted.open(profile=PB)
        self.assertEqual(len({a['route_nonce'], b['route_nonce'], c['route_nonce']}), 3)
        for fake, receipt in ((self.f, b), (restarted, c)):
            with self.assertRaises(ProfileSessionDenied):
                fake.session.authorize(H1, receipt['session'], 1, route_nonce=a['route_nonce'],
                    assert_uri=lambda _: self.fail('Stale route accepted'))
            self.assertIsInstance(fake.authorize(receipt, uri_id=B), str)

    def test_independent_two_browsers_same_ha_can_switch_separately(self):
        left = self.f.open(device='browser--1')
        right = self.f.open(device='browser--2')
        token_right = self.f.authorize(right)
        switched = self.f.session.switch(
            H1, left['session'], left['generation'], left['csrf'], PB, route_nonce=left['route_nonce'])
        self.assertEqual(switched['user_id'], B)
        self.assertEqual(self.f.authorize(right), token_right)
        self.assertFalse(any(t == token_right for t, _ in self.f.revoked))
        self.assertEqual(self.f.session.session_count(), 2)
        self.assertEqual(self.f.session.authorize(
            H1, left['session'], switched['generation'],
            assert_uri=lambda id: self.assertEqual(id, B), route_nonce=left['route_nonce']),
            next(token for token, (id, _) in self.f.tokens.items() if id == B))

    def test_stale_tab_generation_cannot_access_changed_profile(self):
        receipt = self.f.open()
        new = self.f.session.switch(
            H1, receipt['session'], receipt['generation'], receipt['csrf'], PB, route_nonce=receipt['route_nonce'])
        with self.assertRaisesRegex(ProfileSessionDenied, 'Stale'):
            self.f.authorize(receipt, uri_id=B)
        self.assertNotEqual(new['csrf'], receipt['csrf'])
        with self.assertRaisesRegex(ProfileSessionDenied, 'Stale'):
            self.f.session.switch(
                H1, receipt['session'], receipt['generation'],
                receipt['csrf'], PA, route_nonce=receipt['route_nonce'])

    def test_old_generation_cannot_access_generic_users_me_or_media(self):
        receipt = self.f.open()
        self.f.session.switch(H1, receipt['session'], 1, receipt['csrf'], PB, route_nonce=receipt['route_nonce'])
        for uri in ('/Users/Me', '/Videos/abc/stream', '/Items', '/socket'):
            with self.subTest(uri=uri), self.assertRaises(ProfileSessionDenied):
                self.f.session.authorize(
                    H1, receipt['session'], 1,
                    assert_uri=lambda _: self.fail('Not authorized: ' + uri), route_nonce=receipt['route_nonce'])

    def test_foreign_ha_subject_denied_even_if_handle_known(self):
        receipt = self.f.open()
        with self.assertRaises(ProfileSessionDenied):
            self.f.authorize(receipt, ha=H2)
        self.assertEqual(self.f.session.session_count(), 1)

    def test_unowned_profile_refused_before_old_session_revoke(self):
        receipt = self.f.open()
        with self.assertRaises(ProfileSessionDenied):
            self.f.session.switch(
                H1, receipt['session'], 1, receipt['csrf'], 'p-' + 'c' * 24, route_nonce=receipt['route_nonce'])
        self.assertEqual(self.f.revoked, [])
        self.assertIsInstance(self.f.authorize(receipt), str)

    def test_bad_csrf_denied_without_revoking_old(self):
        receipt = self.f.open()
        with self.assertRaises(ProfileSessionDenied):
            self.f.session.switch(
                H1, receipt['session'], 1, 'not-the-real-csrf', PB, route_nonce=receipt['route_nonce'])
        self.assertEqual(self.f.revoked, [])
        self.assertIsInstance(self.f.authorize(receipt), str)

    def test_failing_backend_logout_fails_closed_and_preserves_other_browser(self):
        first = self.f.open(device='browser--1')
        second = self.f.open(device='browser--2')
        self.f.revoke_error = True
        with self.assertRaises(RuntimeError):
            self.f.session.switch(
                H1, first['session'], 1, first['csrf'], PB, route_nonce=first['route_nonce'])
        self.assertEqual(self.f.session.session_count(), 1)
        with self.assertRaises(ProfileSessionDenied):
            self.f.authorize(first)
        self.assertIsInstance(self.f.authorize(second), str)

    def test_failing_new_login_does_not_resurrect_old_identity(self):
        original = self.f.open()
        self.f.issue_error = True
        with self.assertRaises(RuntimeError):
            self.f.session.switch(
                H1, original['session'], 1, original['csrf'], PB, route_nonce=original['route_nonce'])
        with self.assertRaises(ProfileSessionDenied):
            self.f.authorize(original)
        self.assertEqual(self.f.session.session_count(), 0)

    def test_membership_drift_after_issuance_revokes_private_new_token(self):
        original = self.f.open()
        self.f.policy_drift_during_issue = True
        with self.assertRaises(ProfileSessionDenied):
            self.f.session.switch(
                H1, original['session'], 1, original['csrf'], PB, route_nonce=original['route_nonce'])
        self.assertEqual(self.f.session.session_count(), 0)
        self.assertEqual(len(self.f.revoked), 2)

    def test_policy_drift_authorization_denied_not_fall_back(self):
        original = self.f.open()
        self.f.profiles[(H1, PA)] = (B, 'Media Stack - Child')
        with self.assertRaisesRegex(ProfileSessionDenied, 'Managed profile changed'):
            self.f.authorize(original)
        with self.assertRaises(ProfileSessionDenied):
            self.f.authorize(original)

    def test_expiry_denies_authority_even_with_valid_cookie_and_generation(self):
        original = self.f.open()
        self.f.now += 121
        with self.assertRaisesRegex(ProfileSessionDenied, 'Expired'):
            self.f.authorize(original)
        self.assertEqual(self.f.session.session_count(), 0)

    def test_logout_only_this_browser(self):
        first = self.f.open(device='browser--1')
        second = self.f.open(device='browser--2')
        self.f.session.close(H1, first['session'], 1, first['csrf'], route_nonce=first['route_nonce'])
        with self.assertRaises(ProfileSessionDenied):
            self.f.authorize(first)
        self.assertIsInstance(self.f.authorize(second), str)
        self.assertEqual(len(self.f.revoked), 1)

    def test_profile_deletion_denies_all_matching_sessions_only(self):
        first = self.f.open()
        second = self.f.open(profile=PB)
        self.f.session.revoke_profile(H1, PA)
        with self.assertRaises(ProfileSessionDenied):
            self.f.authorize(first)
        self.assertEqual(self.f.authorize(second, uri_id=B),
                         next(token for token, (uid, _) in self.f.tokens.items() if uid == B))

    def test_rejects_invalid_profile_device_and_subject_before_jellyfin_call(self):
        for ha, profile, device in [
            ('', PA, 'browser--1'), ('ha\nx', PA, 'browser--1'),
            (H1, B, 'browser--1'), (H1, PA, ''), (H1, PA, '\n' * 8),
        ]:
            with self.subTest(ha=ha, profile=profile, device=device):
                with self.assertRaises(ProfileSessionDenied):
                    self.f.open(ha=ha, profile=profile, device=device)
                self.assertEqual(self.f.tokens, {})

    def test_switch_fails_if_current_profile_revoked_inside_target_lookup(self):
        receipt = self.f.open()
        old_token = self.f.authorize(receipt)
        original_resolve = self.f.resolve

        def revoked_during_preflight(ha, key):
            if key == PB:
                self.f.session.revoke_profile(H1, PA)
            return original_resolve(ha, key)

        self.f.session._resolve = revoked_during_preflight
        with self.assertRaises(ProfileSessionDenied):
            self.f.session.switch(
                H1, receipt['session'], 1, receipt['csrf'], PB, route_nonce=receipt['route_nonce'])
        self.assertEqual(self.f.session.session_count(), 0)
        self.assertEqual(self.f.tokens, {})
        self.assertTrue(any(t == old_token for t, _ in self.f.revoked))

    def test_switch_fails_if_current_profile_revoked_during_new_login(self):
        receipt = self.f.open()
        original_issue = self.f.issue

        def revoked_mid_issue(uid, device):
            issued = original_issue(uid, device)
            if uid == B:
                self.f.session.revoke_profile(H1, PA)
            return issued

        self.f.session._issue = revoked_mid_issue
        with self.assertRaises(ProfileSessionDenied):
            self.f.session.switch(
                H1, receipt['session'], 1, receipt['csrf'], PB, route_nonce=receipt['route_nonce'])
        self.assertEqual(self.f.session.session_count(), 0)
        self.assertEqual(self.f.tokens, {})

    def test_switch_fails_if_original_session_expires_during_native_login(self):
        receipt = self.f.open()
        original_issue = self.f.issue

        def slow_new_login(uid, device):
            issued = original_issue(uid, device)
            if uid == B:
                self.f.now = 221  # original session expired at 220
            return issued

        self.f.session._issue = slow_new_login
        with self.assertRaises(ProfileSessionDenied):
            self.f.session.switch(
                H1, receipt['session'], 1, receipt['csrf'], PB, route_nonce=receipt['route_nonce'])
        self.assertEqual(self.f.session.session_count(), 0)
        self.assertEqual(self.f.tokens, {})

    def test_missing_or_malformed_switch_csrf_denied_before_revocation(self):
        receipt = self.f.open()
        for csrf in (None, True, '', 'not-a-valid-secret', 'A' * 128 + 'x'):
            with self.subTest(csrf=csrf), self.assertRaises(ProfileSessionDenied):
                self.f.session.switch(H1, receipt['session'], 1, csrf, PB, route_nonce=receipt['route_nonce'])
            with self.subTest(csrf=csrf), self.assertRaises(ProfileSessionDenied):
                self.f.session.close(H1, receipt['session'], 1, csrf, route_nonce=receipt['route_nonce'])
        self.assertEqual(self.f.revoked, [])
        self.assertIsInstance(self.f.authorize(receipt), str)

    def test_authorization_expires_while_policy_callback_executes(self):
        receipt = self.f.open()
        native_token = self.f.authorize(receipt)
        original_resolve = self.f.resolve

        def slow_policy_check(ha, key):
            self.f.now = 221  # session expires at monotonic 220
            return original_resolve(ha, key)

        self.f.session._resolve = slow_policy_check
        with self.assertRaisesRegex(ProfileSessionDenied, 'Expired'):
            self.f.authorize(receipt)
        self.assertEqual(self.f.session.session_count(), 0)
        self.assertTrue(any(token == native_token
                            for token, _ in self.f.revoked))

    def test_reentrant_profile_switch_never_returns_new_user_token(self):
        receipt = self.f.open()
        old_token = self.f.authorize(receipt)
        changed = []

        def reentrant_uri_guard(user_id):
            self.assertEqual(user_id, A)
            changed.append(self.f.session.switch(
                H1, receipt['session'], receipt['generation'],
                receipt['csrf'], PB, route_nonce=receipt['route_nonce']))
            return None

        with self.assertRaisesRegex(ProfileSessionDenied, 'Stale'):
            self.f.session.authorize(
                H1, receipt['session'], receipt['generation'],
                assert_uri=reentrant_uri_guard, route_nonce=receipt['route_nonce'])
        self.assertEqual(changed[0]['user_id'], B)
        self.assertTrue(any(token == old_token
                            for token, _ in self.f.revoked))
        self.assertEqual(self.f.session.session_count(), 0)
        with self.assertRaises(ProfileSessionDenied):
            self.f.session.authorize(
                H1, receipt['session'], changed[0]['generation'],
                assert_uri=lambda uid: self.assertEqual(uid, B), route_nonce=receipt['route_nonce'])

    def test_explicit_false_uri_guard_fails_closed(self):
        receipt = self.f.open()
        token = self.f.authorize(receipt)
        with self.assertRaisesRegex(ProfileSessionDenied, 'URI guard denied'):
            self.f.session.authorize(
                H1, receipt['session'], receipt['generation'],
                assert_uri=lambda uid: False, route_nonce=receipt['route_nonce'])
        self.assertEqual(self.f.session.session_count(), 0)
        self.assertTrue(any(item == token for item, _ in self.f.revoked))
        with self.assertRaises(ProfileSessionDenied):
            self.f.authorize(receipt)

    def test_same_browser_device_label_gets_unique_native_device_id(self):
        left = self.f.open(device='same-label')
        right = self.f.open(device='same-label')
        self.assertNotEqual(left['session'], right['session'])
        self.assertEqual(len({device for _, device in self.f.tokens.values()}), 2)
        for uid, device in self.f.tokens.values():
            self.assertEqual(uid, A)
            self.assertTrue(device.startswith('ha-browser-'))
            self.assertNotEqual(device, 'same-label')

    def test_forged_jellyfin_identity_revokes_wrong_native_token(self):
        def forged(uid, device):
            return {'token': 'private-nonnative-forged-token-' + 'x' * 24,
                    'user_id': B}
        self.f.session._issue = forged
        with self.assertRaisesRegex(ProfileSessionDenied, 'wrong browser identity'):
            self.f.open()
        self.assertEqual(len(self.f.revoked), 1)
        self.assertEqual(self.f.session.session_count(), 0)

    def test_prune_unlinks_expired_before_reentrant_native_revoke(self):
        expired = self.f.open()
        expired_token = self.f.authorize(expired)
        self.f.now = 221
        normal_revoke = self.f.revoke
        nested_receipts = []

        def callback_revoke(token, device):
            if token == expired_token and not nested_receipts:
                # Simulates a Jellyfin native logout callback that
                # synchronously reenters open() and recursively prunes.
                nested_receipts.append(
                    self.f.session.open(H1, PA, device='nested-device'))
            return normal_revoke(token, device)

        self.f.session._revoke = callback_revoke
        new = self.f.session.open(H1, PB, device='outer-device')
        self.assertEqual(len(nested_receipts), 1)
        self.assertEqual(sum(token == expired_token
                             for token, _ in self.f.revoked), 1)
        self.assertEqual(self.f.session.session_count(), 2)
        self.assertIsInstance(self.f.authorize(nested_receipts[0]), str)
        self.assertIsInstance(self.f.authorize(new, uri_id=B), str)
        with self.assertRaises(ProfileSessionDenied):
            self.f.authorize(expired)

    def test_close_unlinks_before_reentrant_native_logout(self):
        old = self.f.open()
        old_token = self.f.authorize(old)
        base_revoke = self.f.revoke
        nested = []

        def callback_revoke(token, device):
            if token == old_token and not nested:
                nested.append(self.f.open(device='nested-device'))
            return base_revoke(token, device)

        self.f.session._revoke = callback_revoke
        self.f.session.close(H1, old['session'], 1, old['csrf'], route_nonce=old['route_nonce'])
        self.assertEqual(len(nested), 1)
        self.assertEqual(sum(token == old_token
                             for token, _ in self.f.revoked), 1)
        self.assertEqual(self.f.session.session_count(), 1)
        self.assertIsInstance(self.f.authorize(nested[0]), str)

    def test_revoke_profile_unlinks_before_reentrant_native_logout(self):
        old = self.f.open()
        old_token = self.f.authorize(old)
        base_revoke = self.f.revoke
        nested = []

        def callback_revoke(token, device):
            if token == old_token and not nested:
                nested.append(self.f.open(profile=PB, device='nested-device'))
            return base_revoke(token, device)

        self.f.session._revoke = callback_revoke
        self.f.session.revoke_profile(H1, PA)
        self.assertEqual(len(nested), 1)
        self.assertEqual(sum(token == old_token
                             for token, _ in self.f.revoked), 1)
        self.assertEqual(self.f.session.session_count(), 1)
        self.assertIsInstance(self.f.authorize(nested[0], uri_id=B), str)

    def test_reentrant_issue_cannot_overfill_browser_session_capacity(self):
        registry = BrowserProfileSessions(
            resolve=self.f.resolve, issue=self.f.issue,
            revoke=self.f.revoke, clock=lambda: self.f.now,
            max_sessions=1, ttl=120)
        original_issue = self.f.issue
        nested = []

        def callback_issue(uid, device):
            if not nested and not guard[0]:
                guard[0] = True
                nested.append(registry.open(H1, PA, device='nested-device'))
            return original_issue(uid, device)

        guard = [False]
        registry._issue = callback_issue
        with self.assertRaisesRegex(ProfileSessionDenied, 'Maximum active'):
            registry.open(H1, PB, device='outer-device')
        self.assertEqual(registry.session_count(), 1)
        self.assertEqual(len(nested), 1)
        self.assertEqual(len(self.f.tokens), 1)
        self.assertEqual(len(self.f.revoked), 1)

    def test_profile_revoke_invalidates_all_before_reentrant_native_callback(self):
        first = self.f.open(device='browser--1')
        second = self.f.open(device='browser--2')
        tokens = {self.f.authorize(first), self.f.authorize(second)}
        ordinary_revoke = self.f.revoke
        fresh = []
        saw_all_denied = []

        def callback_revoke(token, device):
            if not fresh:
                # Both previous handles must already be unavailable before
                # external native callbacks can start opening new profiles.
                for receipt in (first, second):
                    with self.assertRaises(ProfileSessionDenied):
                        self.f.authorize(receipt)
                saw_all_denied.append(True)
                with self.assertRaises(ProfileSessionDenied):
                    self.f.open(profile=PA, device='same-profile')
                fresh.append(self.f.open(profile=PB, device='new-profile'))
            return ordinary_revoke(token, device)

        self.f.session._revoke = callback_revoke
        self.f.session.revoke_profile(H1, PA)
        self.assertEqual(saw_all_denied, [True])
        self.assertEqual(len(fresh), 1)
        self.assertEqual(self.f.session.session_count(), 1)
        self.assertEqual(set(token for token, _ in self.f.revoked), tokens)
        self.assertIsInstance(self.f.authorize(fresh[0], uri_id=B), str)

    def test_expiry_get_unlinks_before_reentrant_backend_logout(self):
        expired = self.f.open()
        expired_token = self.f.authorize(expired)
        self.f.now = 221
        normal_revoke = self.f.revoke
        nested_receipts = []

        def callback_revoke(token, device):
            if token == expired_token and not nested_receipts:
                nested_receipts.append(
                    self.f.session.open(H1, PA, device='nested-device'))
            return normal_revoke(token, device)

        self.f.session._revoke = callback_revoke
        with self.assertRaises(ProfileSessionDenied):
            self.f.authorize(expired)
        self.assertEqual(len(nested_receipts), 1)
        self.assertEqual(sum(token == expired_token
                             for token, _ in self.f.revoked), 1)
        self.assertEqual(self.f.session.session_count(), 1)
        self.assertIsInstance(self.f.authorize(nested_receipts[0]), str)

    def test_prune_reentrant_revoke_failure_keeps_new_valid_session(self):
        expired = self.f.open()
        old_token = self.f.authorize(expired)
        self.f.now = 221
        ordinary_revoke = self.f.revoke
        nested_receipts = []

        def callback_revoke(token, device):
            if token == old_token:
                nested_receipts.append(
                    self.f.session.open(H1, PA, device='nested-device'))
                ordinary_revoke(token, device)
                raise RuntimeError('native callback failure after logout')
            return ordinary_revoke(token, device)

        self.f.session._revoke = callback_revoke
        outer = self.f.open(device='outer-device')
        self.assertEqual(len(nested_receipts), 1)
        self.assertEqual(self.f.session.session_count(), 2)
        self.assertEqual(sum(token == old_token
                             for token, _ in self.f.revoked), 1)
        self.assertIsInstance(self.f.authorize(outer), str)
        self.assertIsInstance(self.f.authorize(nested_receipts[0]), str)

    def test_closed_or_expired_sessions_pruned_before_session_cap(self):
        registry = BrowserProfileSessions(
            resolve=self.f.resolve, issue=self.f.issue, revoke=self.f.revoke,
            clock=lambda: self.f.now, ttl=120, max_sessions=1)
        first = registry.open(H1, PA, device='browser--1')
        with self.assertRaisesRegex(ProfileSessionDenied, 'Maximum'):
            registry.open(H1, PB, device='browser--2')
        registry.close(H1, first['session'], first['generation'], first['csrf'], route_nonce=first['route_nonce'])
        second = registry.open(H1, PB, device='browser--2')
        self.assertNotEqual(first['session'], second['session'])
        self.f.now += 121
        third = registry.open(H1, PA, device='browser--3')
        self.assertNotEqual(third['session'], second['session'])
        self.assertEqual(registry.session_count(), 1)

    def test_no_global_session_revoke_on_other_ha_user(self):
        first = self.f.open(ha=H1, profile=PA)
        second = self.f.open(ha=H2, profile=PA, device='browser--2')
        self.f.session.revoke_profile(H1, PA)
        with self.assertRaises(ProfileSessionDenied):
            self.f.authorize(first)
        self.assertIsInstance(self.f.authorize(second, ha=H2), str)


if __name__ == '__main__':
    unittest.main()
