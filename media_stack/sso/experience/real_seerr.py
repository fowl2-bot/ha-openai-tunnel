#!/usr/bin/env python3
"""Test JE against real Seerr 3.5.2, not a mocked API.

Disposable-only: two synthetic non-admin Jellyfin users, the official Seerr
container in Jellyfin's network namespace, and TMDB title 603 (The Matrix).
No Sonarr/Radarr endpoints or releases are used by this test. Never point it at
HAOS. It NEVER imports/creates Seerr users: a trusted disposable fixture
operator must separately pre-provision existing users with zero rights first.
It can test an explicit request grant/revoke only after this baseline passes.
"""
import http.client
import json
import os
from pathlib import Path
import re
import stat
import sys
from urllib.parse import urlsplit

from je_seerr import ExperienceError, configure, login_admin, private_secret, json_request, HTTP
from probe import check, api as jellyfin_api
from preboot import preboot, verify
from profile_seerr import SeerrAPI, private_json, link_profiles, _records, normalized_id

JF = 'http://127.0.0.1:18096'
SEERR = 'http://127.0.0.1:15055'


def request(method, path, *, data=None, key=None, cookie=None, user=None):
    encoded = json.dumps(data, separators=(',', ':')).encode() if data is not None else None
    headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    if key is not None:
        headers['X-Api-Key'] = key
    if user is not None:
        headers['X-Api-User'] = str(user)
    if cookie is not None:
        headers['Cookie'] = cookie
    conn = http.client.HTTPConnection('127.0.0.1', 15055, timeout=45)
    try:
        conn.request(method, '/api/v1' + path, body=encoded, headers=headers)
        res = conn.getresponse()
        code = res.status
        cookies = [v.split(';', 1)[0] for k, v in res.getheaders()
                   if k.lower() == 'set-cookie' and v.startswith('connect.sid=')]
        raw = res.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ExperienceError('Real Seerr response exceeded safety limit')
        try:
            value = json.loads(raw) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            value = {}
        return code, value, cookies
    except (OSError, http.client.HTTPException):
        raise ExperienceError('Real Seerr API transport unavailable') from None
    finally:
        conn.close()


def require(code, expected, message):
    if code not in expected:
        # Response bodies and headers may include secrets. Never dump them.
        raise ExperienceError(f'{message}: real Seerr HTTP {code}')


def existing_zero_rights_profiles(raw_profiles, *, jellyfin, seerr,
                                  allowed_id, denied_id):
    """Verify both manually provisioned native users BEFORE ANY rights writes.

    This gate deliberately invokes link_profiles in read-only mode and never
    calls /user/import-from-jellyfin, even for an isolated CI fixture. The
    operator must separately establish identities and zero rights without
    relying on Seerr's globally changeable import default.
    """
    ids = [normalized_id(allowed_id), normalized_id(denied_id)]
    if ids[0] == ids[1]:
        raise ExperienceError('Duplicate native Jellyfin household users')
    status = link_profiles(raw_profiles, jellyfin=jellyfin, seerr=seerr,
                           apply=False)
    if (status['managed'] != 2 or status['linked'] != 2 or
            status['awaiting_link'] != 0 or
            status['preexisting_nonzero_permissions'] != 0):
        raise ExperienceError(
            'Two pre-provisioned Seerr identities at NONE required; '
            'automatic imports and temporary grants are forbidden')
    settings = seerr.call('GET', '/settings/main')
    if (not isinstance(settings, dict) or
            settings.get('newPlexLogin') is not False or
            type(settings.get('defaultPermissions')) is not int or
            settings['defaultPermissions'] != 0):
        raise ExperienceError('Seerr auto-login creation must be disabled and default NONE')
    records = _records(seerr)
    if any(uid not in records or records[uid]['permissions'] != 0
           for uid in ids):
        raise ExperienceError('Pre-provisioned Seerr user rights changed during verification')
    return records[ids[0]], records[ids[1]]


