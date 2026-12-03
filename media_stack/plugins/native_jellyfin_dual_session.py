#!/usr/bin/env python3
"""Real, offline Jellyfin 12.4 two-user Quick Connect/session isolation fixture.

Requires an entirely new disposable native-intro-* scratch fixture bootstrapped
by native_intro_segment_probe.py. Run only in `unshare -Urn`; never uses real
household credentials, host network routes, HAOS or physical clients.
"""

import http.client
import json
import os
import pathlib
import secrets
import signal
import subprocess
import time
import urllib.parse

from native_intro_acceptance import BIN, FFMPEG, LIBS, ROOT, loopback


HOST = '127.0.0.1'
PORT = 8096


def api(method, path, *, token=None, device='review-admin', data=None):
    if token is not None and (not isinstance(token, str) or len(token) < 20):
        raise AssertionError('refuse invalid credential')
    auth = ('MediaBrowser Client="Media Stack Native Two-User Review", '
            'Device="Disposable Test", DeviceId="' + device + '", Version="12.4.0"')
    if token:
        auth += ', Token="' + token + '"'
    body = json.dumps(data).encode() if data is not None else None
    headers = {'Authorization': auth, 'Accept': 'application/json'}
    if body is not None:
        headers['Content-Type'] = 'application/json'
    conn = http.client.HTTPConnection(HOST, PORT, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise AssertionError('oversized Jellyfin response')
        try:
            value = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            if 200 <= response.status < 300:
                raise AssertionError('malformed successful Jellyfin API JSON') from None
            value = None  # native error HTML/text is legitimate; never log body
        return response.status, value
    finally:
        conn.close()


def expect(method, path, statuses=(200,), **kw):
    status, value = api(method, path, **kw)
    if status not in statuses:
        raise AssertionError(f'{method} {path.split("?", 1)[0]} got HTTP {status}, expected {statuses}')
    return value


def wait_ready(process):
    for _ in range(85):
        if process.poll() is not None:
            raise AssertionError('Jellyfin stopped before readiness')
        try:
            status, result = api('GET', '/System/Info/Public')
            if status == 200 and result.get('Version', result.get('version')) == '12.4.0':
                # Portable Jellyfin initially publishes a listener while its
                # own first-run migration restarts it. Wait for stable HTTP.
                time.sleep(3)
                stable_status, stable = api('GET', '/System/Info/Public')
                if stable_status == 200 and stable.get('Version', stable.get('version')) == '12.4.0':
                    return
        except (OSError, TypeError):
            pass
        time.sleep(.4)
    raise AssertionError('native Jellyfin 12.4 did not become ready')


def make_household_user(admin, label):
    password = secrets.token_urlsafe(26)
    response = expect('POST', '/Users/New', token=admin,
                      data={'Name': label, 'Password': password})
    if not isinstance(response, dict) or not isinstance(response.get('Id'), str):
        raise AssertionError('Jellyfin did not return a new user ID')
    uid = response['Id']
    user = expect('GET', '/Users/' + uid, token=admin)
    policy = user.get('Policy') or {}
    if policy.get('IsAdministrator') is not False or policy.get('IsDisabled') is not False:
        raise AssertionError('native user has elevated or disabled policy')
    return uid


def quick_connect(admin, uid, device):
    init = expect('POST', '/QuickConnect/Initiate', device=device)
    code, secret = init.get('Code'), init.get('Secret')
    if not isinstance(code, str) or not isinstance(secret, str) or len(secret) < 12:
        raise AssertionError('native Quick Connect gave invalid secret/code')
    query = urllib.parse.urlencode({'code': code, 'userId': uid})
    approved = expect('POST', '/QuickConnect/Authorize?' + query,
                      token=admin, device=device)
    if approved is not True:
        raise AssertionError('native Jellyfin denied Quick Connect authorization')
    result = expect('POST', '/Users/AuthenticateWithQuickConnect',
                    data={'Secret': secret}, device=device)
    bearer = result.get('AccessToken') if isinstance(result, dict) else None
    user = result.get('User') if isinstance(result, dict) else None
    if not isinstance(bearer, str) or len(bearer) < 20 or not isinstance(user, dict):
        raise AssertionError('native Quick Connect returned no independent session')
    if user.get('Id', '').replace('-', '').lower() != uid.replace('-', '').lower():
        raise AssertionError('Quick Connect redeemed wrong household identity')
    policy = user.get('Policy') or {}
    if policy.get('IsAdministrator') is not False or policy.get('IsDisabled') is not False:
        raise AssertionError('Quick Connect session was privileged/disabled')
    actual = expect('GET', '/Users/Me', token=bearer, device=device)
    if actual.get('Id', '').replace('-', '').lower() != uid.replace('-', '').lower():
        raise AssertionError('native /Users/Me responded with foreign account')
    return bearer


def check_state():
    # Feature flags and material are scratch-only, never household accounts.
    if not (ROOT / 'admin-password').is_file() or not (ROOT / 'fixture-library-id').is_file():
        raise AssertionError('run bootstrap on unique scratch fixture first')
    movie = ROOT / 'media/movies/Synthetic Movie (2026).mp4'
    if not movie.is_file():
        raise AssertionError('synthetic movie absent')
    data = ROOT / 'data/jellyfin'
    if not data.is_dir():
        raise AssertionError('native Jellyfin data absent')
    return data


def run(*, verify_restart=False):
    loopback()
    data = check_state()
    env = os.environ.copy()
    env.update({'HOME': str(ROOT / 'home'),
                'LD_LIBRARY_PATH': str(LIBS),
                'DOTNET_SYSTEM_GLOBALIZATION_INVARIANT': '0',
                'DOTNET_CLI_TELEMETRY_OPTOUT': '1'})
    args = [str(BIN), '--ffmpeg', str(FFMPEG), '--nowebclient', '--nonetchange',
            '-d', str(data), '-c', str(data / 'config'),
            '-C', str(data / 'cache'), '-l', str(data / 'log')]
    with (ROOT / 'native-dual-session.stdout.log').open('wb') as logfile:
        process = subprocess.Popen(args, cwd=ROOT, env=env,
                                   start_new_session=True, stdout=logfile,
                                   stderr=subprocess.STDOUT)
        try:
            wait_ready(process)
            password = (ROOT / 'admin-password').read_text()
            login = expect('POST', '/Users/AuthenticateByName',
                           data={'Username': 'admin', 'Pw': password})
            admin = login.get('AccessToken')
            del password
            if not isinstance(admin, str) or len(admin) < 20:
                raise AssertionError('disposable admin login failed')
            if verify_restart:
                state_file = ROOT / 'dual-user-state.json'
                if not state_file.is_file() or state_file.is_symlink():
                    raise AssertionError('native two-user test has not seeded a state fixture')
                if state_file.stat().st_mode & 0o077:
                    raise AssertionError('native test state has unsafe file permissions')
                state = json.loads(state_file.read_text())
                if set(state) != {'a', 'b', 'item'} or any(
                    not isinstance(uid, str) or len(uid.replace('-', '')) != 32 or
                    any(c not in '0123456789abcdefABCDEF' for c in uid.replace('-', ''))
                    for uid in state.values()
                ):
                    raise AssertionError('invalid persisted fixture item/user IDs')
                for label, expected in (('a', True), ('b', False)):
                    viewed = expect('GET', '/Users/' + state[label] + '/Items/' + state['item'],
                                    token=admin)
                    user_data = viewed.get('UserData') or {}
                    is_favourite = user_data.get('IsFavorite') is True
                    was_played = user_data.get('Played') is True
                    if is_favourite != expected or was_played != expected:
                        raise AssertionError('restart lost or cross-mapped favourites/play-state: ' + label)
                print('NATIVE_RESTART_FAVOURITE_AND_PLAYED_STATE_PASS',
                      'A_fav=True', 'A_played=True', 'B_fav=False', 'B_played=False', flush=True)
                expect('POST', '/Sessions/Logout', statuses=(204,),
                       token=admin, device='review-admin')
                return
            # Never print IDs with attached tokens. Admin is only used for
            # profile creation and native Quick Connect authorization.
            a = make_household_user(admin, 'Household Test A')
            b = make_household_user(admin, 'Household Test B')
            assert a != b
            tok_a = quick_connect(admin, a, 'review-household-a')
            tok_b = quick_connect(admin, b, 'review-household-b')
            if tok_a == tok_b:
                raise AssertionError('distinct native Jellyfin sessions shared bearer')
            print('TWO_NATIVE_QUICKCONNECT_NONADMIN_PASS',
                  'different_user_ids=True', 'different_bearers=True', flush=True)

            items = expect('GET', '/Items?Recursive=true&IncludeItemTypes=Movie&Limit=10', token=admin)
            movie = next((i for i in items.get('Items', [])
                          if i.get('Name', '').startswith('Synthetic Movie')), None)
            if not movie:
                raise AssertionError('indexed test movie missing')
            item_id = movie['Id']
            # Each user can use independently authenticated APIs.
            mine_a = expect('GET', '/Users/' + a + '/Items/' + item_id,
                            token=tok_a, device='review-household-a')
            mine_b = expect('GET', '/Users/' + b + '/Items/' + item_id,
                            token=tok_b, device='review-household-b')
            assert mine_a.get('Id') == mine_b.get('Id') == item_id
            print('NATIVE_TWO_USER_MEDIA_READ_PASS', flush=True)

            # Favourites are independently stored UserData, not an item-wide
            # flag. Verify a genuine native write for A doesn't appear in B.
            expect('POST', '/Users/' + a + '/FavoriteItems/' + item_id,
                   statuses=(200, 204), token=tok_a, device='review-household-a')
            updated_a = expect('GET', '/Users/' + a + '/Items/' + item_id,
                               token=tok_a, device='review-household-a')
            unchanged_b = expect('GET', '/Users/' + b + '/Items/' + item_id,
                                 token=tok_b, device='review-household-b')
            favorite_a = (updated_a.get('UserData') or {}).get('IsFavorite')
            favorite_b = (unchanged_b.get('UserData') or {}).get('IsFavorite')
            if favorite_a is not True or favorite_b is True:
                raise AssertionError(f'native per-user favourite isolation failed: A={favorite_a}, B={favorite_b}')
            print('NATIVE_FAVOURITE_ISOLATION_PASS', 'A=True', 'B=False', flush=True)

            # Attempt a forged foreign *write* from A's genuine native bearer.
            denied_write, _ = api('POST', '/Users/' + b + '/FavoriteItems/' + item_id,
                                  token=tok_a, device='review-household-a')
            after_foreign = expect('GET', '/Users/' + b + '/Items/' + item_id,
                                   token=tok_b, device='review-household-b')
            if denied_write not in (401, 403) or (after_foreign.get('UserData') or {}).get('IsFavorite') is True:
                raise AssertionError('foreign favourite write succeeded or mutated B state')
            print('NATIVE_FOREIGN_FAVOURITE_WRITE_DENIED', denied_write, flush=True)

            # Actual play-history write should remain attached to A alone.
            expect('POST', '/Users/' + a + '/PlayedItems/' + item_id,
                   statuses=(200, 204), token=tok_a, device='review-household-a')
            played_a = (expect('GET', '/Users/' + a + '/Items/' + item_id,
                               token=tok_a, device='review-household-a').get('UserData') or {}).get('Played')
            played_b = (expect('GET', '/Users/' + b + '/Items/' + item_id,
                               token=tok_b, device='review-household-b').get('UserData') or {}).get('Played')
            if played_a is not True or played_b is True:
                raise AssertionError(f'native played-history isolation failed: A={played_a} B={played_b}')
            print('NATIVE_PLAYED_HISTORY_ISOLATION_PASS', 'A=True', 'B=False', flush=True)

            # An explicit cross-user selector tests whether Jellyfin's own
            # native API enforces household boundaries (do not assume it does).
            cross_status, cross_data = api('GET', '/Users/' + b + '/Items/' + item_id,
                                           token=tok_a, device='review-household-a')
            if cross_status == 200:
                print('NATIVE_CROSS_USER_READ_ALLOWED_BY_SERVER',
                      'broker_must_block_foreign_userId=True', flush=True)
            elif cross_status in (401, 403, 404):
                print('NATIVE_CROSS_USER_READ_DENIED', cross_status, flush=True)
            else:
                raise AssertionError('unexpected foreign user route HTTP ' + str(cross_status))

            # Revoke ONLY A. B must continue working; A must no longer access
            # a protected per-user route through its old native bearer.
            expect('POST', '/Sessions/Logout', statuses=(204,),
                   token=tok_a, device='review-household-a')
            after_a, _ = api('GET', '/Users/Me', token=tok_a, device='review-household-a')
            alive_b = expect('GET', '/Users/Me', token=tok_b, device='review-household-b')
            if after_a not in (401, 403):
                raise AssertionError('native revoked A token still authorized HTTP '+str(after_a))
            if alive_b.get('Id', '').replace('-', '').lower() != b.replace('-', '').lower():
                raise AssertionError('unrelated B session was revoked or cross-mapped')
            print('NATIVE_LOGOUT_ISOLATION_PASS', 'A_revoked=', after_a,
                  'B_still_authenticated=True', flush=True)
            state_path = ROOT / 'dual-user-state.json'
            with state_path.open('x') as outfile:
                outfile.write(json.dumps({'a': a, 'b': b, 'item': item_id}))
            state_path.chmod(0o600)
            expect('POST', '/Sessions/Logout', statuses=(204,),
                   token=tok_b, device='review-household-b')
            expect('POST', '/Sessions/Logout', statuses=(204,),
                   token=admin, device='review-admin')
        finally:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=14)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)
    logs = (ROOT / 'native-dual-session.stdout.log').read_text(errors='replace')
    if 'Startup complete' not in logs or 'Loaded plugin: TheIntroDB 1.3.1.0' not in logs:
        raise AssertionError('real Jellyfin/plugin not started successfully')
    print('REAL_JELLYFIN_DUAL_SESSION_PASS', 'exit=', process.returncode, flush=True)


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 2 or sys.argv[1] not in ('test', 'verify-restart'):
        raise SystemExit('usage: native_jellyfin_dual_session.py test|verify-restart')
    run(verify_restart=sys.argv[1] == 'verify-restart')
