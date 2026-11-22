"""No real Jellyfin or Seerr: unexposed Quick Connect candidate contract."""
import unittest
from unittest.mock import Mock

from je_seerr import ExperienceError
from seerr_quickconnect_contract import prepare_existing_qc_session
from seerr_household_policy import HOUSEHOLD_PERMISSIONS

ALICE = '11111111222233334444555555555555'
BOB = 'aaaaaaaa111122223333444444444444'


def state(who='ha-alice', uid=ALICE, permissions=HOUSEHOLD_PERMISSIONS):
    record = {'id': 17, 'jellyfinUserId': uid, 'permissions': permissions}
    s = Mock()
    s.settings.return_value = {'newPlexLogin': False, 'defaultPermissions': HOUSEHOLD_PERMISSIONS}
    s.call.return_value = {'results': [record], 'pageInfo': {'results': 1, 'pages': 1}}
    s.initiate.return_value = {'code': '123456', 'secret': 'a' * 32}
    s.authenticate.return_value = (record.copy(), 'connect.sid=private-native-seerr-session')
    s.whoami.return_value = record.copy()
    s.logout.return_value = True
    resolve = Mock(return_value={'ha_id': who, 'id': uid, 'name': 'Media Stack - Alice'})
    jf = Mock(return_value={'Id': uid, 'Name': 'Media Stack - Alice',
                            'Policy': {'IsAdministrator': False, 'IsDisabled': False}})
    authorize = Mock(return_value=True)
    return s, resolve, jf, authorize