def main(root):
    if os.environ.get('MEDIA_EXPERIENCE_DISPOSABLE') != '1':
        raise ExperienceError('Real Seerr integration requires disposable-only CI')
    root = Path(root)
    admin_password = private_secret(root / 'ci-admin-password')
    allowed_token = private_secret(root / 'ci-allowed-token')
    denied_token = private_secret(root / 'ci-denied-token')
    fixture = json.loads((root / 'fixture.json').read_text(encoding='utf-8'))
    allowed_id, denied_id = fixture['allowed'], fixture['denied']
    if allowed_id == denied_id:
        raise ExperienceError('CI account identities must differ')

    code, public, _ = request('GET', '/settings/public')
    require(code, (200,), 'Uninitialized Seerr status')
    if not isinstance(public, dict) or 'apiKey' in public:
        raise ExperienceError('Seerr unauthenticated public settings expose private key')
    code, login_answer, cookies = request('POST', '/auth/jellyfin', data={
        'username': 'admin', 'password': admin_password,
        'hostname': '127.0.0.1', 'port': 8096, 'urlBase': '', 'useSsl': False,
        'serverType': 2, 'email': 'synthetic-admin@example.invalid',
    })
    if code != 200:
        # Seerr errors are structured; report only a bounded code token, not
        # arbitrary upstream text containing credentials/URLs.
        reason = str(login_answer.get('error', 'unknown')) if isinstance(login_answer, dict) else 'unknown'
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', reason):
            reason = 'unrecognised'
        raise ExperienceError(f'Seerr first-run Jellyfin login returned HTTP {code} ({reason})')
    if len(cookies) != 1 or len(cookies[0]) > 4096:
        raise ExperienceError('Seerr did not issue a bounded session cookie')
    cookie = cookies[0]
    code, private, _ = request('GET', '/settings/main', cookie=cookie)
    require(code, (200,), 'Seerr private settings via admin cookie')
    key = private.get('apiKey')
    if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_+/=-]{24,256}', key):
        raise ExperienceError('Seerr administrator settings returned invalid key format')
    code, not_admin, _ = request('GET', '/settings/main')
    if code == 200 and isinstance(not_admin, dict) and not_admin.get('apiKey') == key:
        raise ExperienceError('Seerr global key accessible without authentication')
    code, _, _ = request('POST', '/settings/initialize', key=key)
    require(code, (200,), 'Seerr first-run completion')

    # Set a fail-closed initial setting only; NEVER import missing accounts.
    # A trusted fixture administrator must pre-provision two existing Seerr
    # accounts with exactly NONE rights, then rerun this test.
    code, _, _ = request('POST', '/settings/main', key=key,
                         data={'defaultPermissions': 0, 'newPlexLogin': False})
    require(code, (200,), 'Seerr initial no-request-permission/no-new-login policy')
    admin_token = login_admin(JF, admin_password)
    raw_profiles = private_json(root / 'ci-managed-profiles.json')
    api = SeerrAPI(SEERR, key)
    allowed, denied = existing_zero_rights_profiles(
        raw_profiles,
        jellyfin=lambda uid: json_request(JF + '/Users/' + uid, admin_token),
        seerr=api, allowed_id=allowed_id, denied_id=denied_id)
    for user, permissions in ((allowed, 32), (denied, 0)):
        code, _, _ = request('PUT', f"/user/{user['id']}", key=key,
                             data={'permissions': permissions})
        require(code, (200,), 'Setting least-privilege Seerr user permissions')
    code, denied_identity, _ = request('GET', '/auth/me', key=key, user=denied['id'])
    require(code, (200,), 'Seerr effective caller identity')
    if denied_identity.get('id') != denied['id'] or denied_identity.get('permissions') != 0:
        raise ExperienceError('Seerr does not scope the global key by X-Api-User')
    # No POST to /user/import-from-jellyfin is ever attempted by this runner,
    # including empty payloads. Native permission boundaries are tested using
    # an authenticated non-admin's actual forbidden /request operation.
    # The actual Seerr backend must refuse denied requests even with a valid
    # global API key; X-Api-User changes the effective principal.
    body = {'mediaType': 'movie', 'mediaId': 603}
    code, _, _ = request('POST', '/request', key=key, user=denied['id'], data=body)
    if code != 403:
        raise ExperienceError(f'Real Seerr denied user made request: HTTP {code}')
    print('Seerr 3.5.2 native auth, pre-provisioned identity, API key and permission gates passed', flush=True)

    repeat = link_profiles(raw_profiles,
                           jellyfin=lambda uid: json_request(JF + '/Users/' + uid, admin_token),
                           seerr=api, apply=False)
    if (repeat['imported_with_no_permissions'] or repeat['linked'] != 2 or
            repeat['awaiting_link'] != 0 or
            repeat['preexisting_nonzero_permissions'] != 1):
        raise ExperienceError('Seerr profile read-only reconciliation changed after explicit grant')
    result = configure(JF, admin_token, 'http://127.0.0.1:5055', key, apply=True)
    if result['web_injection']:
        raise ExperienceError('JE script injection became enabled after configuring real Seerr')
    cfg = root / 'config/plugins/configurations'
    plan = preboot(cfg)
    if plan['changed_fields'] or not verify(cfg):
        raise ExperienceError('Sealed JE startup configuration changed after real Seerr setup')
    xml = cfg / 'Jellyfin.Plugin.JellyfinEnhanced.xml'
    if stat.S_IMODE(xml.stat().st_mode) & 0o077:
        raise ExperienceError('Real Seerr global key is readable by another service UID')
    public = json_request(JF + '/JellyfinEnhanced/public-config', allowed_token)
    if key in json.dumps(public):
        raise ExperienceError('Real Seerr API key exposed in JE public configuration')
    req = __import__('urllib.request', fromlist=['Request']).Request(JF + '/web/index.html')
    with HTTP.open(req, timeout=15) as response:
        html = response.read(1024 * 1024)
        if response.status != 200 or b'/JellyfinEnhanced/script' in html:
            raise ExperienceError('JE injected script after real Seerr integration')
    result = check(JF, allowed_token, denied_token, mode='working',
                   title='The Matrix', tmdb_id=603)
    if not result.get('request_state'):
        raise ExperienceError('JE request not reflected in real Seerr')
    code, state, _ = request('GET', '/movie/603', key=key, user=allowed['id'])
    require(code, (200,), 'Seerr movie request status')
    if not state.get('mediaInfo') or not state['mediaInfo'].get('requests'):
        raise ExperienceError('Real Seerr did not persist the requested movie')
    # A JE session must not retain a stale privilege after Seerr revokes it.
    code, _, _ = request('PUT', f"/user/{allowed['id']}", key=key,
                         data={'permissions': 0})
    require(code, (200,), 'Seerr revoke approved requester')
    status, _ = jellyfin_api(JF, '/JellyfinEnhanced/jellyseerr/request',
                            allowed_token, {'mediaType': 'movie', 'mediaId': 550})
    if status not in (403, 404):
        raise ExperienceError(f'JE permitted media request after Seerr permission revocation: HTTP {status}')
    code, _, _ = request('GET', '/auth/me', key=key, user=allowed['id'])
    require(code, (200,), 'Seerr revoked user remains a valid profile identity')
    print('Real Seerr 3.5.2 + JE 12.16 pre-provisioned profile, revocation and request/status passed', flush=True)


if __name__ == '__main__':
    try:
        if len(sys.argv) != 2:
            raise ExperienceError('Expected CI temporary directory')
        main(sys.argv[1])
    except (ExperienceError, ValueError, OSError, TypeError, KeyError) as exc:
        print(f'Real Seerr disposable API integration failed: {exc}', file=sys.stderr)
        sys.exit(1)
