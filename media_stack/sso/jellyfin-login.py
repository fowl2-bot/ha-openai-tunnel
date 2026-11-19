#!/usr/bin/env python3
"""Jellyfin HA-ingress-only Web session bootstrap (unpublished experiment).

The HA ingress nginx boundary validates the Supervisor peer and admin identity.
This root-only broker exchanges a stored credential for a native Jellyfin Web
session. The browser receives only the *normal* Jellyfin bearer token and
stores it using Jellyfin Web's own credential structure, never the password.
Jellyfin's original port remains independently authenticated for native apps.
"""
from http.server import BaseHTTPRequestHandler
import http.client
import html
import fcntl
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import socketserver
import threading
import time
from urllib.parse import parse_qs, quote, urlsplit

DATA = Path(os.environ.get('MEDIA_STACK_DATA_DIR', '/data'))
PASSWORD = DATA / 'internal/jellyfin.admin-password'
VIEWER_ID = DATA / 'internal/jellyfin.viewer-id'
PROFILES_FILE = DATA / 'internal/jellyfin.profiles.json'
SOCKET_PATH = Path('/run/media-stack-jellyfin-login.sock')
INGRESS = re.compile(r'^/api/hassio_ingress/[a-zA-Z0-9_-]{1,128}$')
DEVICE = re.compile(r'^[a-zA-Z0-9._:-]{8,100}$')
PAIR_CODE = re.compile(r'^[1-9][0-9]{5}$')
PROFILE_LABEL = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9 _.-]{0,30}[A-Za-z0-9])?$')
PROFILE_KEY = re.compile(r'^p-[0-9a-f]{24}$')
USER_ID = re.compile(r'^[0-9a-fA-F]{32}$|^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$')
PAIR_TOKENS = {}
PAIR_LOCK = threading.Lock()
PAIR_TTL = 600

HTML = r'''<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jellyfin via Home Assistant</title></head>
<body><p id="status">Signing in to Jellyfin via Home Assistant…</p>
<script nonce="__CSP_NONCE__">
(async function () {
  'use strict';
  const status = document.getElementById('status');
  const base = new URL('./', window.location.href).href.replace(/\/$/, '');
  try {
    let device = localStorage.getItem('_deviceId2');
    if (!device || !/^[a-zA-Z0-9._:-]{8,100}$/.test(device)) {
      device = 'ha-' + Date.now().toString(36) + '-' +
        (crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2));
      localStorage.setItem('_deviceId2', device);
    }
    const response = await fetch(base + '/sso-token', {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({deviceId: device})
    });
    if (!response.ok) throw new Error('Jellyfin account not ready');
    const result = await response.json();
    if (!result.AccessToken || !result.ServerId || !result.UserId) {
      throw new Error('Invalid Jellyfin session');
    }
    let saved = {Servers: []};
    try { saved = JSON.parse(localStorage.getItem('jellyfin_credentials')) || saved; }
    catch (_) { /* corrupt previous browser state */ }
    if (!Array.isArray(saved.Servers)) saved.Servers = [];
    saved.Servers = saved.Servers.filter(s => s && s.Id !== result.ServerId && s.ManualAddress !== base);
    saved.Servers.push({
      Id: result.ServerId, Name: result.ServerName || 'Jellyfin',
      ManualAddress: base, manualAddressOnly: true, LastConnectionMode: 2,
      UserId: result.UserId, AccessToken: result.AccessToken,
      DateLastAccessed: Date.now()
    });
    localStorage.setItem('jellyfin_credentials', JSON.stringify(saved));
    localStorage.setItem('enableAutoLogin', 'true');
    window.location.replace(base + '/web/index.html#/home');
  } catch (e) {
    status.textContent = 'Unable to sign in to Jellyfin: ' + e.message;
  }
}());
</script></body></html>'''


