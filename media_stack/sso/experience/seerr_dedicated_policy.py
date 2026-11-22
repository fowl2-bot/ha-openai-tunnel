"""UNWIRED read-only preflight for a dedicated HA-household Seerr instance.

Not a Seerr API activation or permission grant. The upstream Seerr 3.5.2
source-only six-path zero-rights proposal changes default permission
semantics for *all* accounts. Therefore it is suitable ONLY for an explicitly
approved single-purpose HA household instance, not an arbitrary shared Seerr.
No production code currently imports or invokes this module.
"""
from je_seerr import ExperienceError
from profile_seerr import normalized_id

# Jellyfin/Seerr ordinary request permission; never an administrator grant.
REQUEST = 32


def validate_dedicated_household(seerr, managed_ids, approved_request_ids=()):
    """Inspect complete Seerr roster; refuse unknown accounts or grants.

    Owner bootstrap id=1 is independently trusted and must hold ADMIN (2).
    All other users must match the exact managed Jellyfin whitelist and
    have NONE or an explicitly approved REQUEST-only grant.
    No writes, auto-imports, corrections, account discovery fallbacks.
    """
    if not isinstance(managed_ids, (tuple, list, set, frozenset)):
        raise ExperienceError('Managed household IDs required')
    managed = [normalized_id(uid) for uid in managed_ids]
    approved = [normalized_id(uid) for uid in approved_request_ids]
    if len(managed) != len(set(managed)) or len(approved) != len(set(approved)):
        raise ExperienceError('Duplicate household user IDs')
    if not set(approved).issubset(set(managed)):
        raise ExperienceError('Unmanaged Seerr request grant')
    if not managed:
        raise ExperienceError('No managed household users')
    settings = seerr.settings()
    if (not isinstance(settings, dict) or
            settings.get('newPlexLogin') is not False or
            type(settings.get('defaultPermissions')) is not int or
            settings['defaultPermissions'] != 0):
        raise ExperienceError('Dedicated Seerr default/login policy unsafe')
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
            if account['permissions'] & 2 != 2:
                raise ExperienceError('Seerr owner bootstrap lost ADMIN')
            owner = account
            continue
        uid = normalized_id(account.get('jellyfinUserId'))
        if uid not in managed or uid in seen_jellyfin:
            raise ExperienceError('Unknown or duplicate dedicated Seerr household member')
        expected = REQUEST if uid in approved else 0
        if account['permissions'] != expected:
            raise ExperienceError('Unexpected existing Seerr user permissions')
        seen_jellyfin.add(uid)
    if owner is None or seen_jellyfin != set(managed):
        raise ExperienceError('Dedicated Seerr owner or household user missing')
    return {'owner_seerr_id': 1, 'managed': len(managed),
            'approved_requests': len(approved), 'unmanaged': 0,
            'status': 'READ_ONLY_NOT_NATIVE_ACCEPTANCE'}
