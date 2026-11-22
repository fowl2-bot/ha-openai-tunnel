"""UNWIRED read-only preflight for a dedicated HA-household Seerr instance.

Not a Seerr API activation or permission grant. The upstream Seerr 3.5.2
household request management is shared among enrolled people. Therefore
the application is limited to an approved single-purpose HA household,
not an arbitrary shared Seerr or untrusted Jellyfin guest accounts.
No production code currently imports or invokes this module.
"""
from je_seerr import ExperienceError
from profile_seerr import normalized_id
from seerr_household_policy import (
    HOUSEHOLD_PERMISSIONS, ADMIN, require_household_permissions,
    require_household_settings)


def validate_dedicated_household(seerr, managed_ids):
    """Inspect complete Seerr roster; refuse unknown accounts or grants.

    Owner bootstrap id=1 is independently trusted and must hold ADMIN (2).
    All other users must match the exact managed Jellyfin whitelist and
    have the request + auto-approve + manage-requests role, no admin rights.
    No writes, auto-imports, corrections, account discovery fallbacks.
    """
    if not isinstance(managed_ids, (tuple, list, set, frozenset)):
        raise ExperienceError('Managed household IDs required')
    managed = [normalized_id(uid) for uid in managed_ids]
    if len(managed) != len(set(managed)):
        raise ExperienceError('Duplicate household user IDs')
    if not managed:
        raise ExperienceError('No managed household users')
    require_household_settings(seerr.settings())
    snapshot = seerr.call('GET', '/user?take=1000')
    if (not isinstance(snapshot, dict) or
            not isinstance(snapshot.get('results'), list) or
            not isinstance(snapshot.get('pageInfo'), dict)):
        raise ExperienceError('Incomplete dedicated Seerr roster')
    accounts = snapshot['results']
    info = snapshot['pageInfo']
    if (len(accounts) > 1000 or
            type(info.get('results')) is not int or info['results'] != len(accounts) or
            type(info.get('pages')) is not int or info['pages'] != 1 or
            type(info.get('page', 1)) is not int or info.get('page', 1) != 1):
        raise ExperienceError('Untrusted partial Seerr roster')
    seen_ids, seen_jellyfin, owner = set(), set(), None
    for account in accounts:
        if (not isinstance(account, dict) or
                type(account.get('id')) is not int or account['id'] <= 0 or
                account['id'] in seen_ids or
                type(account.get('permissions')) is not int):
            raise ExperienceError('Malformed or duplicated Seerr user')
        seen_ids.add(account['id'])
        if account['id'] == 1:
            if account['permissions'] & ADMIN != ADMIN:
                raise ExperienceError('Seerr owner bootstrap lost ADMIN')
            owner = account
            continue
        uid = normalized_id(account.get('jellyfinUserId'))
        if uid not in managed or uid in seen_jellyfin:
            raise ExperienceError('Unknown or duplicate dedicated Seerr household member')
        require_household_permissions(account['permissions'])
        seen_jellyfin.add(uid)
    if owner is None or seen_jellyfin != set(managed):
        raise ExperienceError('Dedicated Seerr owner or household user missing')
    return {'owner_seerr_id': 1, 'managed': len(managed),
            'household_permissions': HOUSEHOLD_PERMISSIONS, 'unmanaged': 0,
            'status': 'READ_ONLY_NOT_NATIVE_ACCEPTANCE'}
