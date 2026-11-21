#!/usr/bin/env python3
"""Safely link separately managed Jellyfin household profiles into Seerr 3.5.

Experimental and strictly disposable for mutations. The initial Seerr default
REQUEST permission is NOT safe to inherit automatically: require defaultPermissions
== 0 before imports, verify all profile identities and post-import permissions.
Existing linked Seerr accounts are never silently reconfigured. Root-only
credentials, loopback HTTP, and no redirects; never logs tokens, passwords or keys.

2.2 owns profile creation, 2.6 owns Seerr key; integration must explicitly
opt in to this synchronization, with independent Nix/HAOS release verification.
"""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request

from je_seerr import ExperienceError, HTTP, loopback, login_admin, private_secret, json_request

UID = re.compile(r'^(?:[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})$')
PROFILE_KEY = re.compile(r'^p-[a-f0-9]{24}$')
PROFILE_NAME = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9 _.-]{0,30}[A-Za-z0-9])?$')


def normalized_id(value):
    if not isinstance(value, str) or not UID.fullmatch(value):
        raise ExperienceError('Invalid managed Jellyfin user ID')
    return value.lower().replace('-', '')


def private_json(path):
    """Root-owner, one-link, mode 0600 JSON. Untrusted state never selects an API target."""
    path = Path(path)
    parent = path.parent
    # The immediate private directory is not enough if a higher component
    # (e.g. /data/internal via a substituted symlink) changes its target.
    if (any(part.is_symlink() for part in parent.parents) or
            parent.is_symlink() or not parent.is_dir() or
            (parent.stat().st_mode & 0o077) or parent.stat().st_uid != os.geteuid()):
        raise ExperienceError('Unsafe managed profile directory')
    fd = None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                info.st_uid != os.geteuid() or (info.st_mode & 0o077) or
                info.st_size > 32768):
            raise ExperienceError('Unsafe managed profile state file')
        with os.fdopen(fd, 'rb') as file:
            fd = None
            payload = file.read(32769)
        if len(payload) > 32768:
            raise ExperienceError('Managed profile state too large')
        try:
            return json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ExperienceError('Corrupt managed profile state') from None
    except OSError:
        raise ExperienceError('Managed profile state unavailable') from None
    finally:
        if fd is not None:
            os.close(fd)


def managed_profiles(raw):
    if (not isinstance(raw, dict) or set(raw) != {'version', 'profiles'} or
            type(raw['version']) is not int or raw['version'] != 1 or
            not isinstance(raw['profiles'], list) or len(raw['profiles']) > 16):
        raise ExperienceError('Unsupported managed Jellyfin profile state')
    seen, names, keys = set(), set(), set()
    profiles = []
    for profile in raw['profiles']:
        if not isinstance(profile, dict) or set(profile) != {'key', 'name', 'id', 'created_by'}:
            raise ExperienceError('Unexpected managed Jellyfin profile shape')
        key, name, creator = (profile[field] for field in ('key', 'name', 'created_by'))
        uid = normalized_id(profile['id'])
        if (not isinstance(key, str) or not PROFILE_KEY.fullmatch(key) or
                not isinstance(name, str) or not PROFILE_NAME.fullmatch(name) or
                not isinstance(creator, str) or not 1 <= len(creator) <= 128 or
                any(ord(c) < 32 or ord(c) == 127 for c in creator)):
            raise ExperienceError('Untrusted Jellyfin profile entry')
        if uid in seen or name.casefold() in names or key in keys:
            raise ExperienceError('Duplicate managed Jellyfin profile')
        seen.add(uid)
        names.add(name.casefold())
        keys.add(key)
        profiles.append((uid, 'Media Stack - ' + name))
    return profiles


class SeerrAPI:
    def __init__(self, base, key):
        self.base = loopback(base)
        if (not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9+/]{24,256}={0,2}', key)):
            raise ExperienceError('Invalid Seerr private API key')
        self.key = key

    def call(self, method, path, data=None):
        if not re.fullmatch(r'/[a-z0-9/?=&-]{1,180}', path):
            raise ExperienceError('Unsupported Seerr API path')
        body = json.dumps(data, separators=(',', ':')).encode() if data is not None else None
        req = Request(self.base + '/api/v1' + path, data=body, method=method,
                      headers={'X-Api-Key': self.key, 'Content-Type': 'application/json',
                               'Accept': 'application/json'})
        try:
            with HTTP.open(req, timeout=12) as res:
                if res.status not in (200, 201):
                    raise ExperienceError('Seerr API returned unexpected status')
                payload = res.read(1024 * 1024 + 1)
                if len(payload) > 1024 * 1024:
                    raise ExperienceError('Oversized Seerr API response')
                return json.loads(payload) if payload else None
        except (HTTPError, URLError, UnicodeDecodeError, json.JSONDecodeError):
            raise ExperienceError('Seerr API unavailable, permission denied or malformed') from None


