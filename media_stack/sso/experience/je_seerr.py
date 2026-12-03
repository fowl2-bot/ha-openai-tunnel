#!/usr/bin/env python3
"""Opt-in, disposable-only Jellyfin Enhanced <-> Seerr configuration adapter.

Plugin installation/secret collection is owned by the plugin-runtime stream.
This tool ONLY configures a previously installed Jellyfin Enhanced instance on
loopback, preserving unrelated plugin settings. No HAOS or external URL writes.
"""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler


class ExperienceError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    # Never forward the private Jellyfin admin token to a redirected host.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP = build_opener(NoRedirect)


def loopback(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost')
            or parsed.username or parsed.password or parsed.path not in ('', '/')
            or parsed.query or parsed.fragment or not parsed.port):
        raise ExperienceError('Only explicit localhost HTTP service URLs are accepted')
    return url.rstrip('/')


def private_secret(path):
    """Read a private regular file atomically, without following symlinks."""
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        raise ExperienceError('Unable to open private secret') from None
    with os.fdopen(fd, 'r', encoding='utf-8') as handle:
        mode = os.fstat(handle.fileno()).st_mode
        if not stat.S_ISREG(mode) or mode & 0o077:
            raise ExperienceError('Secret must be a regular file with mode 0600 or stricter')
        secret = handle.read(4097).strip()
    if len(secret) < 16 or len(secret) > 4096 or re.search(r'[\r\n\x00-\x1f]', secret):
        raise ExperienceError('Missing or invalid app-private secret')
    return secret


def desired_configuration(current, *, seerr_url, seerr_key, safe_web=False):
    """Preserve all unrelated JE settings; no implicit Seerr account grants.

    safe_web requires a genuinely isolated, non-admin web origin/session,
    NOT merely a different iframe or HA sidebar path. Default is API-only.
    """
    if not isinstance(current, dict):
        raise ExperienceError('Unexpected Jellyfin Enhanced configuration shape')
    if len(seerr_key) < 16 or any(c.isspace() for c in seerr_key):
        raise ExperienceError('Invalid Seerr secret')
    url = loopback(seerr_url)
    next_config = dict(current)
    next_config.update({
        'JellyseerrEnabled': True,
        'JellyseerrUrls': url,
        'JellyseerrApiKey': seerr_key,
        'JellyseerrAutoImportUsers': False,
        'JellyseerrShowSearchResults': safe_web,
        'JellyseerrShowAdvanced': False,
        'JellyseerrEnable4KRequests': False,
        'JellyseerrEnable4KTvRequests': False,
        'JellyseerrShowReportButton': False,
        'RecommendationsPageEnabled': safe_web,
        # JE 12 defaults to injecting JS; never let it run in HA's admin
        # localStorage origin (including inside same-origin iframes).
        'DisableScriptInjectionMiddleware': not safe_web,
        'DisableBrandingMiddleware': True,
    })
    return next_config


def authorization(token):
    # Jellyfin 12 does not reliably support legacy X-Emby-Token headers.
    if not re.fullmatch(r'[A-Za-z0-9._-]{16,4096}', token):
        raise ExperienceError('Invalid Jellyfin authorization token')
    return ('MediaBrowser Client="Media Stack Experience", Device="CI Container", '
            'DeviceId="media-stack-experience-ci", Version="1.0.0", '
            f'Token="{token}"')


def json_request(url, token, *, method='GET', data=None):
    payload = None if data is None else json.dumps(data, separators=(',', ':')).encode()
    request = Request(url, data=payload, method=method, headers={
        'Authorization': authorization(token),
        'Accept': 'application/json',
        'Content-Type': 'application/json',
    })
    try:
        with HTTP.open(request, timeout=12) as response:
            raw = response.read(1024 * 1024)
            if len(raw) == 1024 * 1024:
                raise ExperienceError('Oversized Jellyfin response')
            if not raw:
                return None
            return json.loads(raw)
    except (HTTPError, URLError, json.JSONDecodeError) as exc:
        # Never log response bodies or authentication/Seerr secret headers.
        raise ExperienceError(f'Jellyfin API {method} failed ({type(exc).__name__})') from None



