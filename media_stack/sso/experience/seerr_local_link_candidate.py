"""UNWIRED disposable-only Seerr zero-rights local-create + Jellyfin link candidate.

Seerr documents POST /user with an explicit permissions=0 field and
POST /user/:id/settings/linked-accounts/jellyfin/quickconnect for the CURRENT
authenticated Seerr user. This candidate tests whether those APIs could
avoid a global-default-permission import race. Exact 3.5.2 runtime behaviour,
authorization, durability and absence of privilege grants are UNVERIFIED.

NO production code imports this module. Do not run against household users,
live Seerr, real email addresses, or enable /seerr/* based on these tests.
"""
import hashlib
import secrets

from je_seerr import ExperienceError
from profile_seerr import normalized_id
from seerr_quickconnect_contract import COOKIE, CODE, SECRET


def _roster(seerr):
    """Require a complete, stable, untruncated administrative identity list."""
    page = seerr.call('GET', '/user?take=1000')
    if not isinstance(page, dict) or not isinstance(page.get('results'), list):
        raise ExperienceError('Malformed Seerr administrative user roster')
    info = page.get('pageInfo')
    if not isinstance(info, dict):
        raise ExperienceError('Missing Seerr roster pagination')
    results = page['results']
    if (type(info.get('results')) is not int or
            info['results'] != len(results) or len(results) > 1000 or
            type(info.get('pages')) is not int or
            info['pages'] != (0 if not results else 1) or
            type(info.get('page', 1)) is not int or info.get('page', 1) != 1):
        raise ExperienceError('Incomplete Seerr user roster')
    return results


def _actor(ha_id, resolve_ha, jellyfin):
    if (not isinstance(ha_id, str) or not 1 <= len(ha_id) <= 128 or
            any(ord(ch) < 32 or ord(ch) == 127 for ch in ha_id)):
        raise ExperienceError('Invalid HA identity')
    owned = resolve_ha(ha_id)
    if (not isinstance(owned, dict) or owned.get('ha_id') != ha_id or
            not isinstance(owned.get('name'), str) or
            not owned['name'].startswith('Media Stack - ')):
        raise ExperienceError('Unowned Jellyfin identity')
    uid = normalized_id(owned.get('id'))
    jf = jellyfin(uid)
    if (not isinstance(jf, dict) or normalized_id(jf.get('Id')) != uid or
            jf.get('Name') != owned['name'] or
            not isinstance(jf.get('Policy'), dict) or
            jf['Policy'].get('IsAdministrator') is not False or
            jf['Policy'].get('IsDisabled') is not False):
        raise ExperienceError('Invalid managed Jellyfin account')
    return uid


def _settings(seerr):
    settings = seerr.settings()
    if (not isinstance(settings, dict) or
            settings.get('newPlexLogin') is not False or
            type(settings.get('defaultPermissions')) is not int or
            settings['defaultPermissions'] != 0 or
            settings.get('localLogin') is not True):
        raise ExperienceError('Unsafe Seerr local provisioning settings')


def _zero_local(record, email):
    return (isinstance(record, dict) and
            type(record.get('id')) is int and record['id'] > 0 and
            record.get('email') == email and
            type(record.get('permissions')) is int and
            record['permissions'] == 0 and
            not record.get('jellyfinUserId'))


def _zero_linked(record, email, uid, sid):
    return (isinstance(record, dict) and record.get('email') == email and
            type(record.get('id')) is int and record['id'] == sid and
            type(record.get('permissions')) is int and
            record['permissions'] == 0 and
            normalized_id(record.get('jellyfinUserId')) == uid)