def _records(seerr):
    pages = seerr.call('GET', '/user?take=1000')
    if (not isinstance(pages, dict) or not isinstance(pages.get('results'), list) or
            not isinstance(pages.get('pageInfo'), dict)):
        raise ExperienceError('Seerr user list incomplete, truncated or malformed')
    page_info = pages['pageInfo']
    total, count = page_info.get('results'), len(pages['results'])
    # Do not interpret a truncated or paginated identity snapshot as evidence
    # that an account is missing: automatic re-import could duplicate identity.
    # The helper intentionally has no 'fetch next page' or write fallback.
    if (type(total) is not int or total < 0 or total > 1000 or count != total or
            type(page_info.get('pages')) is not int or
            page_info['pages'] not in ((0, 1) if total == 0 else (1,)) or
            type(page_info.get('page', 1)) is not int or
            page_info.get('page', 1) != 1 or count > 1000):
        raise ExperienceError('Seerr user list incomplete, truncated or malformed')
    seen = {}
    for account in pages['results']:
        if not isinstance(account, dict) or not account.get('jellyfinUserId'):
            continue
        uid = normalized_id(account['jellyfinUserId'])
        if uid in seen:
            raise ExperienceError('Duplicate Seerr accounts for Jellyfin ID')
        if (type(account.get('id')) is not int or account['id'] <= 0 or
                type(account.get('permissions')) is not int):
            raise ExperienceError('Malformed linked Seerr account')
        seen[uid] = account
    return seen


def link_profiles(raw, *, jellyfin, seerr, apply=False):
    """Validate ALL identities and settings before any imports; no privilege grants."""
    if apply and os.environ.get('MEDIA_EXPERIENCE_DISPOSABLE') != '1':
        raise ExperienceError('Refusing to modify Seerr outside a declared disposable fixture')
    profiles = managed_profiles(raw)
    for uid, expected_name in profiles:
        user = jellyfin(uid)
        if (not isinstance(user, dict) or normalized_id(user.get('Id')) != uid or
                user.get('Name') != expected_name or
                not isinstance(user.get('Policy'), dict) or
                user['Policy'].get('IsAdministrator') is not False or
                user['Policy'].get('IsDisabled') is not False):
            raise ExperienceError('Managed Jellyfin user identity or policy changed')

    current = _records(seerr)
    # A previous partial/raced import may have left unexpected privileges.
    # Never mistake 'already exists' for proof of an authorized human grant.
    # The root-owned operator must review nonzero existing rights; this helper
    # preserves them rather than automatically revoking legitimate grants.
    existing_nonzero = sum(uid in current and current[uid]['permissions'] != 0
                           for uid, _ in profiles)
    missing = [uid for uid, _ in profiles if uid not in current]
    if missing:
        settings = seerr.call('GET', '/settings/main')
        # Seerr defaults to REQUEST (32): import immediately grants those
        # rights. An admin must explicitly set this global baseline to zero
        # before automatic linking is permitted. Never mutate this setting here.
        if (not isinstance(settings, dict) or
                type(settings.get('defaultPermissions')) is not int or
                settings['defaultPermissions'] != 0):
            raise ExperienceError('Seerr default permissions must be NONE before new imports')
    if apply and missing:
        created = seerr.call('POST', '/user/import-from-jellyfin',
                             {'jellyfinUserIds': missing})
        if not isinstance(created, list) or len(created) != len(missing):
            raise ExperienceError('Seerr imported an unexpected number of profiles')
        imported_ids = set()
        for user in created:
            if not isinstance(user, dict):
                raise ExperienceError('Seerr imported an unauthorized account')
            imported_uid = normalized_id(user.get('jellyfinUserId'))
            if (imported_uid not in missing or imported_uid in imported_ids or
                    type(user.get('permissions')) is not int or user['permissions'] != 0):
                raise ExperienceError('Seerr imported an unauthorized account or gave it request permissions')
            imported_ids.add(imported_uid)
        # A concurrent administrator may change the import default after the
        # preflight read. This cannot make import atomic, but detects drift.
        settings_after = seerr.call('GET', '/settings/main')
        if (not isinstance(settings_after, dict) or
                type(settings_after.get('defaultPermissions')) is not int or
                settings_after['defaultPermissions'] != 0):
            raise ExperienceError('Seerr default permissions changed during import')
        current = _records(seerr)
        if any(uid not in current or current[uid]['permissions'] != 0 for uid in missing):
            raise ExperienceError('Seerr import was not persisted with zero permissions')
    return {'managed': len(profiles), 'linked': len(profiles) - len(missing),
            'awaiting_link': 0 if apply else len(missing),
            'imported_with_no_permissions': len(missing) if apply else 0,
            'preexisting_nonzero_permissions': existing_nonzero,
            'manual_review_required': existing_nonzero > 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profiles-file', required=True)
    parser.add_argument('--seerr-key-file', required=True)
    parser.add_argument('--jellyfin-admin-password-file', required=True)
    parser.add_argument('--jellyfin-url', default='http://127.0.0.1:8096')
    parser.add_argument('--seerr-url', default='http://127.0.0.1:5056')
    parser.add_argument('--apply-disposable', action='store_true')
    args = parser.parse_args()
    try:
        raw = private_json(args.profiles_file)
        token = login_admin(args.jellyfin_url, private_secret(args.jellyfin_admin_password_file))
        base = loopback(args.jellyfin_url)
        jellyfin = lambda uid: json_request(base + '/Users/' + quote(uid), token)
        seerr = SeerrAPI(args.seerr_url, private_secret(args.seerr_key_file))
        result = link_profiles(raw, jellyfin=jellyfin, seerr=seerr,
                               apply=args.apply_disposable)
        print(json.dumps(result, sort_keys=True))
    except (ExperienceError, OSError, ValueError, TypeError, KeyError) as exc:
        print(f'Seerr profile link refused: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
