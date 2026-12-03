"""Pure negative household HA/Jellyfin/Seerr request-guard tests, UNWIRED."""
import unittest
from unittest.mock import Mock

from je_seerr import ExperienceError
from seerr_per_request_contract import authorize_household_request
from seerr_session_binding import SeerrSessionBindings
from seerr_household_policy import HOUSEHOLD_PERMISSIONS

A = '11111111222233334444555555555555'
B = 'aaaaaaaa111122223333444444444444'
SID_A = 'connect.sid=alice-native-synthetic-test-sid'
SID_B = 'connect.sid=bob-native-synthetic-test-sid'


def fixture():
    sessions = SeerrSessionBindings(ttl=300)
    for ha, uid, seerr_id, sid in (
        ('ha-alice', A, 17, SID_A), ('ha-bob', B, 18, SID_B)
    ):
        sessions.install({'ha_id': ha, 'jellyfin_user_id': uid,
                          'seerr_user_id': seerr_id, 'cookie': sid})
    def ha_owner(ha):
        if ha == 'ha-alice':
            return {'ha_id': ha, 'id': A, 'name': 'Media Stack - Alice'}
        if ha == 'ha-bob':
            return {'ha_id': ha, 'id': B, 'name': 'Media Stack - Bob'}
        return None
    def jellyfin(uid):
        return {'Id': uid, 'Name': 'Media Stack - Alice' if uid == A else 'Media Stack - Bob',
                'Policy': {'IsDisabled': False, 'IsAdministrator': False}}
    def whoami(cookie):
        return {'id': 17 if cookie == SID_A else 18,
                'jellyfinUserId': A if cookie == SID_A else B,
                'permissions': HOUSEHOLD_PERMISSIONS}
    return sessions, ha_owner, jellyfin, whoami


