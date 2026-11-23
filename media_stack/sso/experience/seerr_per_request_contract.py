"""UNWIRED per-request household guard; never an HTTP/nginx auth service.

The caller MUST supply a server-authenticated HA identity. Browser-supplied
principal headers, Seerr X-Api-Key/X-Api-User and the browser's own choice of
Jellyfin user are never trusted. Returns only an already-bound Seerr sid.
A real ingress remains disabled until independent native acceptance.
"""
from je_seerr import ExperienceError
from profile_seerr import normalized_id


def _owner(resolve_ha, ha_id):
    try:
        candidate = resolve_ha(ha_id)
        if (not isinstance(candidate, dict) or candidate.get('ha_id') != ha_id
                or not isinstance(candidate.get('name'), str)
                or not candidate['name'].startswith('Media Stack - ')):
            raise ExperienceError('HA household owner unavailable')
        uid = normalized_id(candidate.get('id'))
        return uid, candidate['name']
    except Exception:
        raise ExperienceError('HA household owner unavailable') from None


def _active_jellyfin(jellyfin, uid, name):
    try:
        account = jellyfin(uid)
        if (not isinstance(account, dict)
                or normalized_id(account.get('Id')) != uid
                or account.get('Name') != name
                or not isinstance(account.get('Policy'), dict)
                or account['Policy'].get('IsDisabled') is not False
                or account['Policy'].get('IsAdministrator') is not False):
            raise ExperienceError('Jellyfin household account disabled or elevated')
    except Exception:
        raise ExperienceError('Jellyfin household account disabled or elevated') from None


def authorize_household_request(ha_id, browser_cookies, *, resolve_ha,
                                jellyfin, sessions, whoami):
    """Fail closed if owner/Jellyfin status changes during Seerr whoami.

    The initial owner/Jellyfin verification runs before any Seerr lookup.
    The postflight check runs inside the whoami callback after obtaining
    Seerr's response and before the binder's final generation/TTL check.
    This does NOT make separately updated HA/Jellyfin/Seerr state atomic:
    production needs an independently verified revocation mechanism.
    """
    if (not isinstance(ha_id, str) or not 1 <= len(ha_id) <= 128 or
            any(ord(c) < 32 or ord(c) == 127 for c in ha_id)):
        raise ExperienceError('Invalid trusted HA user')
    uid, name = _owner(resolve_ha, ha_id)
    _active_jellyfin(jellyfin, uid, name)
    if _owner(resolve_ha, ha_id) != (uid, name):
        raise ExperienceError('HA owner changed during Jellyfin validation')

    def checked_whoami(cookie):
        result = whoami(cookie)
        # Seerr may take time to respond. Recheck owner and Jellyfin policy
        # AFTER that call, before the binding's final TTL/generation guard.
        if _owner(resolve_ha, ha_id) != (uid, name):
            raise ExperienceError('HA owner changed during Seerr authorisation')
        _active_jellyfin(jellyfin, uid, name)
        if _owner(resolve_ha, ha_id) != (uid, name):
            raise ExperienceError('HA owner changed during Seerr authorisation')
        return result

    # This LAST step validates HA mapping, Seerr rights, session generation
    # and TTL. A postflight failure causes compare-current revocation
    # inside the binder, preserving any newer verified installation.
    return sessions.authorize(
        ha_id, browser_cookies, resolve_ha=resolve_ha,
        whoami=checked_whoami)
