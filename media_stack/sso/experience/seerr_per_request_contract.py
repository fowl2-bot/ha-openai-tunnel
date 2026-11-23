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


def authorize_household_request(ha_id, browser_cookies, *, resolve_ha,
                                jellyfin, sessions, whoami):
    """Fail closed on disabled/elevated Jellyfin user, changed HA owner or sid.

    Check HA/Jellyfin before invoking SeerrSessionBindings.authorize, so the
    binding's own final generation+TTL recheck occurs after these callbacks.
    Backend state can still change after checks: native ingress integration
    MUST provide reliable revoke/event invalidation and independent review.
    """
    if (not isinstance(ha_id, str) or not 1 <= len(ha_id) <= 128 or
            any(ord(c) < 32 or ord(c) == 127 for c in ha_id)):
        raise ExperienceError('Invalid trusted HA user')
    uid, name = _owner(resolve_ha, ha_id)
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
    if _owner(resolve_ha, ha_id) != (uid, name):
        raise ExperienceError('HA owner changed during Jellyfin validation')
    # This LAST step validates the current HA->Seerr mapping, genuine
    # cookie digest, native user rights and post-callback TTL/generation.
    # Do NOT call unconditional revoke() for a stale request: a different
    # newer valid login may have replaced the old session concurrently.
    return sessions.authorize(
        ha_id, browser_cookies, resolve_ha=resolve_ha, whoami=whoami)