class CandidateQuickConnectTests(unittest.TestCase):
    def invoke(self, s, resolve, jf, authorize, ha='ha-alice'):
        return prepare_existing_qc_session(ha, resolve_ha=resolve, jellyfin=jf,
                                           seerr=s, authorize=authorize)

    def test_existing_nonadmin_only_no_browser_credentials_or_auto_import(self):
        s, resolve, jf, authorize = state()
        result = self.invoke(s, resolve, jf, authorize)
        self.assertEqual((result['ha_id'], result['seerr_user_id']), ('ha-alice', 17))
        authorize.assert_called_once_with('123456', ALICE)
        s.authenticate.assert_called_once_with('a' * 32)
        s.whoami.assert_called_once_with('connect.sid=private-native-seerr-session')
        self.assertFalse(any(c.args[0] != 'GET' for c in s.call.call_args_list))
        self.assertNotIn('admin', repr(result).lower())

    def test_wrong_ha_identity_never_initiates_quick_connect(self):
        s, resolve, jf, authorize = state()
        with self.assertRaisesRegex(ExperienceError, 'Missing owner'):
            self.invoke(s, resolve, jf, authorize, 'ha-bob')
        s.initiate.assert_not_called()
        authorize.assert_not_called()

    def test_disabled_or_privileged_jellyfin_user_never_initiates(self):
        for policy in ({'IsAdministrator': True, 'IsDisabled': False},
                       {'IsAdministrator': False, 'IsDisabled': True}):
            with self.subTest(policy=policy):
                s, resolve, jf, authorize = state()
                jf.return_value['Policy'] = policy
                with self.assertRaisesRegex(ExperienceError, 'Jellyfin user'):
                    self.invoke(s, resolve, jf, authorize)
                s.initiate.assert_not_called()

    def test_no_automatic_creation_when_account_absent_or_settings_unsafe(self):
        for bad_settings in ({'newPlexLogin': True, 'defaultPermissions': HOUSEHOLD_PERMISSIONS},
                             {'newPlexLogin': False, 'defaultPermissions': 32},
                             {'defaultPermissions': HOUSEHOLD_PERMISSIONS}):
            with self.subTest(bad_settings=bad_settings):
                s, resolve, jf, authorize = state()
                s.settings.return_value = bad_settings
                with self.assertRaisesRegex(ExperienceError, 'onboarding/default'):
                    self.invoke(s, resolve, jf, authorize)
                s.initiate.assert_not_called()
        s, resolve, jf, authorize = state()
        s.call.return_value = {'results': [], 'pageInfo': {'results': 0, 'pages': 0}}
        with self.assertRaisesRegex(ExperienceError, 'pre-provisioned'):
            self.invoke(s, resolve, jf, authorize)
        s.initiate.assert_not_called()

    def test_foreign_seerr_mapping_and_admin_bits_denied_before_challenge(self):
        for change in (lambda r: r.update(jellyfinUserId=BOB),
                       lambda r: r.update(permissions=2),
                       lambda r: r.update(permissions=40)):
            s, resolve, jf, authorize = state()
            record = s.call.return_value['results'][0]
            change(record)
            with self.assertRaises(ExperienceError):
                self.invoke(s, resolve, jf, authorize)
            s.initiate.assert_not_called()

    def test_changed_authenticated_user_denied_without_usable_cookie(self):
        for change in (lambda s: s.authenticate.return_value[0].update(jellyfinUserId=BOB),
                       lambda s: s.whoami.return_value.update(id=18),
                       lambda s: setattr(s, 'authenticate', Mock(return_value=(
                           {'id':17, 'jellyfinUserId':ALICE, 'permissions':HOUSEHOLD_PERMISSIONS},
                           'connect.sid=fake; Domain=evil.test')))):
            s, resolve, jf, authorize = state()
            change(s)
            with self.assertRaises(ExperienceError):
                self.invoke(s, resolve, jf, authorize)

    def test_ha_owner_switch_during_quick_connect_refused(self):
        for changed in ({'ha_id': 'ha-bob', 'id': ALICE,
                         'name': 'Media Stack - Alice'},
                        {'ha_id': 'ha-alice', 'id': BOB,
                         'name': 'Media Stack - Alice'},
                        {'ha_id': 'ha-alice', 'id': ALICE,
                         'name': 'Media Stack - Another'}):
            s, resolve, jf, authorize = state()
            resolve.side_effect = [resolve.return_value, changed]
            with self.subTest(changed=changed), self.assertRaisesRegex(
                    ExperienceError, 'owner changed'):
                self.invoke(s, resolve, jf, authorize)
            s.authenticate.assert_called_once()

    def test_jellyfin_account_change_during_challenge_refused(self):
        base = state()[2].return_value
        for changed in (
                dict(base, Name='Media Stack - Someone Else'),
                dict(base, Policy={'IsAdministrator': True, 'IsDisabled': False}),
                dict(base, Policy={'IsAdministrator': False, 'IsDisabled': True}),
                dict(base, Id=BOB)):
            s, resolve, jf, authorize = state()
            jf.side_effect = [jf.return_value, changed]
            with self.subTest(changed=changed), self.assertRaisesRegex(
                    ExperienceError, 'policy changed'):
                self.invoke(s, resolve, jf, authorize)
            s.authenticate.assert_called_once()

    def test_postauth_refusal_revokes_issued_cookie(self):
        s, resolve, jf, authorize = state()
        resolve.side_effect = [resolve.return_value,
                               dict(resolve.return_value, ha_id='ha-bob')]
        with self.assertRaisesRegex(ExperienceError, 'owner changed'):
            self.invoke(s, resolve, jf, authorize)
        s.logout.assert_called_once_with('connect.sid=private-native-seerr-session')

    def test_postauth_privilege_drift_revokes_issued_cookie(self):
        s, resolve, jf, authorize = state()
        s.whoami.return_value['permissions'] = 2
        with self.assertRaisesRegex(ExperienceError, 'principal or rights'):
            self.invoke(s, resolve, jf, authorize)
        s.logout.assert_called_once_with('connect.sid=private-native-seerr-session')

    def test_postauth_failed_logout_is_explicitly_unconfirmed(self):
        s, resolve, jf, authorize = state()
        s.whoami.return_value['permissions'] = 2
        s.logout.return_value = False
        with self.assertRaisesRegex(ExperienceError, 'revocation unconfirmed'):
            self.invoke(s, resolve, jf, authorize)
        s.logout.assert_called_once()

    def test_postauth_failed_logout_exception_is_explicitly_unconfirmed(self):
        s, resolve, jf, authorize = state()
        s.whoami.return_value['permissions'] = 2
        s.logout.side_effect = OSError('private loopback unavailable')
        with self.assertRaisesRegex(ExperienceError, 'revocation unconfirmed'):
            self.invoke(s, resolve, jf, authorize)
        s.logout.assert_called_once()

    def test_stable_recheck_retains_normal_user_cookie(self):
        s, resolve, jf, authorize = state()
        result = self.invoke(s, resolve, jf, authorize)
        self.assertEqual(result['cookie'], 'connect.sid=private-native-seerr-session')
        self.assertEqual(resolve.call_count, 2)
        self.assertEqual(jf.call_count, 2)
        s.logout.assert_not_called()

    def test_settings_drift_detected_after_authenticate(self):
        s, resolve, jf, authorize = state()
        s.settings.side_effect = [
            {'newPlexLogin': False, 'defaultPermissions': HOUSEHOLD_PERMISSIONS},
            {'newPlexLogin': True, 'defaultPermissions': HOUSEHOLD_PERMISSIONS}]
        with self.assertRaisesRegex(ExperienceError, 'onboarding/default'):
            self.invoke(s, resolve, jf, authorize)
        s.authenticate.assert_called_once()
        s.logout.assert_called_once_with('connect.sid=private-native-seerr-session')

    def test_rejects_non_hex_and_oversized_upstream_challenges(self):
        for secret in ('abcd-1234', 'base64/secret', 'a' * 129, 'ABCDEF0'):
            with self.subTest(secret=secret):
                s, resolve, jf, authorize = state()
                s.initiate.return_value['secret'] = secret
                with self.assertRaisesRegex(ExperienceError, 'Malformed'):
                    self.invoke(s, resolve, jf, authorize)
                authorize.assert_not_called()
                s.authenticate.assert_not_called()

    def test_complete_household_role_required_nonadmin(self):
        s, resolve, jf, authorize = state(permissions=HOUSEHOLD_PERMISSIONS)
        self.assertEqual(self.invoke(s, resolve, jf, authorize)['seerr_user_id'], 17)
        s, resolve, jf, authorize = state(permissions=32)
        with self.assertRaisesRegex(ExperienceError, 'rights'):
            self.invoke(s, resolve, jf, authorize)


if __name__ == '__main__':
    unittest.main()