def _read_private(path, *, maximum=32768):
    """Read an owner-only regular file without following symlinks."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > maximum):
            raise ValueError('Unsafe protected identity file')
        content = os.read(fd, maximum + 1)
        if len(content) > maximum:
            raise ValueError('Protected identity file too large')
        return content
    finally:
        os.close(fd)


def _validate_profiles(raw):
    if not isinstance(raw, dict) or set(raw) != {'version', 'profiles'} or raw['version'] != 1:
        raise ValueError('Unknown managed profile state version')
    profiles = raw['profiles']
    if not isinstance(profiles, list) or len(profiles) > 16:
        raise ValueError('Invalid managed profile state')
    seen_keys, seen_names, seen_ids = set(), set(), set()
    for profile in profiles:
        if not isinstance(profile, dict) or set(profile) != {'key', 'name', 'id', 'created_by'}:
            raise ValueError('Invalid managed profile entry')
        key, name, uid, creator = (profile[k] for k in ('key', 'name', 'id', 'created_by'))
        if (not isinstance(key, str) or not PROFILE_KEY.fullmatch(key) or
                not isinstance(name, str) or not PROFILE_LABEL.fullmatch(name) or
                not isinstance(uid, str) or not USER_ID.fullmatch(uid) or
                not isinstance(creator, str) or not 1 <= len(creator) <= 128):
            raise ValueError('Invalid managed profile entry')
        if key in seen_keys or name.casefold() in seen_names or uid.lower().replace('-', '') in seen_ids:
            raise ValueError('Duplicate managed profile entry')
        seen_keys.add(key)
        seen_names.add(name.casefold())
        seen_ids.add(uid.lower().replace('-', ''))
    return profiles


def _load_profiles():
    try:
        content = _read_private(PROFILES_FILE)
    except FileNotFoundError:
        return []
    try:
        data = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('Corrupt managed profile state') from exc
    return _validate_profiles(data)


def list_profiles():
    # The immutable shared Viewer remains a separate backward-compatible
    # selection. All explicit household profiles are visible to HA admins.
    return list(_load_profiles())


@contextlib.contextmanager
def _profiles_lock():
    """Serialize provisioning across broker processes with an owner-only lock."""
    directory = PROFILES_FILE.parent
    parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(parent)
        if (info.st_uid != os.geteuid() or not stat.S_ISDIR(info.st_mode) or
                info.st_mode & 0o077):
            raise ValueError('Unsafe managed profile directory')
        fd = os.open(PROFILES_FILE.name + '.lock',
                     os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600,
                     dir_fd=parent)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                    info.st_mode & 0o077 or info.st_nlink != 1):
                raise ValueError('Unsafe managed profile lock')
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield parent
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
    finally:
        os.close(parent)


def _save_profiles(directory_fd, profiles):
    # Validate before any write. os.replace + fsync makes interrupted writes
    # recover to either the complete old or complete new state.
    _validate_profiles({'version': 1, 'profiles': profiles})
    try:
        existing = os.open(PROFILES_FILE.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                           dir_fd=directory_fd)
    except FileNotFoundError:
        pass
    else:
        try:
            info = os.fstat(existing)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                    info.st_mode & 0o077 or info.st_nlink != 1):
                raise ValueError('Unsafe managed profile state destination')
        finally:
            os.close(existing)
    temp_name = '.jellyfin.profiles.' + secrets.token_hex(12) + '.tmp'
    fd = os.open(temp_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600, dir_fd=directory_fd)
    try:
        payload = (json.dumps({'version': 1, 'profiles': profiles},
                              separators=(',', ':'), ensure_ascii=True) + '\n').encode('ascii')
        with os.fdopen(fd, 'wb', closefd=True) as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, PROFILES_FILE.name,
                   src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        os.fsync(directory_fd)
    finally:
        try:
            os.unlink(temp_name, dir_fd=directory_fd)
        except FileNotFoundError:
            pass


def _jellyfin_request(method, path, token=None, payload=None, expected=200):
    auth = ('MediaBrowser Client="Media Stack", Device="HA device pairing", '
            'DeviceId="ha-pairing", Version="1.0"')
    if token:
        auth += f', Token="{token}"'
    body = None if payload is None else json.dumps(payload).encode('utf-8')
    headers = {'Authorization': auth, 'Accept': 'application/json'}
    if body is not None:
        headers['Content-Type'] = 'application/json'
    conn = http.client.HTTPConnection('127.0.0.1', 8096, timeout=10)
    try:
        conn.request(method, path, body, headers)
        response = conn.getresponse()
        content = response.read(128 * 1024 + 1)
        if response.status != expected or len(content) > 128 * 1024:
            raise ValueError('Jellyfin local API request failed')
        return json.loads(content) if content else None
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError('Jellyfin local API unavailable') from exc
    finally:
        conn.close()


def _admin_token():
    password = _read_private(PASSWORD, maximum=1024).decode('utf-8').rstrip('\n')
    if not 16 <= len(password) <= 512:
        raise ValueError('Admin credential unavailable')
    data = _jellyfin_request('POST', '/Users/AuthenticateByName',
                            payload={'Username': 'admin', 'Pw': password})
    token = data.get('AccessToken') if isinstance(data, dict) else None
    if not isinstance(token, str) or len(token) < 20:
        raise ValueError('Administrator login unavailable')
    return token


def _user_id(value):
    return isinstance(value, str) and USER_ID.fullmatch(value) is not None


def _verified_user(token, user_id):
    """Never pair until Jellyfin itself confirms current least privilege."""
    if not _user_id(user_id):
        raise ValueError('Invalid managed user ID')
    user = _jellyfin_request('GET', '/Users/' + quote(user_id), token=token)
    policy = user.get('Policy') if isinstance(user, dict) else None
    if (not isinstance(policy, dict) or policy.get('IsAdministrator') is not False or
            policy.get('IsDisabled') is not False or
            not isinstance(user.get('Id'), str) or
            user['Id'].lower().replace('-', '') != user_id.lower().replace('-', '')):
        raise ValueError('Managed playback account no longer has verified non-admin policy')
    return user


def _shared_viewer_id():
    try:
        value = _read_private(VIEWER_ID, maximum=128).decode('ascii').strip()
    except (FileNotFoundError, UnicodeError) as exc:
        raise ValueError('Shared playback account unavailable') from exc
    if not _user_id(value):
        raise ValueError('Invalid shared playback account')
    return value


def _resolve_profile(profile_key, profiles):
    if profile_key == 'shared':
        return _shared_viewer_id(), 'Media Stack Viewer'
    matches = [p for p in profiles if p['key'] == profile_key]
    if len(matches) != 1:
        raise ValueError('Unknown managed playback profile')
    return matches[0]['id'], 'Media Stack - ' + matches[0]['name']


def create_profile(label, creator):
    """Create one Jellyfin non-admin; never adopt an unmanaged name collision."""
    if not isinstance(label, str) or not PROFILE_LABEL.fullmatch(label):
        raise ValueError('Profile name must be 1-32 letters, numbers, spaces, dots, underscores or hyphens')
    if not isinstance(creator, str) or not 1 <= len(creator) <= 128:
        raise ValueError('Invalid Home Assistant identity')
    # Name collisions and a single local state transaction are checked under
    # a process-wide POSIX lock, including any simultaneous provisioning calls.
    with _profiles_lock() as directory_fd:
        profiles = _load_profiles()
        if len(profiles) >= 16:
            raise ValueError('Household profile limit reached')
        if any(p['name'].casefold() == label.casefold() for p in profiles):
            raise ValueError('A profile with this name already exists')
        jellyfin_name = 'Media Stack - ' + label
        token = _admin_token()
        users = _jellyfin_request('GET', '/Users', token=token)
        if not isinstance(users, list) or any(
                not isinstance(u, dict) or not isinstance(u.get('Name'), str) for u in users):
            raise ValueError('Cannot verify Jellyfin user names')
        if any(u['Name'].casefold() == jellyfin_name.casefold() for u in users):
            raise ValueError('Jellyfin account name belongs to an unmanaged user')
        # Jellyfin owns passwords for direct native login. They are generated
        # only once, never persisted or shown to the HA browser.
        created = _jellyfin_request(
            'POST', '/Users/New', token=token,
            payload={'Name': jellyfin_name, 'Password': secrets.token_urlsafe(36)})
        user_id = created.get('Id') if isinstance(created, dict) else None
        if not _user_id(user_id):
            raise ValueError('Jellyfin did not create a valid managed user')
        _verified_user(token, user_id)
        profile = {'key': 'p-' + secrets.token_hex(12), 'name': label,
                   'id': user_id, 'created_by': creator}
        _save_profiles(directory_fd, profiles + [profile])
        return profile


def authorize_viewer(code, profile='shared'):
    if not isinstance(code, str) or not PAIR_CODE.fullmatch(code):
        raise ValueError('Invalid Quick Connect code')
    # The browser supplies an opaque selection key, never a Jellyfin userId.
    user_id, name = _resolve_profile(profile, list_profiles())
    token = _admin_token()
    user = _verified_user(token, user_id)
    if user.get('Name') != name:
        raise ValueError('Managed playback account was renamed')
    # Jellyfin's authorize endpoint permits administrators to specify the
    # target userId. The native client MUST redeem that identity, not admin.
    result = _jellyfin_request(
        'POST', f'/QuickConnect/Authorize?code={quote(code)}&userId={quote(user_id)}',
        token=token)
    if not isinstance(result, bool):
        raise ValueError('Unexpected Jellyfin Quick Connect response')
    return result


def pair_page(prefix, token=None, message=None, success=False, profiles=None,
              create_token=None, selected='shared'):
    heading = 'Device linked' if success else 'Connect a phone or TV'
    profiles = profiles or []
    selections = [('shared', 'Media Stack Viewer (shared history)')] + [
        (profile['key'], profile['name']) for profile in profiles]
    options = ''.join(
        f'<option value="{html.escape(key, quote=True)}"'
        f'{" selected" if selected == key else ""}>{html.escape(name)}</option>'
        for key, name in selections
    )
    form = '' if token is None else f"""
    <form method="post" action="pair" autocomplete="off">
      <input type="hidden" name="csrf" value="{html.escape(token, quote=True)}">
      <input type="hidden" name="action" value="pair">
      <label for="profile">Playback profile</label>
      <select id="profile" name="profile" required>{options}</select>
      <label for="code">Six-digit Quick Connect code</label>
      <input id="code" name="code" type="text" inputmode="numeric"
             pattern="[1-9][0-9]{{5}}" maxlength="6" required autofocus>
      <button type="submit">Connect device</button>
    </form>"""
    create = '' if create_token is None else f"""
    <h2>Add a household profile</h2>
    <p>Each profile has separate watch history, playback progress, and favourites.
    This profile can later be selected for any household device.</p>
    <form method="post" action="pair" autocomplete="off">
      <input type="hidden" name="csrf" value="{html.escape(create_token, quote=True)}">
      <input type="hidden" name="action" value="create">
      <label for="name">Profile name</label>
      <input id="name" name="name" type="text" maxlength="32" required
             pattern="[A-Za-z0-9][A-Za-z0-9 _.-]*">
      <button type="submit">Add profile</button>
    </form>"""
    feedback = f'<p role="status">{html.escape(message)}</p>' if message else ''
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Jellyfin device pairing</title><style>
    body{{max-width:40rem;margin:2rem auto;padding:1rem;background:#121923;
        color:#e9f0f7;font:16px system-ui,sans-serif;line-height:1.6}}
    input,button,select{{font:inherit;padding:.65rem;margin:.5rem 0}}
    input,select{{width:18rem;max-width:90%;display:block}}
    button{{display:block;background:#5d8dd4;border:0;border-radius:.4rem;color:#fff}}
    </style></head><body><h1>{heading}</h1>
    <p>Open Jellyfin on your device and select <b>Quick Connect</b>.
    Choose the non-admin playback profile and enter the code shown on that device.
    The default shared profile is <b>Media Stack Viewer</b>.</p>
    {feedback}{form}{create}
    <p><small>Codes expire after 10 minutes. Only pair devices you recognise.
    All Home Assistant administrators can pair any household profile.</small></p>
    </body></html>""".encode('utf-8')