def propose_local_qc_link(ha_id, *, resolve_ha, jellyfin, seerr, authorize):
    """Synthetic API contract: returns only IDs, no credentials or cookies.

    Adapter methods for offline test doubles:
      settings(), call('GET', '/user?take=1000')
      create_local(email, username, password, permissions=0) -> account
      login_local(email, password) -> connect.sid cookie
      whoami(cookie) -> account
      initiate() -> {'code': str, 'secret': hex}
      link_cookie(cookie, seerr_id, secret) -> True only after HTTP 204
      logout(cookie) -> True only after confirmed logout
      authorize(code, jellyfin_uid) -> True only for verified managed user

    This does not guarantee atomic linking and deliberately leaves a zero-rights
    LOCAL orphan after failures. Replays reject it, never silently adopt it.
    """
    uid = _actor(ha_id, resolve_ha, jellyfin)
    _settings(seerr)
    digest = hashlib.sha256(ha_id.encode('utf-8')).hexdigest()[:24]
    email = f'media-{digest}@example.invalid'
    username = f'Media Stack fixture {digest}'
    before = _roster(seerr)
    if any(not isinstance(row, dict) for row in before):
        raise ExperienceError('Malformed Seerr existing account')
    if any(row.get('email') == email or (
            row.get('jellyfinUserId') and
            normalized_id(row['jellyfinUserId']) == uid) for row in before):
        raise ExperienceError('Existing account requires manual review, never recreated')

    # The request MUST carry permissions=0 inside the creation transaction:
    # do not substitute setting defaultPermissions then importing.
    password = secrets.token_urlsafe(48)
    created = seerr.create_local(email, username, password, permissions=0)
    if not _zero_local(created, email):
        raise ExperienceError('Seerr did not atomically create a zero-rights LOCAL account')
    sid = created['id']
    # Read independently: a server-side response alone cannot prove stored rights.
    roster = _roster(seerr)
    matches = [r for r in roster if r.get('id') == sid or
               r.get('email') == email]
    if len(matches) != 1 or not _zero_local(matches[0], email):
        raise ExperienceError('New Seerr local account not safely persisted at NONE')

    cookie = None
    try:
        cookie = seerr.login_local(email, password)
        if not isinstance(cookie, str) or not COOKIE.fullmatch(cookie):
            raise ExperienceError('Unsafe local-account Seerr cookie')
        me = seerr.whoami(cookie)
        if not _zero_local(me, email) or me['id'] != sid:
            raise ExperienceError('Seerr local session not bound to new account')
        challenge = seerr.initiate()
        if (not isinstance(challenge, dict) or
                not isinstance(challenge.get('code'), str) or
                not CODE.fullmatch(challenge['code']) or
                not isinstance(challenge.get('secret'), str) or
                not SECRET.fullmatch(challenge['secret'])):
            raise ExperienceError('Malformed Jellyfin Quick Connect challenge')
        if authorize(challenge['code'], uid) is not True:
            raise ExperienceError('Managed Jellyfin user refused Quick Connect')
        if seerr.link_cookie(cookie, sid, challenge['secret']) is not True:
            raise ExperienceError('Seerr did not confirm local-account Jellyfin link')
        _settings(seerr)
        current = [r for r in _roster(seerr)
                   if r.get('id') == sid or r.get('email') == email or
                   (r.get('jellyfinUserId') and normalized_id(r['jellyfinUserId']) == uid)]
        if len(current) != 1 or not _zero_linked(current[0], email, uid, sid):
            raise ExperienceError('Seerr Jellyfin link changed identity or rights')
        me = seerr.whoami(cookie)
        if (not isinstance(me, dict) or
                me.get('id') != sid or me.get('permissions') != 0 or
                (me.get('jellyfinUserId') and
                 normalized_id(me['jellyfinUserId']) != uid)):
            raise ExperienceError('Seerr session changed identity or permissions')
        return {'ha_id': ha_id, 'jellyfin_user_id': uid,
                'seerr_user_id': sid, 'permissions': 0}
    finally:
        if cookie is not None and seerr.logout(cookie) is not True:
            raise ExperienceError('Seerr local bootstrap session logout failed')
