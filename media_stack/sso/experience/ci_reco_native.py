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
from urllib.parse import urlencode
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


def run_history(admin_token, viewers):
    """Require native Jellyfin history isolation and a Reco+ computation.

    The fixture library contains eight unique, original 2.2-generated AVIs;
    nothing touches a real Seerr account or any external TV/HAOS device.
    Empty Reco+ rankings are valid if the synthetic movies lack real metadata:
    the requirement is to ingest distinct user histories and finish a real
    native recommendation computation without leaking another user's data.
    """
    query = urlencode({'name': 'Reco CI Movies', 'collectionType': 'movies',
                       'paths': '/media-ci', 'refreshLibrary': 'true'})
    require('/Library/VirtualFolders?' + query, admin_token, {}, expected=(204,))
    fixture_movies = {}
    for _ in range(75):
        items = require('/Items?Recursive=true&IncludeItemTypes=Movie&Limit=100', viewers[0][1])
        if not isinstance(items, dict) or not isinstance(items.get('Items'), list):
            raise ExperienceError('Jellyfin indexed media list not usable')
        fixture_movies = {str(item.get('Name')): item.get('Id') for item in items['Items']
                          if str(item.get('Name', '')).startswith('Reco Fixture ')}
        if len(fixture_movies) >= 8:
            break
        time.sleep(2)
    if len(fixture_movies) < 8:
        raise ExperienceError('Not all eight disposable AVI movies were scanned by Jellyfin')
    movie_ids = sorted(fixture_movies.values())
    # Two profiles explicitly mark DIFFERENT titles watched. Jellyfin must
    # not attribute their play state to a common admin or shared Viewer.
    (alice_id, alice), (bob_id, bob) = viewers
    for token, watched in ((alice, movie_ids[0]), (bob, movie_ids[-1])):
        require('/UserPlayedItems/' + watched, token, {}, expected=(200, 204))
    for token, own, other in ((alice, movie_ids[0], movie_ids[-1]),
                              (bob, movie_ids[-1], movie_ids[0])):
        mine = require('/UserItems/' + own + '/UserData', token)
        different = require('/UserItems/' + other + '/UserData', token)
        if mine.get('Played') is not True or different.get('Played') is not False:
            raise ExperienceError('Jellyfin native users did not retain independent watched state')
    require('/RecoPlus/Recompute', admin_token, {}, expected=(202,))
    for attempt in range(75):
        computed = []
        for uid, _ in viewers:
            result = require('/RecoPlus/Preview?' + urlencode({'userId': uid}), admin_token)
            if not isinstance(result, dict):
                raise ExperienceError('Reco+ native admin preview was not JSON')
            computed.append(result.get('computedAt'))
        if all(computed):
            break
        time.sleep(2)
    else:
        raise ExperienceError('Reco+ did not compute native recommendations for both watched-state users')
    # Plugin admin preview must never expose another user's ranking to an
    # ordinary viewer, even if they guessed the known Jellyfin user ID.
    for user_id, token in viewers:
        other_id = bob_id if user_id == alice_id else alice_id
        status, _ = api('/RecoPlus/Preview?' + urlencode({'userId': other_id}), token)
        if status not in (401, 403):
            raise ExperienceError('Reco+ allowed viewer to inspect another profile history')
    print('Reco+ native library scan (8 original movies), two isolated watch histories and recompute passed')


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
    if os.environ.get('RECO_HISTORY_TEST') == '1':
        run_history(admin_token, viewers)
    print('Reco+ 1.0.42 patched native plugin: two isolated non-admin sessions, Suggestions and per-user API passed')


if __name__ == '__main__':
    try:
        main()
    except (ExperienceError, AssertionError, KeyError, TypeError, ValueError) as exc:
        print(f'Reco+ native disposable contract failed: {exc}', file=sys.stderr)
        sys.exit(1)
