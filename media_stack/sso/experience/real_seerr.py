#!/usr/bin/env python3
"""Test JE against real Seerr 3.5.2, not a mocked API.

Disposable-only: two synthetic non-admin Jellyfin users, the official Seerr
container in Jellyfin's network namespace, and TMDB title 603 (The Matrix).
No Sonarr/Radarr endpoints or releases are used by this test. Never point it at
HAOS. It NEVER imports/creates Seerr users: a trusted disposable fixture
operator must separately enrol the two trusted household members with the
request/auto-approve/manage-requests role, not Seerr administration.
It can temporarily revoke request rights to test a denied request.
"""
import http.client
import json
import os
from pathlib import Path
import re
import stat
import sys
from urllib.parse import unquote, urlsplit

from je_seerr import ExperienceError, configure, login_admin, private_secret, json_request, HTTP
from probe import check, api as jellyfin_api
from preboot import preboot, verify
from profile_seerr import SeerrAPI, private_json, link_profiles, _records, normalized_id
from seerr_household_policy import HOUSEHOLD_PERMISSIONS, require_household_settings
from seerr_dedicated_policy import validate_dedicated_household

JF = 'http://127.0.0.1:18096'
SEERR = 'http://127.0.0.1:15055'


def request(method, path, *, data=None, key=None, cookie=None, user=None, csrf=None):
    encoded = json.dumps(data, separators=(',', ':')).encode() if data is not None else None
    headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    if key is not None:
        headers['X-Api-Key'] = key
    if user is not None:
        headers['X-Api-User'] = str(user)
    if csrf is not None:
        if (not isinstance(csrf, tuple) or len(csrf) != 2 or
                not isinstance(csrf[0], str) or
                not re.fullmatch(r'_csrf=[A-Za-z0-9%_.~-]{8,512}', csrf[0]) or
                not isinstance(csrf[1], str) or
                not re.fullmatch(r'[A-Za-z0-9%_.~-]{8,512}', csrf[1])):
            raise ExperienceError('Invalid native Seerr CSRF cookie/token pair')
        headers['X-XSRF-TOKEN'] = csrf[1]
        headers['Cookie'] = (cookie + '; ' if cookie is not None else '') + csrf[0]
    elif cookie is not None:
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



