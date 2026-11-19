#!/usr/bin/env python3
"""Initialize throwaway Jellyfin, configure JE, exercise mocked Seerr identity flow.

Must run on CI host with docker-jellyfin.sh's loopback bound port; never live HA.
All generated credentials are private to a temporary directory and never logged.
"""
import json
import os
from pathlib import Path
import secrets
import stat
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request

from je_seerr import ExperienceError, HTTP, authorization, configure

BASE = 'http://127.0.0.1:18096'


def call(path, body=None, token=None):
    payload = None if body is None else json.dumps(body).encode()
    headers = {'Content-Type': 'application/json',
               'Authorization': authorization(token) if token else
               'MediaBrowser Client="Media Stack Experience", Device="CI Container", '
               'DeviceId="media-stack-experience-ci", Version="1.0.0"'}
    req = Request(BASE + path, data=payload, headers=headers,
                  method='POST' if body is not None else 'GET')
    try:
        with HTTP.open(req, timeout=30) as res:
            status, raw = res.status, res.read(1024 * 1024)
    except HTTPError as exc:
        status, raw = exc.code, exc.read(1024 * 1024)
    except URLError:
        raise ExperienceError('Throwaway Jellyfin API unavailable') from None
    try:
        return status, json.loads(raw) if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        return status, {}


def ok(path, payload=None, token=None, expected=(200, 204)):
    status, data = call(path, payload, token)
    if status not in expected:
        raise ExperienceError(f'Throwaway Jellyfin {path} returned unexpected HTTP {status}')
    return data


def login(name, password):
    result = ok('/Users/AuthenticateByName', {'Username': name, 'Pw': password})
    token = result.get('AccessToken')
    if not isinstance(token, str) or len(token) < 16:
        raise ExperienceError('Missing login token')
    return token


def private(path, value):
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as file:
        file.write(value + '\n')