class RequestGuardTests(unittest.TestCase):
    def call(self, *, user='ha-alice', cookie=SID_A, sessions=None,
             owner=None, jellyfin=None, whoami=None):
        original = fixture()
        return authorize_household_request(
            user, cookie, sessions=sessions or original[0],
            resolve_ha=owner or original[1],
            jellyfin=jellyfin or original[2], whoami=whoami or original[3])

    def test_two_household_members_get_only_their_own_sid(self):
        sessions, owner, jellyfin, whoami = fixture()
        self.assertEqual(self.call(user='ha-alice', cookie=SID_A, sessions=sessions,
                                   owner=owner, jellyfin=jellyfin, whoami=whoami), SID_A)
        self.assertEqual(self.call(user='ha-bob', cookie=SID_B, sessions=sessions,
                                   owner=owner, jellyfin=jellyfin, whoami=whoami), SID_B)
        with self.assertRaises(ExperienceError):
            self.call(user='ha-bob', cookie=SID_A, sessions=sessions,
                      owner=owner, jellyfin=jellyfin, whoami=whoami)

    def test_jellyfin_disabled_or_admin_refused_before_seerr_request(self):
        for new_policy in (
            {'IsDisabled': True, 'IsAdministrator': False},
            {'IsDisabled': False, 'IsAdministrator': True},
            {'IsDisabled': False, 'IsAdministrator': 0},
            {'IsDisabled': None, 'IsAdministrator': False},
            {}):
            sessions, owner, jellyfin, whoami = fixture()
            seerr = Mock(side_effect=whoami)
            def changed(uid):
                result = jellyfin(uid)
                result['Policy'] = new_policy
                return result
            with self.subTest(new_policy=new_policy), self.assertRaisesRegex(
                    ExperienceError, 'disabled or elevated'):
                self.call(sessions=sessions, owner=owner,
                          jellyfin=changed, whoami=seerr)
            seerr.assert_not_called()

    def test_mismatched_jellyfin_identity_name_and_errors_fail_closed(self):
        for changed in (
            lambda user: dict(user, Id=B),
            lambda user: dict(user, Name='Media Stack - Charlie'),
            lambda user: dict(user, Policy=None),
            lambda user: None
        ):
            sessions, owner, jellyfin, whoami = fixture()
            seerr = Mock(side_effect=whoami)
            with self.subTest(changed=changed), self.assertRaises(ExperienceError):
                self.call(sessions=sessions, owner=owner,
                          jellyfin=lambda uid: changed(jellyfin(uid)), whoami=seerr)
            seerr.assert_not_called()
        sessions, owner, _, whoami = fixture()
        with self.assertRaisesRegex(ExperienceError, 'disabled or elevated'):
            self.call(sessions=sessions, owner=owner,
                      jellyfin=lambda _: (_ for _ in ()).throw(OSError('not reachable')),
                      whoami=whoami)

    def test_changed_ha_owner_during_jellyfin_lookup_refused_without_seerr(self):
        sessions, owner, jellyfin, whoami = fixture()
        called = 0
        def changed(ha):
            nonlocal called
            called += 1
            result = owner(ha)
            if called >= 2:
                return dict(result, id=B)
            return result
        seerr = Mock(side_effect=whoami)
        with self.assertRaisesRegex(ExperienceError, 'owner changed'):
            self.call(sessions=sessions, owner=changed, jellyfin=jellyfin, whoami=seerr)
        seerr.assert_not_called()

    def test_unknown_ha_or_browser_selected_ha_id_refused(self):
        sessions, owner, jellyfin, whoami = fixture()
        for ha in ('', '\r\nX-User: admin', 'ha-unknown', 'ha-admin'):
            with self.subTest(ha=ha), self.assertRaises(ExperienceError):
                self.call(user=ha, sessions=sessions, owner=owner,
                          jellyfin=jellyfin, whoami=whoami)

    def test_after_jellyfin_checks_session_revocation_denied(self):
        sessions, owner, jellyfin, whoami = fixture()
        def revoked_during_lookup(uid):
            result = jellyfin(uid)
            sessions.revoke('ha-alice')
            return result
        with self.assertRaisesRegex(ExperienceError, 'No current'):
            self.call(sessions=sessions, owner=owner,
                      jellyfin=revoked_during_lookup, whoami=whoami)

    def test_seerr_role_elevation_or_wrong_link_fails_after_jellyfin(self):
        for change in (
            {'id': 17, 'jellyfinUserId': A, 'permissions': 2},
            {'id': 18, 'jellyfinUserId': A, 'permissions': HOUSEHOLD_PERMISSIONS},
            {'id': 17, 'jellyfinUserId': B, 'permissions': HOUSEHOLD_PERMISSIONS},
        ):
            sessions, owner, jellyfin, _ = fixture()
            with self.subTest(change=change), self.assertRaises(ExperienceError):
                self.call(sessions=sessions, owner=owner,
                          jellyfin=jellyfin, whoami=lambda _: change)

    def test_jellyfin_disabled_during_slow_seerr_whoami_is_refused(self):
        for policy in (
            {'IsDisabled': True, 'IsAdministrator': False},
            {'IsDisabled': False, 'IsAdministrator': True},
        ):
            sessions, owner, jellyfin, whoami = fixture()
            current = {'policy': {'IsDisabled': False, 'IsAdministrator': False}}
            def mutable_jellyfin(uid):
                account = jellyfin(uid)
                account['Policy'] = current['policy']
                return account
            def slow_seerr(cookie):
                current['policy'] = policy
                return whoami(cookie)
            with self.subTest(policy=policy), self.assertRaisesRegex(
                    ExperienceError, 'principal or rights revoked'):
                self.call(sessions=sessions, owner=owner, jellyfin=mutable_jellyfin,
                          whoami=slow_seerr)
            self.assertNotIn('ha-alice', sessions._sessions)

    def test_ha_owner_transfer_during_seerr_whoami_refused(self):
        sessions, owner, jellyfin, whoami = fixture()
        current = {'uid': A}
        def changing_owner(ha):
            result = owner(ha)
            if ha == 'ha-alice':
                result = dict(result, id=current['uid'])
            return result
        def seerr_reassigns(cookie):
            current['uid'] = B
            return whoami(cookie)
        with self.assertRaisesRegex(ExperienceError, 'principal or rights revoked'):
            self.call(sessions=sessions, owner=changing_owner,
                      jellyfin=jellyfin, whoami=seerr_reassigns)
        self.assertNotIn('ha-alice', sessions._sessions)

    def test_postflight_jellyfin_outage_fails_closed(self):
        sessions, owner, jellyfin, whoami = fixture()
        calls = 0
        def transient_jellyfin(uid):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError('disposable synthetic outage')
            return jellyfin(uid)
        with self.assertRaisesRegex(ExperienceError, 'principal or rights revoked'):
            self.call(sessions=sessions, owner=owner,
                      jellyfin=transient_jellyfin, whoami=whoami)
        self.assertEqual(calls, 2)
        self.assertNotIn('ha-alice', sessions._sessions)

    def test_postflight_failure_does_not_revoke_new_rotated_binding(self):
        sessions, owner, jellyfin, whoami = fixture()
        newer = 'connect.sid=alice-newly-reissued-synthetic-test-sid'
        policy = {'IsDisabled': False, 'IsAdministrator': False}
        def mutable_jellyfin(uid):
            account = jellyfin(uid)
            account['Policy'] = dict(policy)
            return account
        def concurrent_rotation(cookie):
            sessions.install({'ha_id': 'ha-alice', 'jellyfin_user_id': A,
                              'seerr_user_id': 17, 'cookie': newer})
            policy['IsDisabled'] = True
            return whoami(cookie)
        with self.assertRaisesRegex(ExperienceError, 'principal or rights revoked'):
            self.call(sessions=sessions, owner=owner,
                      jellyfin=mutable_jellyfin, whoami=concurrent_rotation)
        self.assertEqual(sessions._sessions['ha-alice'][0],
                         sessions._digest(newer))
        policy['IsDisabled'] = False
        self.assertEqual(self.call(sessions=sessions, owner=owner,
                                   cookie=newer, jellyfin=mutable_jellyfin,
                                   whoami=lambda _: {'id': 17, 'jellyfinUserId': A,
                                                    'permissions': HOUSEHOLD_PERMISSIONS}),
                         newer)

    def test_real_binding_authorization_happens_after_jellyfin_policy_check(self):
        sessions, owner, jellyfin, whoami = fixture()
        events = []
        def audited_jellyfin(uid):
            events.append('jellyfin')
            return jellyfin(uid)
        def audited_whoami(cookie):
            events.append('seerr')
            return whoami(cookie)
        self.call(sessions=sessions, owner=owner,
                  jellyfin=audited_jellyfin, whoami=audited_whoami)
        self.assertEqual(events, ['jellyfin', 'seerr', 'jellyfin'])


if __name__ == '__main__':
    unittest.main()
