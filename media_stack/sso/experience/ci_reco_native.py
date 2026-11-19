#!/usr/bin/env python3
"""Throwaway official Jellyfin 12.4 + pinned-source Reco+ native API smoke.

No HAOS, no externally forwarded port, no real credentials. Browser JavaScript
is forbidden; this test exercises server-side native client API functionality.
"""
import json
import os
import secrets
import sys
import time
from urllib.request import Request
from urllib.error import HTTPError, URLError

from je_seerr import ExperienceError, HTTP, authorization

ROOT = 'http://127.0.0.1:18098'
GUID = '6b1f3c52-8d0e-4f7a-9c41-2e5d7a90c3b8'


def api(path, token=None, data=None):
    headers = {'Content-Type': 'application/json', 'Accept': 'application/json',
               'Authorization': authorization(token) if token else
               'MediaBrowser Client="Media Stack Reco CI", Device="Disposable", '
               'DeviceId="media-stack-reco-ci", Version="1.0"'}
    req = Request(ROOT + path, method='POST' if data is not None else 'GET',
                  data=json.dumps(data).encode() if data is not None else None,
                  headers=headers)
    try:
        with HTTP.open(req, timeout=20) as response:
            status, raw = response.status, response.read(1024 * 1024)
    except HTTPError as exc:
        status, raw = exc.code, exc.read(1024 * 1024)
    except URLError:
        raise ExperienceError('Jellyfin Reco+ test server unavailable') from None
    try:
        return status, json.loads(raw) if raw else None
    except (json.JSONDecodeError, UnicodeDecodeError):
        return status, None


def require(path, token=None, data=None, expected=(200,)):
    status, result = api(path, token, data)
    if status not in expected:
        raise ExperienceError(f'Jellyfin native API test returned HTTP {status} on {path}')
    return result


def main():
    if os.environ.get('MEDIA_EXPERIENCE_DISPOSABLE') != '1':
        raise ExperienceError('Reco+ API tests require a disposable Jellyfin only')
    password = secrets.token_urlsafe(42)
    # Jellyfin Web may return HTTP 200 before native startup APIs finish
    # mounting its database/configuration. Only retry explicitly transient
    # HTTP 503; do not hide a permanent 4xx/5xx behind readiness waits.
    startup = {'ServerName': 'Reco+ CI Fixture', 'UICulture': 'en-US',
               'MetadataCountryCode': 'AU', 'PreferredMetadataLanguage': 'en'}
    for attempt in range(75):
        code, _ = api('/Startup/Configuration', data=startup)
        if code == 204:
            break
        if code != 503:
            raise ExperienceError(f'Unexpected Jellyfin startup HTTP {code}')
        time.sleep(2)
    else:
        raise ExperienceError('Jellyfin native startup API remained unavailable after readiness checks')
    require('/Startup/User')
    require('/Startup/User', data={'Name': 'admin', 'Password': password}, expected=(204,))
    require('/Startup/RemoteAccess', data={'EnableRemoteAccess': False,
                                           'EnableAutomaticPortMapping': False}, expected=(204,))
    require('/Startup/Complete', data={}, expected=(204,))
    admin = require('/Users/AuthenticateByName', data={'Username': 'admin', 'Pw': password})
    admin_token = admin['AccessToken']
    assert admin['User']['Policy']['IsAdministrator'] is True
    viewers = []
    for label in ('Alice', 'Bob'):
        passwd = secrets.token_urlsafe(36)
        user = require('/Users/New', admin_token, {'Name': 'Reco CI ' + label, 'Password': passwd})
        assert user['Policy']['IsAdministrator'] is False
        me = require('/Users/AuthenticateByName', data={'Username': 'Reco CI ' + label,
                                                        'Pw': passwd})
        assert me['User']['Policy']['IsAdministrator'] is False
        viewers.append((user['Id'], me['AccessToken']))
    plugins = require('/Plugins', admin_token)
    active = [p for p in plugins if p.get('Name') == 'Reco+' and
              str(p.get('Id', '')).replace('-', '').lower() == GUID.replace('-', '') and p.get('Status') == 'Active']
    if len(active) != 1:
        # Print only public plugin identity/status, never configuration or tokens.
        observed = [(str(p.get('Name', 'unknown'))[:64],
                     str(p.get('Status', 'unknown'))[:32],
                     str(p.get('Version', 'unknown'))[:24],
                     str(p.get('Id', 'unknown'))[:50])
                    for p in plugins if p.get('Name') == 'Reco+']
        raise ExperienceError('Pinned Reco+ not Active; observed ' + repr(observed))
    # Distinct native tokens, no shared administrator bearer nor Web script.
    for user_id, token in viewers:
        me = require('/Users/Me', token)
        if me['Id'].replace('-', '').lower() != user_id.replace('-', '').lower():
            raise ExperienceError('Native Jellyfin Reco+ session identity switched')
        response = require('/Items/Suggestions?Limit=8', token)
        if not isinstance(response, dict) or not isinstance(response.get('Items'), list):
            raise ExperienceError('Reco+ native Suggestions API not usable on Jellyfin 12.4')
        extended = require('/RecoPlus/Extended', token)
        if not isinstance(extended, dict):
            raise ExperienceError('Reco+ per-user native Extended API not usable')
        status, _ = api('/RecoPlus/Status', token)
        if status not in (401, 403):
            raise ExperienceError('Reco+ ordinary user could read admin-only plugin status')
        status, _ = api('/RecoPlus/client.js', token)
        if status != 404:
            raise ExperienceError('Reco+ browser JavaScript still accessible to native user')
    status = require('/RecoPlus/Status', admin_token)
    if not isinstance(status, dict):
        raise ExperienceError('Reco+ administrator status API unavailable')
    print('Reco+ 1.0.42 patched native plugin: two isolated non-admin sessions, Suggestions and per-user API passed')


if __name__ == '__main__':
    try:
        main()
    except (ExperienceError, AssertionError, KeyError, TypeError, ValueError) as exc:
        print(f'Reco+ native disposable contract failed: {exc}', file=sys.stderr)
        sys.exit(1)