def main(root):
    if os.environ.get('MEDIA_EXPERIENCE_DISPOSABLE') != '1':
        raise ExperienceError('Refusing to initialize without disposable-only CI flag')
    root = Path(root)
    if not root.exists() or root.is_symlink():
        raise ExperienceError('Invalid CI temp directory')
    admin_password = secrets.token_urlsafe(40)
    ok('/Startup/Configuration', {'ServerName': 'Synthetic CI Jellyfin', 'UICulture': 'en-US',
                                  'MetadataCountryCode': 'AU', 'PreferredMetadataLanguage': 'en'},
       expected=(204,))
    # Jellyfin 12.4 startup POST expects a pre-existing user; its GET path
    # initializes the default first user (see StartupController.GetFirstUser).
    ok('/Startup/User')
    ok('/Startup/User', {'Name': 'admin', 'Password': admin_password}, expected=(204,))
    ok('/Startup/RemoteAccess', {'EnableRemoteAccess': False, 'EnableAutomaticPortMapping': False}, expected=(204,))
    ok('/Startup/Complete', {}, expected=(204,))
    admin_token = login('admin', admin_password)

    identities = []
    for i in ('allowed', 'denied'):
        password = secrets.token_urlsafe(40)
        user = ok('/Users/New', {'Name': 'Media Stack - ' + i.title(), 'Password': password}, admin_token)
        if user.get('Policy', {}).get('IsAdministrator') is not False or not user.get('Id'):
            raise ExperienceError('Created Jellyfin user is not confirmed non-admin')
        user_token = login('Media Stack - ' + i.title(), password)
        identities.append((user['Id'], user_token))

    allowed, denied = identities
    private(root / 'ci-seerr.key', 'synthetic-ci-key-not-for-production-12345678')
    private(root / 'ci-admin-password', admin_password)
    private(root / 'ci-allowed-token', allowed[1])
    private(root / 'ci-denied-token', denied[1])
    # A sidecar in the *same Docker network namespace* serves this fixture.
    fixture = {'key': 'synthetic-ci-key-not-for-production-12345678',
               'allowed': allowed[0], 'denied': denied[0]}
    private(root / 'fixture.json', json.dumps(fixture))
    private(root / 'ci-managed-profiles.json', json.dumps({'version': 1, 'profiles': [
        {'key': 'p-' + ('1' if index == 0 else '2') * 24,
         'name': name.title(), 'id': uid, 'created_by': 'synthetic-ci'}
        for index, (name, uid) in enumerate(zip(('allowed', 'denied'),
                                                 (allowed[0], denied[0])))
    ]}))
    print('Created two distinct non-admin Jellyfin users and a private synthetic Seerr fixture', flush=True)

    # Existing JE admin configuration might not be available until startup
    # finishes. Our adapter operates on the server API only and never injects JS.
    result = configure(BASE, admin_token, 'http://127.0.0.1:5056', fixture['key'], apply=True)
    if result['web_injection'] is not False:
        raise ExperienceError('JE web injection enabled unexpectedly')
    # All five private settings and, ultimately, the Seerr global key are
    # persisted in this XML. A shared `media` group or a 0644 file can allow
    # other services to impersonate any Seerr user via X-Api-User.
    config_path = root / 'config/plugins/configurations/Jellyfin.Plugin.JellyfinEnhanced.xml'
    if not config_path.is_file() or (stat.S_IMODE(config_path.stat().st_mode) & 0o077):
        raise ExperienceError('JE Seerr key XML readable by other service identities')
    # A Jellyfin viewer must not be able to read JE's server-wide API key.
    plugins = ok('/Plugins', token=admin_token)
    ids = [p.get('Id') for p in plugins if p.get('Name') == 'Jellyfin Enhanced']
    if len(ids) != 1:
        raise ExperienceError('JE plugin not found for negative security check')
    for identity in (allowed, denied):
        code, _ = call('/Plugins/' + ids[0] + '/Configuration', token=identity[1])
        if code not in (401, 403, 404):
            raise ExperienceError('Ordinary user can read JE administrator secrets')
    # JE private-config is intentionally 200 + {} for non-admin Web clients,
    # NOT HTTP 403. Validate the actual confidentiality contract rather than
    # insisting on an HTTP status that JE does not promise.
    for identity in (allowed, denied):
        code, private_config = call('/JellyfinEnhanced/private-config', token=identity[1])
        if code != 200 or private_config != {}:
            raise ExperienceError('JE non-admin private-config contained privileged details')
        code, bootstrap = call('/JellyfinEnhanced/bootstrap', token=identity[1])
        if code != 200 or not isinstance(bootstrap, dict):
            raise ExperienceError('JE non-admin bootstrap unavailable')
        if fixture['key'] in json.dumps(bootstrap) or bootstrap.get('privateConfig') not in (None, {}):
            raise ExperienceError('JE non-admin bootstrap exposed privileged configuration')
        code, roster = call('/JellyfinEnhanced/jellyseerr/user', token=identity[1])
        if code not in (401, 403, 404):
            raise ExperienceError('JE non-admin could enumerate Seerr household users')
    # Public-config is intentionally available before sign-in. Check every
    # permitted auth state for accidental global-key disclosure.
    for token in (None, allowed[1], admin_token):
        code, public = call('/JellyfinEnhanced/public-config', token=token)
        if code != 200 or fixture['key'] in json.dumps(public):
            raise ExperienceError('JE public configuration disclosed Seerr key or was unavailable')
    # Server-only JE must not expose optional browser payload URLs, even if
    # explicitly fetched on an authenticated HA-origin session.
    for js in ('script', 'js/plugin.js', 'bundle.js', 'bundle.js.map',
               'Configuration/jeAdmin.js'):
        status, _ = call('/JellyfinEnhanced/' + js, token=admin_token)
        if status != 404:
            raise ExperienceError('Server-only JE still exposes browser JS: ' + js)
    print('JE administrator secret not exposed by public config or viewer plugin config', flush=True)
    return True


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except (ExperienceError, OSError, KeyError, ValueError, IndexError) as exc:
        print(f'Disposable real Jellyfin bootstrap failed: {exc}', file=sys.stderr)
        raise SystemExit(1)