def new_pair_token(user, purpose='pair'):
    now = time.monotonic()
    token = secrets.token_urlsafe(30)
    with PAIR_LOCK:
        for old, (_, _, deadline) in list(PAIR_TOKENS.items()):
            if deadline < now:
                del PAIR_TOKENS[old]
        if len(PAIR_TOKENS) >= 128:
            raise ValueError('Too many concurrent pairing forms')
        PAIR_TOKENS[token] = (user, purpose, now + PAIR_TTL)
    return token


def consume_pair_token(token, user, purpose='pair'):
    with PAIR_LOCK:
        record = PAIR_TOKENS.pop(token, None)
    return (record is not None and record[0] == user and record[1] == purpose
            and record[2] > time.monotonic())

class Handler(BaseHTTPRequestHandler):
    def check_ingress(self):
        return bool(INGRESS.fullmatch(self.headers.get('X-Ingress-Path', '')))

    def do_GET(self):
        if self.path == '/pair' and self.check_ingress():
            user = self.headers.get('X-Media-Ha-User-Id', '')
            if not user or len(user) > 128:
                return self.respond(403)
            try:
                profiles = list_profiles()
                token = new_pair_token(user, 'pair')
                create = new_pair_token(user, 'create')
            except (OSError, ValueError):
                return self.respond(503)
            return self.html_response(pair_page(self.headers['X-Ingress-Path'],
                                               token=token, create_token=create,
                                               profiles=profiles))
        if self.path != '/entry' or not self.check_ingress():
            return self.respond(403)
        nonce = secrets.token_urlsafe(20)
        body = HTML.replace('__CSP_NONCE__', nonce).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; script-src 'nonce-" + nonce +
                         "'; connect-src 'self'; base-uri 'none'; frame-ancestors 'self'")
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path == '/pair' and self.check_ingress():
            user = self.headers.get('X-Media-Ha-User-Id', '')
            scheme = self.headers.get('X-Forwarded-Proto', '')
            host = self.headers.get('X-Forwarded-Host', '')
            origin = self.headers.get('Origin', '')
            if (not user or len(user) > 128 or scheme not in ('http', 'https') or
                    not host or '/' in host or '\r' in host or '\n' in host or
                    origin != f'{scheme}://{host}'):
                return self.respond(403)
            try:
                count = int(self.headers.get('Content-Length', '-1'))
                if (self.headers.get('Content-Type', '').split(';', 1)[0] !=
                        'application/x-www-form-urlencoded' or not 1 <= count <= 512):
                    return self.respond(400)
                params = parse_qs(self.rfile.read(count).decode('ascii'), strict_parsing=True,
                                  max_num_fields=4)
                purpose = params.get('action', [''])[0]
                if purpose not in ('pair', 'create'):
                    return self.respond(400)
                allowed = ({'csrf', 'action', 'profile', 'code'} if purpose == 'pair'
                           else {'csrf', 'action', 'name'})
                if set(params) != allowed or any(len(values) != 1 for values in params.values()):
                    return self.respond(400)
                token = params['csrf'][0]
                if not consume_pair_token(token, user, purpose):
                    return self.respond(403)
                if purpose == 'create':
                    profile = create_profile(params['name'][0], user)
                    profiles = list_profiles()
                    return self.html_response(pair_page(
                        '', token=new_pair_token(user, 'pair'),
                        create_token=new_pair_token(user, 'create'),
                        profiles=profiles, selected=profile['key'],
                        message='Profile created. Enter the Quick Connect code to link a device.'))
                code, profile = params['code'][0], params['profile'][0]
                if not PAIR_CODE.fullmatch(code):
                    return self.html_response(pair_page('', message='Invalid six-digit code'), 400)
                confirmed = authorize_viewer(code, profile)
                return self.html_response(pair_page('', success=confirmed,
                    message=('Device authorized. Return to Jellyfin on your phone or TV.'
                             if confirmed else 'Code expired or unrecognized. Request a new code.')),
                    200 if confirmed else 400)
            except (OSError, ValueError, UnicodeError):
                return self.html_response(pair_page('', message='Could not complete request; try again.'), 503)
        if self.path != '/token' or not self.check_ingress():
            return self.respond(403)
        try:
            count = int(self.headers.get('Content-Length', '-1'))
            if not 1 <= count <= 256:
                return self.respond(400)
            incoming = json.loads(self.rfile.read(count))
            device = incoming.get('deviceId', '')
            if not isinstance(device, str) or not DEVICE.fullmatch(device):
                return self.respond(400)
            password = PASSWORD.read_text(encoding='utf-8').rstrip('\n')
            if not 16 <= len(password) <= 512:
                return self.respond(503)
            credentials = json.dumps({'Username': 'admin', 'Pw': password}).encode('utf-8')
            auth = 'MediaBrowser Client="Jellyfin Web", Device="HA Browser", DeviceId="' + device + '", Version="12.0.0"'
            conn = http.client.HTTPConnection('127.0.0.1', 8096, timeout=10)
            try:
                conn.request('POST', '/Users/AuthenticateByName', credentials,
                             {'Authorization': auth, 'Content-Type': 'application/json'})
                response = conn.getresponse()
                payload = response.read(128 * 1024)
                if response.status != 200:
                    return self.respond(503)
                data = json.loads(payload)
            finally:
                conn.close()
            user = data.get('User') or {}
            result = {
                'AccessToken': data.get('AccessToken'),
                'ServerId': data.get('ServerId'),
                'UserId': user.get('Id'),
                'ServerName': 'Jellyfin',
            }
            if not all(isinstance(v, str) and v for k, v in result.items() if k != 'ServerName'):
                return self.respond(503)
            body = json.dumps(result).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (OSError, ValueError, json.JSONDecodeError, http.client.HTTPException):
            return self.respond(503)

    def html_response(self, body, code=200):
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; style-src 'unsafe-inline'; "
                         "form-action 'self'; base-uri 'none'")
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def respond(self, code):
        self.send_response(code)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def log_message(self, *args):
        pass


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def main():
    if SOCKET_PATH.is_symlink():
        raise RuntimeError('Unsafe Jellyfin broker socket path')
    if SOCKET_PATH.exists():
        if not SOCKET_PATH.is_socket():
            raise RuntimeError('Unexpected Jellyfin broker socket file')
        SOCKET_PATH.unlink()
    with Server(str(SOCKET_PATH), Handler) as server:
        os.chown(SOCKET_PATH, 0, 2108)
        os.chmod(SOCKET_PATH, 0o660)
        server.serve_forever()


if __name__ == '__main__':
    main()