def login_admin(base_url, password):
    """Exchange existing root-only Jellyfin admin password for a transient token.

    Reuses the native Jellyfin sign-in flow, never storing or printing the token.
    """
    if not 16 <= len(password) <= 512 or '\x00' in password:
        raise ExperienceError('Invalid Jellyfin administrator password')
    base_url = loopback(base_url)
    payload = json.dumps({'Username': 'admin', 'Pw': password}).encode('utf-8')
    request = Request(base_url + '/Users/AuthenticateByName', data=payload, method='POST',
                      headers={'Authorization':
                               'MediaBrowser Client="Media Stack Experience", Device="CI Container", '
                               'DeviceId="media-stack-experience-ci", Version="1.0.0"',
                               'Content-Type': 'application/json'})
    try:
        with HTTP.open(request, timeout=12) as response:
            raw = response.read(128 * 1024)
            if response.status != 200:
                raise ExperienceError('Jellyfin admin sign-in failed')
            result = json.loads(raw)
    except (HTTPError, URLError, json.JSONDecodeError):
        raise ExperienceError('Jellyfin admin sign-in failed') from None
    # Never use an ordinary viewer token to update server-wide JE settings.
    if result.get('User', {}).get('Policy', {}).get('IsAdministrator') is not True:
        raise ExperienceError('Jellyfin sign-in is not an administrator')
    token = result.get('AccessToken')
    if not isinstance(token, str):
        raise ExperienceError('Jellyfin did not return a token')
    authorization(token)  # validates input before it can become a header
    return token


def select_plugin(plugins):
    found = [p for p in plugins if p.get('Name') == 'Jellyfin Enhanced'
             and p.get('Status') == 'Active']
    if len(found) != 1 or not re.fullmatch(r'[0-9a-fA-F-]{32,36}', str(found[0].get('Id', ''))):
        raise ExperienceError('Exactly one active Jellyfin Enhanced plugin is required')
    if not str(found[0].get('Version', '')).startswith('12.'):
        raise ExperienceError('Jellyfin Enhanced 12.x plugin required')
    return found[0]['Id']


def configure(base_url, token, seerr_url, seerr_key, *, apply=False, preview=False, safe_web=False):
    base_url = loopback(base_url)
    if safe_web:
        # This prototype cannot prove origin/user isolation and must not
        # enable third-party JS by itself, even in a disposable container.
        raise ExperienceError('Web injection requires profiles-stream isolation review')
    plugins = json_request(base_url + '/Plugins', token)
    plugin_id = select_plugin(plugins)
    path = base_url + '/Plugins/' + plugin_id + '/Configuration'
    current = json_request(path, token)
    desired = desired_configuration(current, seerr_url=seerr_url,
                                    seerr_key=seerr_key)
    changed = [name for name, value in desired.items() if current.get(name) != value]
    if apply:
        if not (os.environ.get('MEDIA_EXPERIENCE_DISPOSABLE') == '1' or
                (preview and os.environ.get('MEDIA_STACK_SSO_PROTOTYPE') == 'true'
                 and os.geteuid() == 0)):
            raise ExperienceError('Refusing writes outside the authorized preview/CI')
        if changed:
            json_request(path, token, method='POST', data=desired)
            actual = json_request(path, token)
            if any(actual.get(field) != desired[field] for field in changed):
                raise ExperienceError('Jellyfin did not persist expected settings')
    # Names only, never print values; even a full config can contain other secrets.
    return {'mode': 'disposable-applied' if apply else 'read-only-plan',
            'web_injection': False, 'changed_fields': sorted(changed)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jellyfin-url', default='http://127.0.0.1:8096')
    parser.add_argument('--seerr-url', default='http://127.0.0.1:5056')
    auth = parser.add_mutually_exclusive_group(required=True)
    auth.add_argument('--jellyfin-token-file')
    auth.add_argument('--jellyfin-admin-password-file')
    parser.add_argument('--seerr-key-file', required=True)
    parser.add_argument('--apply-disposable', action='store_true')
    parser.add_argument('--apply-preview', action='store_true')
    args = parser.parse_args()
    try:
        token = (private_secret(args.jellyfin_token_file)
                 if args.jellyfin_token_file else
                 login_admin(args.jellyfin_url, private_secret(args.jellyfin_admin_password_file)))
        if args.apply_preview and args.apply_disposable:
            raise ExperienceError('Select only one JE apply mode')
        result = configure(args.jellyfin_url, token,
                           args.seerr_url, private_secret(args.seerr_key_file),
                           apply=args.apply_disposable or args.apply_preview,
                           preview=args.apply_preview)
        print(json.dumps(result, sort_keys=True))
    except (ExperienceError, OSError, ValueError) as exc:
        print(f'Experience configuration refused: {exc}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
