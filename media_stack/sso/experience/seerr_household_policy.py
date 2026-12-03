"""Seerr v3.5.2 household request-role policy; no live mutation.

Ordinary household members may request media, auto-approve and manage all
requests. They are NOT Seerr ADMIN, MANAGE_USERS, or MANAGE_SETTINGS.
Automatic registration of arbitrary Jellyfin accounts remains disabled.
Source-version bitmasks MUST be rechecked in an approved native runner.
"""
from je_seerr import ExperienceError

ADMIN = 2
MANAGE_USERS = 8
MANAGE_REQUESTS = 16
REQUEST = 32
AUTO_APPROVE = 128
HOUSEHOLD_PERMISSIONS = REQUEST | AUTO_APPROVE | MANAGE_REQUESTS  # 176
FORBIDDEN = ADMIN | MANAGE_USERS


def require_household_permissions(value):
    if type(value) is not int or value != HOUSEHOLD_PERMISSIONS:
        raise ExperienceError('Seerr household request-role permissions mismatched')
    return value


def require_household_settings(settings):
    # With automatic onboarding enabled, arbitrary Jellyfin accounts can
    # inherit MANAGE_REQUESTS. Household identities must be pre-approved.
    if (not isinstance(settings, dict) or
            settings.get('newPlexLogin') is not False or
            type(settings.get('defaultPermissions')) is not int or
            settings['defaultPermissions'] != HOUSEHOLD_PERMISSIONS):
        raise ExperienceError('Seerr household onboarding/default permissions unsafe')
    return settings
