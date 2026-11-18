#!/usr/bin/env python3
"""Live API contract check for a *disposable* Jellyfin Enhanced 12 + Seerr.

Run this INSIDE the isolated test container against 127.0.0.1:8096 after
plugin-runtime installs JE and profiles creates two distinct non-admin users.
Never run on the HAOS installation. No credentials in argv or output.
"""
import argparse
import json
import os
import secrets
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request
from je_seerr import HTTP

from je_seerr import ExperienceError, loopback, private_secret, authorization


def api(base, path, token, body=None):
    payload = None if body is None else json.dumps(body).encode()
    req = Request(base + path, data=payload,
                  headers={'Authorization': authorization(token), 'Accept': 'application/json',
                           'Content-Type': 'application/json'},
                  method='POST' if body is not None else 'GET')
    try:
        with HTTP.open(req, timeout=20) as resp:
            status, raw = resp.status, resp.read(512 * 1024)
    except HTTPError as exc:
        status, raw = exc.code, exc.read(512 * 1024)
    except URLError:
        raise ExperienceError('Jellyfin API transport unavailable') from None
    try:
        data = json.loads(raw) if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = {}
    return status, data


def require_nonadmin(base, token):
    status, me = api(base, '/Users/Me', token)
    if status != 200 or not isinstance(me, dict) or not me.get('Id'):
        raise ExperienceError('Non-admin test account could not authenticate')
    if me.get('Policy', {}).get('IsAdministrator') is not False:
        raise ExperienceError('Refusing privileged or unverified Jellyfin test identity')
    return me['Id']


def check(base, allowed_token, denied_token, *, mode, title, tmdb_id):
    if os.environ.get('MEDIA_EXPERIENCE_DISPOSABLE') != '1':
        raise ExperienceError('Only disposable integration environments may run this probe')
    base = loopback(base)
    allowed_user = require_nonadmin(base, allowed_token)
    denied_user = require_nonadmin(base, denied_token)
    if allowed_user == denied_user:
        raise ExperienceError('Allowed and denied identities must be distinct')

    path = '/JellyfinEnhanced/jellyseerr/'
    status, linked = api(base, path + 'user-status', allowed_token)
    if status != 200:
        raise ExperienceError('JE Seerr status endpoint unavailable')
    if mode == 'outage':
        # JE caches positive linked identities for 30 minutes and responses
        # for 10 minutes. Neither stale status nor a repeated search is a
        # reliable outage probe; use an uncached query with a random suffix.
        unique = 'media-stack-unavailable-' + secrets.token_hex(12)
        status, _ = api(base, path + 'search?' + urlencode({'query': unique}), allowed_token)
        if status not in (502, 503, 504):
            raise ExperienceError('Seerr outage was not surfaced as service-unavailable')
        status, _ = api(base, '/Items?Limit=1', allowed_token)
        if status != 200:
            raise ExperienceError('Seerr outage broke Jellyfin library browsing')
        return {'outage_handled': True, 'library_available': True}

    if (linked.get('reason') != 'linked' or not linked.get('active')
            or not linked.get('userFound')):
        raise ExperienceError('Requesting user is not linked to Seerr')
    _, denied_status = api(base, path + 'user-status', denied_token)
    if denied_status.get('reason') not in ('linked', 'blocked', 'unlinked'):
        raise ExperienceError('Denied user linkage state not recognized')
    status, search = api(base, path + 'search?' + urlencode({'query': title}), allowed_token)
    if status != 200 or not isinstance(search.get('results'), list):
        raise ExperienceError('Seerr search did not return usable results')
    hits = [r for r in search['results'] if r.get('id') == tmdb_id]
    if len(hits) != 1:
        raise ExperienceError('Synthetic absent movie did not appear in Seerr search')
    status, _ = api(base, path + 'discover/trending', allowed_token)
    if status != 200:
        raise ExperienceError('Seerr recommendation discovery did not load')
    request = {'mediaType': 'movie', 'mediaId': tmdb_id}
    status, _ = api(base, path + 'request', denied_token, request)
    if status not in (403, 404):
        raise ExperienceError('Non-requesting account could write to Seerr')
    status, response = api(base, path + 'request', allowed_token, request)
    if status not in (200, 201, 202):
        raise ExperienceError('Requesting account could not create Seerr request')
    status, movie = api(base, path + f'movie/{tmdb_id}', allowed_token)
    if status != 200 or not movie.get('mediaInfo'):
        raise ExperienceError('Created request not reflected in Seerr movie state')
    status, _ = api(base, '/Items?Limit=1', allowed_token)
    if status != 200:
        raise ExperienceError('Jellyfin library browsing failed after Seerr request')
    return {'per_user_request_permissions': True, 'search': True,
            'discovery': True, 'request_state': True, 'library_available': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jellyfin-url', default='http://127.0.0.1:8096')
    parser.add_argument('--allowed-token-file', required=True)
    parser.add_argument('--denied-token-file', required=True)
    parser.add_argument('--mode', choices=['working', 'outage'], default='working')
    parser.add_argument('--title', default='Media Stack Synthetic Film')
    parser.add_argument('--tmdb-id', type=int, default=12345678)
    args = parser.parse_args()
    try:
        if args.tmdb_id <= 0:
            raise ExperienceError('Synthetic TMDb ID required')
        result = check(args.jellyfin_url, private_secret(args.allowed_token_file),
                       private_secret(args.denied_token_file), mode=args.mode,
                       title=args.title, tmdb_id=args.tmdb_id)
        print(json.dumps(result, sort_keys=True))
    except (ExperienceError, OSError, ValueError) as exc:
        print(f'Experience probe refused: {exc}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
