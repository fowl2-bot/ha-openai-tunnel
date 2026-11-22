"""Offline, UNWIRED candidate for per-HA Seerr 3.5 Jellyfin Quick Connect.

Seerr's documented native Quick Connect endpoints support a least-privileged
session for an *existing* Jellyfin-linked Seerr user. This pure orchestration
contract deliberately does NOT enable the HA browser proxy: a separate nginx
per-request cookie-to-HA identity check and native race acceptance are needed.
Callers provide synthetic adapters in tests; no production socket or data path
imports this module. An admin must manually pre-provision accounts at rights=0.
"""
import re

from je_seerr import ExperienceError
from profile_seerr import _records, normalized_id

# Preview policy: NONE or ordinary REQUEST only. Other Seerr permissions,
# especially ADMIN (2) and user/request management, require separate review.
ACCEPTED_PERMISSIONS = (0, 32)
CODE = re.compile(r'^[1-9][0-9]{5}$')
SECRET = re.compile(r'^[A-Fa-f0-9]{8,128}$')
COOKIE = re.compile(r'^connect\.sid=[A-Za-z0-9%+/_=~.-]{12,4096}$')


def _verified_seerr_user(value, *, uid, seerr_id):
    if (not isinstance(value, dict) or type(value.get('id')) is not int or
            value['id'] != seerr_id or
            normalized_id(value.get('jellyfinUserId')) != uid or
            type(value.get('permissions')) is not int or
            value['permissions'] not in ACCEPTED_PERMISSIONS):
        raise ExperienceError('Seerr Quick Connect principal or rights mismatched')


def _safe_settings(seerr):
    settings = seerr.settings()
    # Reject automatic account creation entirely: Seerr can otherwise create
    # a missing Jellyfin account during Quick Connect with the current default.
    if (not isinstance(settings, dict) or
            settings.get('newPlexLogin') is not False or
            type(settings.get('defaultPermissions')) is not int or
            settings['defaultPermissions'] != 0):
        raise ExperienceError('Seerr account-creation settings are not fail-closed')


def prepare_existing_qc_session(ha_id, *, resolve_ha, jellyfin, seerr, authorize):
    """Return a candidate cookie ONLY after exact actor/user checks.

    seerr: .settings(), .call('GET', '/user?take=1000'), .initiate(),
    .authenticate(secret)->(user, cookie), .whoami(cookie). authorize(code,uid)
    MUST target verified Jellyfin uid, with admin bearer retained server-side.
    NOT safe to expose without per-request ingress/session binding + native tests.
    """
    if (not isinstance(ha_id, str) or not 1 <= len(ha_id) <= 128 or
            any(ord(ch) < 32 or ord(ch) == 127 for ch in ha_id)):
        raise ExperienceError('Invalid verified HA identity')
    identity = resolve_ha(ha_id)
    if (not isinstance(identity, dict) or identity.get('ha_id') != ha_id or
            not isinstance(identity.get('name'), str) or
            not identity['name'].startswith('Media Stack - ')):
        raise ExperienceError('Missing owner-bound HA/Jellyfin link')
    uid = normalized_id(identity.get('id'))
    jf = jellyfin(uid)
    if (not isinstance(jf, dict) or normalized_id(jf.get('Id')) != uid or
            jf.get('Name') != identity['name'] or
            not isinstance(jf.get('Policy'), dict) or
            jf['Policy'].get('IsAdministrator') is not False or
            jf['Policy'].get('IsDisabled') is not False):
        raise ExperienceError('Jellyfin user no longer matches HA owner')
    _safe_settings(seerr)
    record = _records(seerr).get(uid)
    if record is None:
        raise ExperienceError('Seerr account must be pre-provisioned, not auto-imported')
    _verified_seerr_user(record, uid=uid, seerr_id=record['id'])
    challenge = seerr.initiate()
    if (not isinstance(challenge, dict) or
            not isinstance(challenge.get('code'), str) or
            not CODE.fullmatch(challenge['code']) or
            not isinstance(challenge.get('secret'), str) or
            not SECRET.fullmatch(challenge['secret'])):
        raise ExperienceError('Malformed Seerr Quick Connect challenge')
    if authorize(challenge['code'], uid) is not True:
        raise ExperienceError('Jellyfin refused owner-bound Quick Connect')
    response = seerr.authenticate(challenge['secret'])
    if not isinstance(response, tuple) or len(response) != 2:
        raise ExperienceError('Malformed Seerr Quick Connect authentication')
    returned, cookie = response
    if not isinstance(cookie, str) or not COOKIE.fullmatch(cookie):
        # Seerr may have minted an upstream session, but without a validated
        # cookie it cannot be targeted for revocation. Never expose it.
        raise ExperienceError('Unsafe Seerr browser session cookie')
    try:
        return _verified_post_auth_session(ha_id, identity, uid, record,
                                           returned, cookie, resolve_ha,
                                           jellyfin, seerr)
    except Exception:
        # A session is already minted BEFORE the final principal and owner
        # checks. A fail-closed response alone would leave that session alive.
        # Logout MUST use the newly issued user cookie, never an admin key.
        try:
            if seerr.logout(cookie) is not True:
                raise ExperienceError('Seerr session logout was not confirmed')
        except Exception:
            raise ExperienceError(
                'Seerr rejected post-auth identity; session revocation unconfirmed') from None
        raise


def _verified_post_auth_session(ha_id, identity, uid, record, returned, cookie,
                                resolve_ha, jellyfin, seerr):
    _verified_seerr_user(returned, uid=uid, seerr_id=record['id'])
    _verified_seerr_user(seerr.whoami(cookie), uid=uid, seerr_id=record['id'])
    # Postflight changes must lead to logout before exposing a cookie.
    _safe_settings(seerr)
    still = _records(seerr).get(uid)
    _verified_seerr_user(still, uid=uid, seerr_id=record['id'])
    # A HA household profile can be transferred, disabled or renamed while
    # Jellyfin Quick Connect is awaiting approval. Revalidate both owners
    # AFTER Seerr has authenticated, not only before issuing the challenge.
    current = resolve_ha(ha_id)
    if (not isinstance(current, dict) or current.get('ha_id') != ha_id or
            current.get('id') != identity.get('id') or
            current.get('name') != identity.get('name')):
        raise ExperienceError('HA/Jellyfin owner changed during Quick Connect')
    current_jf = jellyfin(uid)
    if (not isinstance(current_jf, dict) or
            normalized_id(current_jf.get('Id')) != uid or
            current_jf.get('Name') != identity['name'] or
            not isinstance(current_jf.get('Policy'), dict) or
            current_jf['Policy'].get('IsAdministrator') is not False or
            current_jf['Policy'].get('IsDisabled') is not False):
        raise ExperienceError('Jellyfin ownership or policy changed during Quick Connect')
    return {'ha_id': ha_id, 'jellyfin_user_id': uid,
            'seerr_user_id': record['id'], 'cookie': cookie}