def native_csrf_pair(cookie=None, *, require_present=False):
    """Fetch two CSRF cookies from the actual Seerr response (no logging).

    The token is tied to its _csrf cookie secret, NOT to a Jellyfin user
    or login session. An XSRF-TOKEN alone is never sufficient.
    """
    if cookie is not None:
        from seerr_quickconnect_contract import COOKIE
        if not COOKIE.fullmatch(cookie):
            raise ExperienceError('Invalid actual Seerr browser session cookie')
    conn = http.client.HTTPConnection('127.0.0.1', 15055, timeout=15)
    try:
        path = '/api/v1/auth/me' if cookie else '/api/v1/settings/public'
        headers = {'Accept': 'application/json'}
        if cookie:
            headers['Cookie'] = cookie
        conn.request('GET', path, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ExperienceError('Cannot mint Seerr CSRF pair from session')
        values = {}
        for name, raw in response.getheaders():
            if name.lower() != 'set-cookie':
                continue
            first = raw.split(';', 1)[0]
            if '=' not in first:
                continue
            label, value = first.split('=', 1)
            if label not in ('_csrf', 'XSRF-TOKEN'):
                continue
            if label in values:
                raise ExperienceError('Duplicate native Seerr CSRF cookie')
            values[label] = value
        response.read(1024 * 1024 + 1)
        if not values and not require_present:
            return None  # Initial Seerr setup may have CSRF disabled.
        if set(values) != {'_csrf', 'XSRF-TOKEN'}:
            raise ExperienceError('Seerr did not issue both required CSRF cookies')
        secret = '_csrf=' + values['_csrf']
        token = unquote(values['XSRF-TOKEN'])
        if (not re.fullmatch(r'_csrf=[A-Za-z0-9%_.~-]{8,512}', secret) or
                not re.fullmatch(r'[A-Za-z0-9%_.~-]{8,512}', token)):
            raise ExperienceError('Malformed native Seerr CSRF credential')
        return (secret, token)
    except (OSError, http.client.HTTPException):
        raise ExperienceError('Native Seerr CSRF handshake unavailable') from None
    finally:
        conn.close()


def verify_native_csrf_http(request_fn, allowed_cookie, denied_cookie, csrf_pairs):
    """Actual Seerr cookie-only CSRF proof, safely using nonexistent request.

    This does not simulate an account or modify media. A 404 with role176
    proves the authentication and CSRF middleware ran before the handler;
    a 403 on the same path with missing/mismatched token proves the CSRF
    middleware is active. It does not imply per-user token binding or TTL.
    """
    if (allowed_cookie == denied_cookie or
            set(csrf_pairs) != {allowed_cookie, denied_cookie} or
            csrf_pairs[allowed_cookie] == csrf_pairs[denied_cookie]):
        raise ExperienceError('Native two-user CSRF contexts must be distinct')
    missing_id = '/request/2147483647/approve'
    for cookie in (allowed_cookie, denied_cookie):
        status, _, _ = request_fn('POST', missing_id, cookie=cookie,
                                  csrf=csrf_pairs[cookie])
        require(status, (404,), 'Seerr valid user-cookie CSRF route read-through')
        status, _, _ = request_fn('POST', missing_id, cookie=cookie)
        require(status, (403,), 'Seerr missing native XSRF header rejection')
        other = denied_cookie if cookie == allowed_cookie else allowed_cookie
        status, _, _ = request_fn('POST', missing_id, cookie=cookie,
                                  csrf=(csrf_pairs[cookie][0],
                                        csrf_pairs[other][1]))
        require(status, (403,), 'Seerr mismatched native CSRF cookie/token')
    return True

def require(code, expected, message):
    if code not in expected:
        # Response bodies and headers may include secrets. Never dump them.
        raise ExperienceError(f'{message}: real Seerr HTTP {code}')



def require_native_csrf_enabled(request_fn, admin_key):
    """Fail closed on the real Seerr setting, not presumed POST 403s.

    Seerr 3.5.2 defaults network.csrfProtection=false; this setting is
    consumed when its HTTP middleware starts. A disposable operator must
    enable it, restart the isolated Seerr process and reissue authentic
    browser sessions BEFORE executing any native role acceptance.
    """
    code, network, _ = request_fn('GET', '/settings/network', key=admin_key)
    require(code, (200,), 'Read pinned Seerr CSRF network configuration')
    if (not isinstance(network, dict) or
            network.get('csrfProtection') is not True):
        raise ExperienceError(
            'Native Seerr CSRF is disabled: enable it, restart isolated '
            'Seerr and obtain fresh real browser cookies before testing')
    return True


def existing_household_profiles(raw_profiles, *, jellyfin, seerr,
                                allowed_id, denied_id):
    """Verify two known household members BEFORE the disposable negative test.

    Neither a login nor an automatic import proves household membership.
    The operator must pre-enrol both identities with REQUEST, AUTO_APPROVE,
    MANAGE_REQUESTS and without ADMIN/MANAGE_USERS.
    """
    ids = [normalized_id(allowed_id), normalized_id(denied_id)]
    if ids[0] == ids[1]:
        raise ExperienceError('Duplicate native Jellyfin household users')
    status = link_profiles(raw_profiles, jellyfin=jellyfin, seerr=seerr,
                           apply=False)
    if (status['managed'] != 2 or status['linked'] != 2 or
            status['awaiting_link'] != 0 or
            status['policy_mismatches'] != 0):
        raise ExperienceError(
            'Two pre-provisioned trusted household identities required; '
            'automatic imports are forbidden')
    require_household_settings(seerr.call('GET', '/settings/main'))
    records = _records(seerr)
    if any(uid not in records or records[uid]['permissions'] != HOUSEHOLD_PERMISSIONS
           for uid in ids):
        raise ExperienceError('Pre-provisioned household rights changed during verification')
    return records[ids[0]], records[ids[1]]


def verify_native_household_cookies(*, request_fn, allowed, denied,
                                    allowed_cookie, denied_cookie):
    """Native-only boundary: user-cookie requests, NO global admin key.

    The browser's actual Seerr connect.sid must be minted independently
    for each already verified household account. A privileged X-Api-Key
    together with X-Api-User is NOT proof of end-user browser authority.
    Requests here deliberately never pass either header.
    """
    from seerr_quickconnect_contract import COOKIE
    if (not isinstance(allowed_cookie, str) or
            not isinstance(denied_cookie, str) or
            not COOKIE.fullmatch(allowed_cookie) or
            not COOKIE.fullmatch(denied_cookie) or
            allowed_cookie == denied_cookie):
        raise ExperienceError('Native Seerr user sessions must be distinct and verified')
    if (type(allowed.get('id')) is not int or type(denied.get('id')) is not int or
            allowed['id'] <= 0 or denied['id'] <= 0 or
            allowed['id'] == denied['id']):
        raise ExperienceError('Invalid native Seerr household identities')
    for expected, cookie in ((allowed, allowed_cookie), (denied, denied_cookie)):
        code, actor, _ = request_fn('GET', '/auth/me', cookie=cookie)
        require(code, (200,), 'Actual Seerr household user-cookie identity')
        if (not isinstance(actor, dict) or
                type(actor.get('id')) is not int or actor['id'] != expected['id'] or
                type(actor.get('permissions')) is not int or
                actor['permissions'] != HOUSEHOLD_PERMISSIONS or
                normalized_id(actor.get('jellyfinUserId')) !=
                normalized_id(expected.get('jellyfinUserId'))):
            raise ExperienceError('Native Seerr cookie principal or household rights mismatched')
        # A read-only protected GET is necessary independently of POST
        # denials, which could reflect CSRF rather than role authorization.
        code, _, _ = request_fn('GET', '/settings/main', cookie=cookie)
        if code not in (401, 403, 404):
            raise ExperienceError('Household user-cookie can read Seerr admin settings')
        # Idempotent, disposable-only negative write probes. A mistakenly
        # privileged user cookie may perform these operations; that must
        # fail the test rather than be counted as a successful boundary.
        # Even a 403 here could be CSRF; native role tests remain STOP-SHIP.
        code, _, _ = request_fn(
            'POST', '/settings/main', cookie=cookie,
            data={'defaultPermissions': HOUSEHOLD_PERMISSIONS,
                  'newPlexLogin': False})
        if code not in (401, 403, 404):
            raise ExperienceError('Household user-cookie can modify Seerr settings')
        code, _, _ = request_fn(
            'PUT', f"/user/{expected['id']}", cookie=cookie,
            data={'permissions': HOUSEHOLD_PERMISSIONS})
        if code not in (401, 403, 404):
            raise ExperienceError('Household user-cookie can modify Seerr users')
    return True


def verify_native_household_request_rights(*, request_fn, allowed, denied,
                                           allowed_cookie, denied_cookie,
                                           media_id=680):
    """Disposable-only native positive household request/management proof.

    Caller MUST first run verify_native_household_cookies and ensure the
    fixture is fresh with no Radarr/Sonarr automation configured. A's
    genuine cookie creates one approved synthetic movie request; B's
    genuine cookie must see A's request. A 409 from re-approving an
    already-approved request is only a STATE CONFLICT, not authorization
    evidence; the separate pending-state differential test below proves
    MANAGE_REQUESTS. Never call with live profiles or content.
    """
    if (type(media_id) is not int or media_id <= 0 or
            type(allowed.get('id')) is not int or allowed['id'] <= 0 or
            type(denied.get('id')) is not int or denied['id'] <= 0 or
            allowed['id'] == denied['id']):
        raise ExperienceError('Invalid disposable household request fixture')
    code, created, _ = request_fn(
        'POST', '/request', cookie=allowed_cookie,
        data={'mediaType': 'movie', 'mediaId': media_id, 'is4k': False})
    require(code, (201,), 'Household member native auto-approved request creation')
    if (not isinstance(created, dict) or
            type(created.get('id')) is not int or created['id'] <= 0 or
            type(created.get('status')) is not int or created['status'] != 2 or
            not isinstance(created.get('requestedBy'), dict) or
            created['requestedBy'].get('id') != allowed['id']):
        raise ExperienceError('Native household request not auto-approved by creator')
    request_id = created['id']

    # A MANAGE_REQUESTS member must see another user's requests, whereas a
    # normal REQUEST-only member sees only their own. No key or user header.
    code, listing, _ = request_fn('GET', '/request?take=20',
                                  cookie=denied_cookie)
    require(code, (200,), 'Household manager viewing other user requests')
    if (not isinstance(listing, dict) or
            not isinstance(listing.get('results'), list) or
            not any(isinstance(item, dict) and
                    item.get('id') == request_id and
                    isinstance(item.get('requestedBy'), dict) and
                    item['requestedBy'].get('id') == allowed['id']
                    for item in listing['results'])):
        raise ExperienceError('Household manager cannot see another member request')

    # An already-approved request cannot be approved twice. 409 is
    # evidence of a state conflict ONLY, not proof of MANAGE_REQUESTS:
    # upstream may reject state before checking effective permissions.
    code, _, _ = request_fn(
        'POST', f'/request/{request_id}/approve', cookie=denied_cookie)
    if code != 409:
        raise ExperienceError('Household manager authorization or request state unsafe')
    return {'request_id': request_id, 'auto_approved': True,
            'other_member_visibility_checked': True,
            'management_authorization_checked': False}


def verify_native_pending_management(*, request_fn, set_permissions_fn,
                                     allowed, denied, allowed_cookie, denied_cookie,
                                     pending_media_id=603):
    """Disposable-only differential MANAGE_REQUESTS proof (two real cookies).

    Create a pending movie request as Alice temporarily reduced to REQUEST
    only. Alice's own cookie must get 403 on pending approval; Bob's
    original household 176 cookie must successfully approve that SAME
    request (200/status=2). Admin mutation is supplied separately and may
    never be used on either browser request. Restore Alice role176 even if
    the test fails; the entire fixture is throwaway and has no download
    services attached.
    """
    if (not callable(set_permissions_fn) or
            type(pending_media_id) is not int or pending_media_id <= 0 or
            type(allowed.get('id')) is not int or allowed['id'] <= 0 or
            type(denied.get('id')) is not int or denied['id'] <= 0 or
            allowed['id'] == denied['id'] or
            not isinstance(allowed_cookie, str) or
            not isinstance(denied_cookie, str) or
            allowed_cookie == denied_cookie):
        raise ExperienceError('Invalid native pending-manager fixture')
    from seerr_quickconnect_contract import COOKIE
    if (not COOKIE.fullmatch(allowed_cookie) or
            not COOKIE.fullmatch(denied_cookie)):
        raise ExperienceError('Invalid native pending-manager cookies')

    def current_user(cookie, expected_id, expected_permission):
        status, actor, _ = request_fn('GET', '/auth/me', cookie=cookie)
        require(status, (200,), 'Native manager fixture current user')
        if (not isinstance(actor, dict) or
                type(actor.get('id')) is not int or actor['id'] != expected_id or
                type(actor.get('permissions')) is not int or
                actor['permissions'] != expected_permission):
            raise ExperienceError('Native manager fixture rights mismatch')

    request_id = None
    try:
        # Enclose the mutation itself so a transport error after applying
        # role32 still triggers an idempotent restore attempt in finally.
        set_permissions_fn(allowed['id'], 32)
        current_user(allowed_cookie, allowed['id'], 32)
        current_user(denied_cookie, denied['id'], HOUSEHOLD_PERMISSIONS)
        status, pending, _ = request_fn(
            'POST', '/request', cookie=allowed_cookie,
            data={'mediaType': 'movie', 'mediaId': pending_media_id,
                  'is4k': False})
        require(status, (201,), 'Request-only household pending request')
        if (not isinstance(pending, dict) or
                type(pending.get('id')) is not int or pending['id'] <= 0 or
                type(pending.get('status')) is not int or
                pending['status'] != 1 or
                not isinstance(pending.get('requestedBy'), dict) or
                pending['requestedBy'].get('id') != allowed['id']):
            raise ExperienceError('Request-only user did not create own pending request')
        request_id = pending['id']
        endpoint = f'/request/{request_id}/approve'
        code, _, _ = request_fn('POST', endpoint, cookie=allowed_cookie)
        if code != 403:
            raise ExperienceError('Request-only cookie did not deny own pending approval')
        code, approved, _ = request_fn(
            'POST', endpoint, cookie=denied_cookie)
        require(code, (200,), 'Household MANAGE_REQUESTS positive approval')
        if (not isinstance(approved, dict) or
                type(approved.get('id')) is not int or
                approved['id'] != request_id or
                type(approved.get('status')) is not int or
                approved['status'] != 2 or
                not isinstance(approved.get('requestedBy'), dict) or
                approved['requestedBy'].get('id') != allowed['id']):
            raise ExperienceError('Manager failed to approve another member pending request')
        code, listing, _ = request_fn(
            'GET', '/request?take=20', cookie=denied_cookie)
        require(code, (200,), 'Manager approved request readback')
        if (not isinstance(listing, dict) or
                not isinstance(listing.get('results'), list) or
                not any(isinstance(item, dict) and
                        type(item.get('id')) is int and
                        item['id'] == request_id and
                        type(item.get('status')) is int and
                        item['status'] == 2 and
                        isinstance(item.get('requestedBy'), dict) and
                        item['requestedBy'].get('id') == allowed['id']
                        for item in listing['results'])):
            raise ExperienceError('Manager approval not visible in readback')
    finally:
        set_permissions_fn(allowed['id'], HOUSEHOLD_PERMISSIONS)
    current_user(allowed_cookie, allowed['id'], HOUSEHOLD_PERMISSIONS)
    return {'pending_request_id': request_id,
            'role32_denied': True, 'role176_management_approved': True}


def verify_native_logout_isolation(*, request_fn, allowed, denied,
                                   allowed_cookie, denied_cookie, second_cookie):
    """Disposable-only: revoke Alice's second session, not Alice or Bob.

    The supplied browser transport must use the selected session's native
    CSRF pair for logout. No administrator key or user override is allowed.
    This checks Seerr sessions, not underlying Jellyfin device revocation.
    """
    from seerr_quickconnect_contract import COOKIE, _verified_seerr_user
    cookies = (allowed_cookie, second_cookie, denied_cookie)
    if (any(not isinstance(c, str) or not COOKIE.fullmatch(c) for c in cookies)
            or len(set(cookies)) != 3):
        raise ExperienceError('Three distinct native browser sessions required')
    if (not isinstance(allowed, dict) or not isinstance(denied, dict)
            or type(allowed.get('id')) is not int
            or type(denied.get('id')) is not int
            or min(allowed['id'], denied['id']) <= 0
            or allowed['id'] == denied['id']):
        raise ExperienceError('Two distinct native household identities required')
    alice_uid = normalized_id(allowed.get('jellyfinUserId'))
    bob_uid = normalized_id(denied.get('jellyfinUserId'))
    if alice_uid == bob_uid:
        raise ExperienceError('Native Jellyfin identities must differ')

    def verify(cookie, expected, uid):
        status, actor, _ = request_fn('GET', '/auth/me', cookie=cookie)
        require(status, (200,), 'Native surviving browser identity')
        _verified_seerr_user(actor, uid=uid, seerr_id=expected['id'])

    verify(allowed_cookie, allowed, alice_uid)
    verify(second_cookie, allowed, alice_uid)
    verify(denied_cookie, denied, bob_uid)
    status, body, _ = request_fn('POST', '/auth/logout', cookie=second_cookie)
    require(status, (200,), 'Disposable second-browser logout')
    if not isinstance(body, dict) or body.get('status') != 'ok':
        raise ExperienceError('Native logout acknowledgement missing')
    status, _, _ = request_fn('GET', '/auth/me', cookie=second_cookie)
    require(status, (403,), 'Logged-out browser native denial')
    verify(allowed_cookie, allowed, alice_uid)
    verify(denied_cookie, denied, bob_uid)
    return True


def main(root):
    if os.environ.get('MEDIA_EXPERIENCE_DISPOSABLE') != '1':
        raise ExperienceError('Real Seerr integration requires disposable-only CI')
    root = Path(root)
    admin_password = private_secret(root / 'ci-admin-password')
    allowed_token = private_secret(root / 'ci-allowed-token')
    denied_token = private_secret(root / 'ci-denied-token')
    # Explicitly require distinct actual Seerr user browser sessions from
    # independent, operator-controlled enrolment. Missing sessions STOP the
    # disposable native runner before its first API call/mutation.
    allowed_cookie = private_secret(root / 'ci-allowed-seerr-cookie')
    denied_cookie = private_secret(root / 'ci-denied-seerr-cookie')
    second_cookie = private_secret(root / 'ci-allowed-second-seerr-cookie')
    from seerr_quickconnect_contract import COOKIE
    all_browser_cookies = (allowed_cookie, denied_cookie, second_cookie)
    if (any(not COOKIE.fullmatch(c) for c in all_browser_cookies)
            or len(set(all_browser_cookies)) != 3):
        raise ExperienceError('Three distinct native browser sessions required')
    fixture = json.loads((root / 'fixture.json').read_text(encoding='utf-8'))
    allowed_id, denied_id = fixture['allowed'], fixture['denied']
    if allowed_id == denied_id:
        raise ExperienceError('CI account identities must differ')

    code, public, _ = request('GET', '/settings/public')
    require(code, (200,), 'Uninitialized Seerr status')
    if not isinstance(public, dict) or 'apiKey' in public:
        raise ExperienceError('Seerr unauthenticated public settings expose private key')
    # CSRF-enabled Seerr requires a paired double-submit credential even
    # for first-run sign-in, before any authenticated browser session exists.
    startup_csrf = native_csrf_pair()
    code, login_answer, cookies = request('POST', '/auth/jellyfin', data={
        'username': 'admin', 'password': admin_password,
        'hostname': '127.0.0.1', 'port': 8096, 'urlBase': '', 'useSsl': False,
        'serverType': 2, 'email': 'synthetic-admin@example.invalid',
    }, csrf=startup_csrf)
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
    admin_csrf = native_csrf_pair(cookie)
    if public.get('initialized') is False:
        code, _, _ = request('POST', '/settings/initialize', key=key,
                             cookie=cookie, csrf=admin_csrf)
        require(code, (200,), 'Seerr first-run completion')
        # Fresh accounts and policies are provisioned in isolated setup;
        # never import unknown users automatically.
        code, _, _ = request(
            'POST', '/settings/main', key=key, cookie=cookie,
            csrf=admin_csrf,
            data={'defaultPermissions': HOUSEHOLD_PERMISSIONS,
                  'newPlexLogin': False})
        require(code, (200,), 'Seerr household request-role/no-new-login policy')
    elif public.get('initialized') is not True:
        raise ExperienceError('Malformed native Seerr initialization state')
    # On a pre-provisioned fixture NEVER reset settings or reinitialize.
    admin_token = login_admin(JF, admin_password)
    raw_profiles = private_json(root / 'ci-managed-profiles.json')
    api = SeerrAPI(SEERR, key)
    allowed, denied = existing_household_profiles(
        raw_profiles,
        jellyfin=lambda uid: json_request(JF + '/Users/' + uid, admin_token),
        seerr=api, allowed_id=allowed_id, denied_id=denied_id)
    # A dedicated household instance cannot silently adopt unrelated users,
    # including local, Plex or previously privileged external identities.
    validate_dedicated_household(api, (allowed_id, denied_id))
    # STOP-SHIP if the admin's network policy was never explicitly set to
    # CSRF-on. A fresh Seerr installation defaults OFF; POST 403 without
    # real XSRF verification can be RBAC or CSRF. Existing cookie-only
    # native POST probes are NOT release-complete until the actual CSRF
    # credential flow is integrated and native tested.
    require_native_csrf_enabled(request, key)
    # Fetch the three actual double-submit pairs from independent native
    # authenticated GETs. A bare connect.sid POST is never acceptable with
    # CSRF enabled; it could produce 403 unrelated to native RBAC.
    csrf_pairs = {
        allowed_cookie: native_csrf_pair(allowed_cookie,
                                         require_present=True),
        denied_cookie: native_csrf_pair(denied_cookie,
                                        require_present=True),
        second_cookie: native_csrf_pair(second_cookie,
                                        require_present=True),
    }
    verify_native_csrf_http(request, allowed_cookie, denied_cookie,
                           {c: csrf_pairs[c] for c in (allowed_cookie, denied_cookie)})

    def browser_request(method, path, *, data=None, cookie=None):
        if cookie not in csrf_pairs:
            raise ExperienceError('Unknown native household browser session')
        return request(
            method, path, data=data, cookie=cookie,
            csrf=csrf_pairs[cookie] if method in ('POST', 'PUT', 'PATCH', 'DELETE')
            else None)

    # Use genuine browser cookies and native XSRF credentials throughout.
    verify_native_household_cookies(
        request_fn=browser_request, allowed=allowed, denied=denied,
        allowed_cookie=allowed_cookie, denied_cookie=denied_cookie)
    verify_native_logout_isolation(
        request_fn=browser_request, allowed=allowed, denied=denied,
        allowed_cookie=allowed_cookie, denied_cookie=denied_cookie,
        second_cookie=second_cookie)
    # Native positive role176 acceptance must use both independently
    # verified NON-ADMIN browser cookies. The fixture contains no
    # Sonarr/Radarr connections; this requests one additional known
    # disposable TMDB title, not any real household title.
    verify_native_household_request_rights(
        request_fn=browser_request, allowed=allowed, denied=denied,
        allowed_cookie=allowed_cookie, denied_cookie=denied_cookie)

    # A 409 state conflict DOES NOT prove Bob had MANAGE_REQUESTS. The
    # separate native differential proves Alice with REQUEST32 cannot
    # approve her own pending request while Bob with exact role176 can
    # approve that same pending request, then verifies the readback.
    # Administrator credentials are used ONLY for temporary fixture
    # role changes, never in either user's browser requests.
    def set_fixture_permissions(user_id, permissions):
        code, _, _ = request(
            'PUT', f'/user/{user_id}', key=key, cookie=cookie,
            csrf=admin_csrf, data={'permissions': permissions})
        require(code, (200,), 'Disposable household test user role change')

    verify_native_pending_management(
        request_fn=browser_request, set_permissions_fn=set_fixture_permissions,
        allowed=allowed, denied=denied, allowed_cookie=allowed_cookie,
        denied_cookie=denied_cookie)
    # TEMPORARY DISPOSABLE TEST ONLY: revoke the second trusted member to
    # prove an effective no-request boundary. Production defaults stay 176.
    code, _, _ = request('PUT', f"/user/{denied['id']}", key=key,
                         cookie=cookie, csrf=admin_csrf,
                         data={'permissions': 0})
    require(code, (200,), "Temporarily revoking a native test user request rights")
    code, denied_identity, _ = request('GET', '/auth/me', key=key, user=denied['id'])
    require(code, (200,), 'Seerr effective caller identity')
    if denied_identity.get('id') != denied['id'] or denied_identity.get('permissions') != 0:
        raise ExperienceError('Seerr does not scope the global key by X-Api-User')
    # No POST to /user/import-from-jellyfin is ever attempted by this runner,
    # including empty payloads. Native permission boundaries are tested using
    # an authenticated non-admin's actual forbidden /request operation.
    # This tests JE's server-side API-key delegated request path ONLY.
    # Non-admin browser permissions are established separately with actual
    # native user cookies above, never inferred from X-Api-User.
    body = {'mediaType': 'movie', 'mediaId': 603}
    code, _, _ = request('POST', '/request', key=key, user=denied['id'],
                          cookie=cookie, csrf=admin_csrf, data=body)
    if code != 403:
        raise ExperienceError(f'Real Seerr denied user made request: HTTP {code}')
    print('Seerr 3.5.2 native auth, pre-provisioned identity, API key and permission gates passed', flush=True)

    repeat = link_profiles(raw_profiles,
                           jellyfin=lambda uid: json_request(JF + '/Users/' + uid, admin_token),
                           seerr=api, apply=False)
    if (repeat['imported'] or repeat['linked'] != 2 or
            repeat['awaiting_link'] != 0 or
            repeat['policy_mismatches'] != 1):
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
                         cookie=cookie, csrf=admin_csrf,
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
