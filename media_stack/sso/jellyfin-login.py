#!/usr/bin/env python3
"""Jellyfin HA-ingress-only Web session bootstrap (unpublished experiment).

The HA ingress nginx boundary validates the Supervisor peer and admin identity.
This root-only broker creates a distinct least-privileged Jellyfin identity
for each verified HA user and keeps native session tokens ONLY on the server.
Jellyfin Web sees a non-secret compatibility placeholder. Nginx auth_request
binds every backend API request to Supervisor's current HA user identity.
Neither the admin token nor any native Jellyfin bearer enters HA browser storage.
Native clients use Jellyfin's independently authenticated port and accounts.
"""
import argparse
from http.server import BaseHTTPRequestHandler
import http.client
import hashlib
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
import sys
import threading
import time
from urllib.parse import parse_qs, parse_qsl, quote, unquote, urlsplit

DATA = Path(os.environ.get('MEDIA_STACK_DATA_DIR', '/data'))
PASSWORD = DATA / 'internal/jellyfin.admin-password'
VIEWER_ID = DATA / 'internal/jellyfin.viewer-id'
PROFILES_FILE = DATA / 'internal/jellyfin.profiles.json'
PROFILE_CREATE_OPS_FILE = DATA / 'internal/jellyfin.profile-creates.json'
PROFILE_CREATE_AUDIT_FILE = DATA / 'internal/jellyfin.profile-create-recovery.log'
WEB_USERS_FILE = DATA / 'internal/jellyfin.web-users.json'
WEB_LINKS_FILE = DATA / 'internal/jellyfin.web-links.json'
SOCKET_PATH = Path('/run/media-stack-jellyfin-login.sock')
INGRESS = re.compile(r'^/api/hassio_ingress/[a-zA-Z0-9_-]{1,128}$')
DEVICE = re.compile(r'^[a-zA-Z0-9._:-]{8,100}$')
PAIR_CODE = re.compile(r'^[1-9][0-9]{5}$')
PROFILE_LABEL = re.compile(r'^[A-Za-z0-9](?:[A-Za-z0-9 _.-]{0,30}[A-Za-z0-9])?$')
PROFILE_KEY = re.compile(r'^p-[0-9a-f]{24}$')
PROFILE_CREATE_OPERATION = re.compile(r'^[A-Za-z0-9_-]{32,128}$')
USER_ID = re.compile(r'^[0-9a-fA-F]{32}$|^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$')
PAIR_TOKENS = {}
PAIR_LOCK = threading.Lock()
PAIR_TTL = 600
# An intentionally NON-SECRET Web compatibility marker, NOT a Jellyfin token.
# It is only meaningful behind Supervisor ingress; auth_request ignores it.
WEB_PLACEHOLDER = 'ha-managed-jellyfin-session-v1'
WEB_SESSIONS = {}
WEB_SESSION_LOCK = threading.RLock()
WEB_POLICY_RECHECK = 30  # seconds before a disabled/elevated user loses access
WEB_SESSION_TTL = 3600  # do not keep server-side Jellyfin bearer indefinitely
WEB_MAX_USERS = 32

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
    localStorage.removeItem('jellyfin_credentials');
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
    // Existing preview builds wrote a REAL Jellyfin administrator token on
    // this shared HA origin. Purge the old Jellyfin credentials, not HA data.
    // Do not preserve other stale user/server credentials in this origin.
    const saved = {Servers: []};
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


def _jellyfin_request(method, path, token=None, payload=None, expected=200, device=None):
    if device is None:
        auth = ('MediaBrowser Client="Media Stack", Device="HA device pairing", '
                'DeviceId="ha-pairing", Version="1.0"')
    else:
        if not isinstance(device, str) or not DEVICE.fullmatch(device):
            raise ValueError('Invalid internal Jellyfin Web device')
        auth = ('MediaBrowser Client="Jellyfin Web", Device="HA Ingress Web", '
                'DeviceId="' + device + '", Version="12.4.0"')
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


def _validate_create_operations(data):
    """Strict durable create journal; v1 loads as pending, v2 has tombstones.

    Retired operations retain their key and token forever. Their name and
    capacity reservation are released, but the original operation may never
    be reused even if a new account subsequently takes the same name.
    """
    if (not isinstance(data, dict) or type(data.get('version')) is not int or
            data['version'] not in (1, 2) or
            set(data) != {'version', 'operations'} or
            not isinstance(data['operations'], list) or
            len(data['operations']) > 64):
        raise ValueError('Unsupported profile creation operation state')
    seen_ops, seen_keys, seen_names, seen_ids = set(), set(), set(), set()
    normalised = []
    for item in data['operations']:
        if (not isinstance(item, dict) or
                set(item) != ({'operation', 'name', 'created_by', 'key', 'id'}
                              if data['version'] == 1 else
                              {'operation', 'name', 'created_by', 'key', 'id', 'state'})):
            raise ValueError('Invalid profile creation record')
        entry = dict(item)
        if data['version'] == 1:
            entry['state'] = 'pending'
        op, name, creator, key, uid, state = (entry[field] for field in (
            'operation', 'name', 'created_by', 'key', 'id', 'state'))
        if (not isinstance(op, str) or not PROFILE_CREATE_OPERATION.fullmatch(op) or
                not isinstance(name, str) or not PROFILE_LABEL.fullmatch(name) or
                not isinstance(creator, str) or not 1 <= len(creator) <= 128 or
                any(ord(c) < 32 or ord(c) == 127 for c in creator) or
                not isinstance(key, str) or not PROFILE_KEY.fullmatch(key) or
                (uid is not None and not _user_id(uid)) or
                state not in ('pending', 'retired') or
                (state == 'retired' and uid is not None)):
            raise ValueError('Invalid profile creation record')
        normalized_name = name.casefold()
        normalized_uid = uid.lower().replace('-', '') if uid else None
        if (op in seen_ops or key in seen_keys or
                (state == 'pending' and normalized_name in seen_names) or
                (normalized_uid is not None and normalized_uid in seen_ids)):
            raise ValueError('Duplicate profile creation record')
        seen_ops.add(op)
        seen_keys.add(key)
        if state == 'pending':
            seen_names.add(normalized_name)
        if normalized_uid is not None:
            seen_ids.add(normalized_uid)
        normalised.append(entry)
    return normalised


def _load_create_operations():
    try:
        content = _read_private(PROFILE_CREATE_OPS_FILE, maximum=65536)
    except FileNotFoundError:
        return []
    try:
        data = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('Corrupt profile creation operation state') from exc
    return _validate_create_operations(data)


def _save_create_operations(directory_fd, operations):
    """Durable intent *before* Jellyfin create; durable UID before registry."""
    operations = _validate_create_operations({'version': 2, 'operations': operations})
    name = PROFILE_CREATE_OPS_FILE.name
    try:
        existing = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                           dir_fd=directory_fd)
    except FileNotFoundError:
        pass
    else:
        try:
            info = os.fstat(existing)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                    info.st_mode & 0o077 or info.st_nlink != 1):
                raise ValueError('Unsafe create operation destination')
        finally:
            os.close(existing)
    temp_name = '.jellyfin.create-' + secrets.token_hex(12) + '.tmp'
    fd = os.open(temp_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600, dir_fd=directory_fd)
    try:
        raw = (json.dumps({'version': 2, 'operations': operations},
                          separators=(',', ':'), ensure_ascii=True) + '\n').encode('ascii')
        with os.fdopen(fd, 'wb', closefd=True) as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        os.fsync(directory_fd)
    finally:
        try:
            os.unlink(temp_name, dir_fd=directory_fd)
        except FileNotFoundError:
            pass


def create_profile(label, creator, operation=None):
    """Idempotent creator-bound native profile create, with durable fail-closed intent.

    A lost native create response leaves an intent without a UID. NEVER
    automatically create again or adopt by name. Only an administrator
    may reconcile that ambiguous operation using verified native evidence.
    """
    if not isinstance(label, str) or not PROFILE_LABEL.fullmatch(label):
        raise ValueError('Profile name must be 1-32 letters, numbers, spaces, dots, underscores or hyphens')
    if (not isinstance(creator, str) or not 1 <= len(creator) <= 128 or
            any(ord(c) < 32 or ord(c) == 127 for c in creator)):
        raise ValueError('Invalid Home Assistant identity')
    if operation is None:
        operation = secrets.token_urlsafe(32)
    if not isinstance(operation, str) or not PROFILE_CREATE_OPERATION.fullmatch(operation):
        raise ValueError('Invalid profile create operation')
    with _profiles_lock() as directory_fd:
        profiles = _load_profiles()
        operations = _load_create_operations()
        existing = next((record for record in operations
                         if record['operation'] == operation), None)
        if existing is not None and existing['state'] == 'retired':
            raise ValueError('Profile create operation permanently retired')
        if existing is not None and (existing['name'] != label or
                                     existing['created_by'] != creator):
            raise ValueError('Profile create operation belongs to a different request')
        if existing is None:
            # The native account may already exist for an uncommitted intent.
            # Reserve a slot for EVERY unresolved operation (including
            # id:null) so another owner cannot consume its last slot and
            # permanently strand recovery. Count completed operations by
            # their profile key ONCE, not once per registry+ledger entry.
            occupied_keys = {profile['key'] for profile in profiles}
            occupied_keys.update(record['key'] for record in operations
                                 if record['state'] == 'pending')
            if len(occupied_keys) >= 16 or len(operations) >= 64:
                raise ValueError('Household profile creation limit reached')
            if any(p['name'].casefold() == label.casefold() for p in profiles):
                raise ValueError('A profile with this name already exists')
            if any(entry['state'] == 'pending' and
                   entry['name'].casefold() == label.casefold()
                   for entry in operations):
                raise ValueError('Profile create requires original operation or trusted recovery')

        # Never reissue POST if a previous external create may have run.
        if existing is not None and existing['id'] is None:
            raise ValueError('Profile creation uncertain; trusted recovery required')
        token = _admin_token()
        expected_name = 'Media Stack - ' + label
        if existing is None:
            users = _jellyfin_request('GET', '/Users', token=token)
            if not isinstance(users, list) or any(
                    not isinstance(u, dict) or not isinstance(u.get('Name'), str)
                    for u in users):
                raise ValueError('Cannot verify Jellyfin user names')
            if any(u['Name'].casefold() == expected_name.casefold() for u in users):
                raise ValueError('Jellyfin account name belongs to an unmanaged user')
            reserved = {record['key'] for record in operations}
            key = 'p-' + secrets.token_hex(12)
            while key in reserved or any(p['key'] == key for p in profiles):
                key = 'p-' + secrets.token_hex(12)
            existing = {'operation': operation, 'name': label,
                        'created_by': creator, 'key': key, 'id': None,
                        'state': 'pending'}
            operations.append(existing)
            # Stop BEFORE native side effect unless the intent is durable.
            _save_create_operations(directory_fd, operations)
            created = _jellyfin_request(
                'POST', '/Users/New', token=token,
                payload={'Name': expected_name, 'Password': secrets.token_urlsafe(36)})
            uid = created.get('Id') if isinstance(created, dict) else None
            if not _user_id(uid):
                raise ValueError('Native user creation returned unknown identity')
            existing['id'] = uid
            # An error here may leave the last intent (UID unknown).
            # Never blindly retry native POST after any such error.
            _save_create_operations(directory_fd, operations)

        uid = existing['id']
        user = _verified_user(token, uid)
        if user.get('Name') != expected_name:
            raise ValueError('Native profile name changed; trusted recovery required')
        result = {'key': existing['key'], 'name': label,
                  'id': uid, 'created_by': creator}
        matches = [p for p in profiles
                   if (p['key'] == result['key'] or
                       p['name'].casefold() == label.casefold() or
                       p['id'].lower().replace('-', '') == uid.lower().replace('-', ''))]
        if matches:
            if len(matches) != 1 or matches[0] != result:
                raise ValueError('Profile registry conflicts with durable create intent')
            return result
        if len(profiles) >= 16:
            raise ValueError('Household profile limit reached')
        _save_profiles(directory_fd, profiles + [result])
        return result


def _recovery_audit(directory_fd, event):
    """Durable root-only append of an *attempt* before operator identity binding.

    The event proves an approved recovery was attempted, not that it
    completed; the operation journal remains the canonical outcome.
    """
    name = PROFILE_CREATE_AUDIT_FILE.name
    fd = os.open(name, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW |
                 os.O_CLOEXEC, 0o600, dir_fd=directory_fd)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                info.st_mode & 0o077 or info.st_nlink != 1):
            raise ValueError('Unsafe profile recovery audit log')
        raw = (json.dumps(event, ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii')
        if os.write(fd, raw) != len(raw):
            raise OSError('Partial operator recovery audit')
        os.fsync(fd)
        # When the audit log was created for the first time, its directory
        # entry must also be durable before committing the UID journal.
        os.fsync(directory_fd)
    finally:
        os.close(fd)


def reconcile_profile_create(operation, creator, user_id, *,
                             confirmed_uid, evidence, apply=False):
    """Explicit operator-bound recovery for a creation whose native UID was lost.

    There is NO automated name-based adoption. The operator must use
    independent evidence identifying the exact native Jellyfin UID
    originating in this previously submitted operation. This checks
    the candidate's exact native identity and policy, and refuses
    duplicates, but it CANNOT prove provenance by itself. Never call
    from an unprivileged HA HTTP endpoint.
    """
    if (not isinstance(operation, str) or not PROFILE_CREATE_OPERATION.fullmatch(operation) or
            not isinstance(creator, str) or not 1 <= len(creator) <= 128 or
            any(ord(c) < 32 or ord(c) == 127 for c in creator) or
            not _user_id(user_id) or
            not isinstance(confirmed_uid, str) or
            confirmed_uid != user_id or
            not isinstance(evidence, str) or not 16 <= len(evidence) <= 512 or
            any(ord(c) < 32 or ord(c) == 127 for c in evidence)):
        raise ValueError('Recovery requires exact operation, creator, repeated UID and evidence')
    with _profiles_lock() as directory_fd:
        profiles = _load_profiles()
        operations = _load_create_operations()
        row = next((item for item in operations
                    if item['operation'] == operation), None)
        if row is None or row['created_by'] != creator or row['state'] != 'pending':
            raise ValueError('Unknown recovery operation or owner')
        if row['id'] is not None:
            raise ValueError('Recovery operation already has a recorded native UID')
        if len(profiles) >= 16:
            raise ValueError('Household profile limit reached')
        normalized_uid = user_id.lower().replace('-', '')
        if (any(p['key'] == row['key'] or
                p['name'].casefold() == row['name'].casefold() or
                p['id'].lower().replace('-', '') == normalized_uid for p in profiles) or
                any(item is not row and item['id'] is not None and
                    item['id'].lower().replace('-', '') == normalized_uid
                    for item in operations)):
            raise ValueError('Recovery native UID conflicts with an existing profile')
        token = _admin_token()
        users = _jellyfin_request('GET', '/Users', token=token)
        expected_name = 'Media Stack - ' + row['name']
        if not isinstance(users, list) or any(
                not isinstance(u, dict) or not isinstance(u.get('Name'), str) or
                not _user_id(u.get('Id')) for u in users):
            raise ValueError('Cannot verify native account inventory')
        matching_names = [u for u in users if u['Name'].casefold() == expected_name.casefold()]
        if (len(matching_names) != 1 or
                matching_names[0]['Id'].lower().replace('-', '') != normalized_uid):
            raise ValueError('Native recovery candidate not uniquely identified')
        native = _verified_user(token, user_id)
        if native.get('Name') != expected_name:
            raise ValueError('Native recovery name mismatch')
        result = {'operation': operation, 'created_by': creator,
                  'name': row['name'], 'id': user_id, 'verified': True}
        if not apply:
            return result
        # This is an explicit human decision. If audit persistence fails,
        # do not mutate the identity journal. Neither approval nor the
        # readback is sufficient to infer provenance automatically.
        _recovery_audit(directory_fd, {
            'event': 'operator-approved-uid-binding',
            'time_unix': int(time.time()), 'operation': operation,
            'creator': creator, 'native_uid': user_id, 'evidence': evidence,
        })
        row['id'] = user_id
        _save_create_operations(directory_fd, operations)
        return result


def retire_no_effect_profile_create(operation, creator, *, confirmed_operation,
                                    evidence, apply=False):
    """Explicit root-operator retirement ONLY after independent no-effect proof.

    Native name absence cannot establish whether /Users/New ran or might
    still complete. The operator must independently prove a final no-effect
    outcome before --apply. Tombstones are retained indefinitely to prevent
    stale browser retries from resurrecting an old creation operation.
    """
    if (not isinstance(operation, str) or
            not PROFILE_CREATE_OPERATION.fullmatch(operation) or
            not isinstance(creator, str) or not 1 <= len(creator) <= 128 or
            any(ord(c) < 32 or ord(c) == 127 for c in creator) or
            confirmed_operation != operation or
            not isinstance(evidence, str) or not 32 <= len(evidence) <= 512 or
            any(ord(c) < 32 or ord(c) == 127 for c in evidence)):
        raise ValueError('Retirement requires exact operation, owner, repeated operation and independent no-effect evidence')
    with _profiles_lock() as directory_fd:
        profiles = _load_profiles()
        operations = _load_create_operations()
        row = next((item for item in operations
                    if item['operation'] == operation), None)
        if row is None or row['created_by'] != creator:
            raise ValueError('Unknown retirement operation or owner')
        if row['state'] != 'pending':
            raise ValueError('Operation already retired; tombstone is permanent')
        if row['id'] is not None:
            raise ValueError('Cannot retire an operation with a recorded native UID')
        if (any(p['key'] == row['key'] or
                p['name'].casefold() == row['name'].casefold()
                for p in profiles) or
                any(item is not row and item['state'] == 'pending' and
                    item['name'].casefold() == row['name'].casefold()
                    for item in operations)):
            raise ValueError('Retirement conflicts with a current registered profile')
        # This is an additional conservative check, NOT proof of no effect.
        # An account could have been renamed or an in-flight POST might later
        # finish. Independent operator evidence must cover those cases.
        token = _admin_token()
        users = _jellyfin_request('GET', '/Users', token=token)
        expected_name = 'Media Stack - ' + row['name']
        if not isinstance(users, list) or any(
                not isinstance(user, dict) or
                not isinstance(user.get('Name'), str) or
                not _user_id(user.get('Id')) for user in users):
            raise ValueError('Cannot verify native account inventory')
        if any(user['Name'].casefold() == expected_name.casefold()
               for user in users):
            raise ValueError('Native account still exists; refuse no-effect retirement')
        result = {'operation': operation, 'created_by': creator,
                  'name': row['name'], 'verified_no_matching_name': True}
        if not apply:
            return result
        _recovery_audit(directory_fd, {
            'event': 'operator-approved-no-effect-retirement',
            'time_unix': int(time.time()),
            'operation': operation, 'creator': creator,
            'name': row['name'], 'evidence': evidence,
        })
        row['state'] = 'retired'
        # Atomic durable journal state change: release slot/name and fence
        # stale operation in the SAME rename+fsync transaction.
        _save_create_operations(directory_fd, operations)
        return result


def pending_profile_creates(creator, profiles=None):
    """Only the original HA creator may see/resume their pending intents.

    A known exact native UID can be reverified on POST. Unknown native
    result remains operator-only; do not offer a blind retry button.
    """
    if (not isinstance(creator, str) or not 1 <= len(creator) <= 128 or
            any(ord(c) < 32 or ord(c) == 127 for c in creator)):
        raise ValueError('Invalid trusted HA identity')
    if profiles is None:
        profiles = list_profiles()
    complete_keys = {p['key'] for p in profiles}
    return [{'operation': item['operation'], 'name': item['name'],
             'recoverable': item['id'] is not None}
            for item in _load_create_operations()
            if item['created_by'] == creator and item['state'] == 'pending'
            and item['key'] not in complete_keys]


def _web_name(ha_id):
    # Stable account name avoids exposing HA usernames and forbids an HA
    # attacker from selecting a Jellyfin admin/user by name.
    return 'Media Stack Web - ' + hashlib.sha256(ha_id.encode('utf-8')).hexdigest()[:24]


def _validate_web_users(raw):
    if (not isinstance(raw, dict) or set(raw) != {'version', 'users'} or
            raw['version'] != 1 or not isinstance(raw['users'], list) or
            len(raw['users']) > WEB_MAX_USERS):
        raise ValueError('Unsupported managed Web identity state')
    seen_ha, seen_ids = set(), set()
    for user in raw['users']:
        if not isinstance(user, dict) or set(user) != {'ha_id', 'id', 'name'}:
            raise ValueError('Invalid managed Web identity entry')
        ha_id, uid, name = user['ha_id'], user['id'], user['name']
        if (not isinstance(ha_id, str) or not 1 <= len(ha_id) <= 128 or
                any(ord(ch) < 32 or ord(ch) == 127 for ch in ha_id) or
                not _user_id(uid) or not isinstance(name, str) or
                name != _web_name(ha_id)):
            raise ValueError('Invalid managed Web identity entry')
        if ha_id in seen_ha or uid.lower().replace('-', '') in seen_ids:
            raise ValueError('Duplicate managed Web identity')
        seen_ha.add(ha_id)
        seen_ids.add(uid.lower().replace('-', ''))
    return raw['users']


def _load_web_users():
    try:
        data = json.loads(_read_private(WEB_USERS_FILE))
    except FileNotFoundError:
        return []
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError('Corrupt managed Web identity state') from exc
    return _validate_web_users(data)


def _save_web_users(directory, users):
    _validate_web_users({'version': 1, 'users': users})
    # Protect the persisted mapping with identical permissions and atomicity
    # as the independently-managed native household profile identities.
    try:
        fd = os.open(WEB_USERS_FILE.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=directory)
    except FileNotFoundError:
        pass
    else:
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                    info.st_mode & 0o077 or info.st_nlink != 1):
                raise ValueError('Unsafe managed Web identity file')
        finally:
            os.close(fd)
    temporary = '.jellyfin.web-users.' + secrets.token_hex(12) + '.tmp'
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write((json.dumps({'version': 1, 'users': users},
                                     ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, WEB_USERS_FILE.name,
                   src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass



def _validate_web_links(raw):
    if (not isinstance(raw, dict) or set(raw) != {'version', 'links'} or
            type(raw['version']) is not int or raw['version'] != 1 or
            not isinstance(raw['links'], list) or len(raw['links']) > WEB_MAX_USERS):
        raise ValueError('Unsupported Web household link state')
    seen_ha, seen_keys = set(), set()
    for entry in raw['links']:
        if not isinstance(entry, dict) or set(entry) != {'ha_id', 'profile_key'}:
            raise ValueError('Invalid Web household link')
        ha_id, key = entry['ha_id'], entry['profile_key']
        if (not isinstance(ha_id, str) or not 1 <= len(ha_id) <= 128 or
                any(ord(ch) < 32 or ord(ch) == 127 for ch in ha_id) or
                not isinstance(key, str) or not PROFILE_KEY.fullmatch(key) or
                ha_id in seen_ha or key in seen_keys):
            raise ValueError('Invalid or duplicate Web household link')
        seen_ha.add(ha_id)
        seen_keys.add(key)
    return raw['links']


def _load_web_links():
    try:
        payload = _read_private(WEB_LINKS_FILE)
    except FileNotFoundError:
        return []
    try:
        raw = json.loads(payload)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError('Corrupt Web household link state') from exc
    return _validate_web_links(raw)


def _save_web_links(directory, links):
    _validate_web_links({'version': 1, 'links': links})
    # Same owner-only atomic write pattern as private Web accounts. The file
    # contains no Jellyfin secrets, passwords, or caller-provided user IDs.
    try:
        fd = os.open(WEB_LINKS_FILE.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=directory)
    except FileNotFoundError:
        pass
    else:
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                    info.st_mode & 0o077 or info.st_nlink != 1):
                raise ValueError('Unsafe Web household link state')
        finally:
            os.close(fd)
    temporary = '.jellyfin.web-links.' + secrets.token_hex(12) + '.tmp'
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write((json.dumps({'version': 1, 'links': links},
                                     ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, WEB_LINKS_FILE.name,
                   src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass


def _linked_identity(ha_id):
    """Resolve explicit, creator-owned link; never trust a browser userId.

    An invalid/reassigned profile must fail closed, not silently revert to
    an older Web-only identity (which might expose different watch history).
    """
    links = [x for x in _load_web_links() if x['ha_id'] == ha_id]
    if not links:
        return None
    entry = links[0]
    profile = next((p for p in _load_profiles() if p['key'] == entry['profile_key']), None)
    if not profile or profile['created_by'] != ha_id:
        raise ValueError('Web household link no longer belongs to this HA user')
    return {'ha_id': ha_id, 'id': profile['id'],
            'name': 'Media Stack - ' + profile['name']}


def _existing_web_identity(ha_id):
    linked = _linked_identity(ha_id)
    if linked:
        return linked
    return next((u for u in _load_web_users() if u['ha_id'] == ha_id), None)



def _revoke_web_session(ha_id):
    """Discard HA's browser authority and revoke ONLY that Jellyfin Web token.

    Must be called under WEB_SESSION_LOCK. The native TV/phone's independent
    token/device is never touched. On backend failure the HA proxy remains
    fail-closed; caller sees the failure before changing the persisted link.
    """
    previous = WEB_SESSIONS.pop(ha_id, None)
    if previous is not None:
        _jellyfin_request('POST', '/Sessions/Logout', token=previous['token'],
                          device=previous.get('device'), expected=204)


def unlink_web_profile(ha_id):
    """Explicitly disconnect this HA user's Web identity from their devices.

    The next Web SSO returns to the immutable legacy Web-only account, or
    creates a new Web-only user. Native devices remain signed in and keep all
    their existing history; neither the link nor unlink migrates watch data.
    """
    if (not isinstance(ha_id, str) or not 1 <= len(ha_id) <= 128 or
            any(ord(ch) < 32 or ord(ch) == 127 for ch in ha_id)):
        raise ValueError('Invalid HA identity for Web unlink')
    with WEB_SESSION_LOCK:
        with _profiles_lock() as directory:
            links = _load_web_links()
            selected = next((x for x in links if x['ha_id'] == ha_id), None)
            if selected is None:
                raise ValueError('No household Web link to revoke')
            # An orphaned or reassigned link must not silently reset state.
            # Only the original creator may explicitly break this binding.
            linked = _linked_identity(ha_id)
            if linked is None:
                raise ValueError('Web household link no longer valid')
            _revoke_web_session(ha_id)
            _save_web_links(directory, [x for x in links if x['ha_id'] != ha_id])
            return selected['profile_key']


def link_web_profile(ha_id, profile_key):
    """User-initiated, one-to-one link to a profile they themselves created.

    The trusted nginx/HA ingress supplies ha_id. No form field can assign
    another HA identity or arbitrary Jellyfin account ID. A profile can be
    paired to other devices but not linked into a different HA user's Web SSO.
    """
    if (not isinstance(ha_id, str) or not 1 <= len(ha_id) <= 128 or
            any(ord(ch) < 32 or ord(ch) == 127 for ch in ha_id) or
            not isinstance(profile_key, str) or not PROFILE_KEY.fullmatch(profile_key)):
        raise ValueError('Invalid Web household profile link')
    with WEB_SESSION_LOCK:
        with _profiles_lock() as directory:
            profiles = _load_profiles()
            profile = next((p for p in profiles if p['key'] == profile_key), None)
            if not profile or profile['created_by'] != ha_id:
                raise ValueError('Cannot link an unowned household profile')
            links = _load_web_links()
            if any(link['ha_id'] != ha_id and link['profile_key'] == profile_key for link in links):
                raise ValueError('Household profile already linked to another HA user')
            token = _admin_token()
            actual = _verified_user(token, profile['id'])
            if actual.get('Name') != 'Media Stack - ' + profile['name']:
                raise ValueError('Managed household account was renamed')
            updated = [link for link in links if link['ha_id'] != ha_id]
            updated.append({'ha_id': ha_id, 'profile_key': profile_key})
            # No-op linking should not unnecessarily revoke the current Web
            # session; a real switch logs out only the previous Web token.
            if updated != links:
                _revoke_web_session(ha_id)
                _save_web_links(directory, updated)
            return profile


def _web_identity(ha_id, token):
    if (not isinstance(ha_id, str) or not 1 <= len(ha_id) <= 128 or
            any(ord(ch) < 32 or ord(ch) == 127 for ch in ha_id)):
        raise ValueError('Invalid Home Assistant user identity')
    # Same POSIX process-wide lock as household profile creation; avoids
    # duplicate users on concurrent browser loads across child threads.
    with _profiles_lock() as directory:
        identity = _existing_web_identity(ha_id)
        if identity is None:
            users = _load_web_users()
            if len(users) >= WEB_MAX_USERS:
                raise ValueError('Maximum managed Web account count reached')
            name = _web_name(ha_id)
            existing = _jellyfin_request('GET', '/Users', token=token)
            if (not isinstance(existing, list) or any(
                    not isinstance(u, dict) or not isinstance(u.get('Name'), str)
                    for u in existing)):
                raise ValueError('Cannot enumerate Jellyfin users')
            if any(u['Name'].casefold() == name.casefold() for u in existing):
                raise ValueError('Web playback account name belongs to an unmanaged user')
            created = _jellyfin_request('POST', '/Users/New', token=token,
                                       payload={'Name': name,
                                                'Password': secrets.token_urlsafe(36)})
            uid = created.get('Id') if isinstance(created, dict) else None
            if not _user_id(uid):
                raise ValueError('No valid managed Web account ID was returned')
            _verified_user(token, uid)
            identity = {'ha_id': ha_id, 'id': uid, 'name': name}
            _save_web_users(directory, users + [identity])
        actual = _verified_user(token, identity['id'])
        if actual.get('Name') != identity['name']:
            raise ValueError('Managed Web account renamed')
        return identity


def _web_jellyfin_login(user_id, admin, device):
    """Acquire a non-admin native session via Jellyfin's own Quick Connect.

    The broker is the trusted *client*, authorizer and redeemer. No reusable
    user password or Quick Connect code/secret is sent to a browser.
    """
    request_device = 'ha-web-' + hashlib.sha256(
        (user_id + ':' + device).encode('ascii')).hexdigest()[:28]
    initiated = _jellyfin_request('POST', '/QuickConnect/Initiate', device=request_device)
    code = initiated.get('Code') if isinstance(initiated, dict) else None
    secret = initiated.get('Secret') if isinstance(initiated, dict) else None
    if (not isinstance(code, str) or not PAIR_CODE.fullmatch(code) or
            not isinstance(secret, str) or not 12 <= len(secret) <= 512):
        raise ValueError('Jellyfin native Web sign-in unavailable')
    approved = _jellyfin_request(
        'POST', f'/QuickConnect/Authorize?code={quote(code)}&userId={quote(user_id)}',
        token=admin, device=request_device)
    if approved is not True:
        raise ValueError('Jellyfin Web sign-in was not approved')
    signed = _jellyfin_request('POST', '/Users/AuthenticateWithQuickConnect',
                              payload={'Secret': secret}, device=request_device)
    if not isinstance(signed, dict):
        raise ValueError('Jellyfin Web sign-in returned no session')
    token = signed.get('AccessToken')
    server_id = signed.get('ServerId')
    user = signed.get('User') or {}
    policy = user.get('Policy') if isinstance(user, dict) else None
    if (not isinstance(token, str) or len(token) < 20 or
            not isinstance(server_id, str) or not server_id or
            not isinstance(policy, dict) or policy.get('IsAdministrator') is not False or
            policy.get('IsDisabled') is not False or
            not isinstance(user.get('Id'), str) or
            user['Id'].replace('-', '').lower() != user_id.replace('-', '').lower()):
        raise ValueError('Unexpected privileged or mismatched Web session')
    return {'token': token, 'user_id': user_id, 'server_id': server_id,
            'device': request_device}


def new_web_session(ha_id, device):
    if not isinstance(device, str) or not DEVICE.fullmatch(device):
        raise ValueError('Invalid Jellyfin browser device ID')
    # Serialize issuance for a given broker process; credentials remain
    # in memory rather than HA browser storage or persistent state.
    with WEB_SESSION_LOCK:
        admin = _admin_token()
        identity = _web_identity(ha_id, admin)
        # Logout the old browser token before creating a new session. Avoid
        # the same-device Jellyfin login retiring or mixing session records.
        _revoke_web_session(ha_id)
        session = _web_jellyfin_login(identity['id'], admin, device)
        now = time.monotonic()
        WEB_SESSIONS[ha_id] = dict(session, expires=now + WEB_SESSION_TTL,
                                   verified=now)
        return {'AccessToken': WEB_PLACEHOLDER, 'ServerId': session['server_id'],
                'UserId': session['user_id'], 'ServerName': 'Jellyfin'}



def _assert_web_request_identity(uri, user_id):
    """Refuse browser-supplied Jellyfin *user selectors* outside its HA user.

    Jellyfin may legitimately accept a UserId query on recommendations and
    per-user endpoints; it must always name the account validated by the
    broker. This is defence in depth, not a replacement for Jellyfin's API
    policy or the Supervisor ingress admin gate.
    """
    if not isinstance(uri, str) or not 1 <= len(uri) <= 4096 or '\r' in uri or '\n' in uri:
        raise ValueError('Missing or unsafe proxied Jellyfin request')
    parsed = urlsplit(uri)
    if parsed.scheme or parsed.netloc or not parsed.path.startswith('/jellyfin/'):
        raise ValueError('Unexpected proxied Jellyfin path')
    path = unquote(parsed.path, errors='strict')
    # nginx routes using its canonical $uri, while auth_request sees the raw
    # $request_uri. Both MUST resolve to the same user selector: nginx may
    # compress //, resolve /../ and decode %XX before forwarding to Jellyfin.
    # Preserve legitimate one-time-encoded literal '%' in item names (e.g.
    # /Items/123%25), but reject a second decoding layer such as %2555sers.
    if (('\\' in path) or '//' in path or
            any(segment in ('.', '..') for segment in path.split('/')) or
            re.search(r'%[0-9a-f]{2}', path, re.IGNORECASE)):
        raise ValueError('Ambiguous Jellyfin request path normalization')
    segments = path.split('/')
    # On /Users routes, avoid path decoders disagreeing about double-encoded
    # aliases; elsewhere ordinary Jellyfin media names may contain '%' safely.
    if len(segments) >= 3 and segments[2].casefold() == 'users' and '%' in path:
        raise ValueError('Ambiguous Jellyfin user request path')
    if len(segments) >= 4 and segments[2].casefold() == 'users':
        selected = segments[3]
        # /Users/Me and public/auth API paths have no arbitrary user selector.
        if _user_id(selected) and selected.replace('-', '').casefold() != user_id.replace('-', '').casefold():
            raise ValueError('Cross-user Jellyfin API path')
    if parsed.query:
        if len(parsed.query) > 2048:
            raise ValueError('Excessive Jellyfin query')
        for key, value in parse_qsl(parsed.query, keep_blank_values=True,
                                    strict_parsing=False, max_num_fields=64):
            if key.casefold() in ('userid', 'user_id', 'userids', 'user_ids'):
                ids = [v.strip() for v in value.split(',')]
                if not ids or any(not _user_id(v) or
                                  v.replace('-', '').casefold() != user_id.replace('-', '').casefold()
                                  for v in ids):
                    raise ValueError('Cross-user Jellyfin API query')


def backend_web_authorization(ha_id, request_uri=None):
    """Return sensitive header ONLY to nginx internal auth_request, never JS."""
    with WEB_SESSION_LOCK:
        session = WEB_SESSIONS.get(ha_id)
        now = time.monotonic()
        if not session:
            raise ValueError('No active HA-identity-bound Jellyfin Web session')
        if session['expires'] < now:
            _revoke_web_session(ha_id)
            raise ValueError('Expired HA-identity-bound Jellyfin Web session')
        if now - session['verified'] >= WEB_POLICY_RECHECK:
            admin = _admin_token()
            try:
                identity = _existing_web_identity(ha_id)
            except (OSError, ValueError):
                _revoke_web_session(ha_id)
                raise
            if not identity or session['user_id'].replace('-', '').lower() != identity['id'].replace('-', '').lower():
                _revoke_web_session(ha_id)
                raise ValueError('Managed Web session identity no longer valid')
            try:
                user = _verified_user(admin, identity['id'])
                if user.get('Name') != identity['name']:
                    raise ValueError('Managed Web session name changed')
            except (OSError, ValueError):
                _revoke_web_session(ha_id)
                raise
            session['verified'] = now
        _assert_web_request_identity(request_uri, session['user_id'])
        # This is used as an internal subrequest response *header*, invisible
        # to browsers, native Jellyfin clients and other HA network peers.
        return ('MediaBrowser Client="Jellyfin Web", Device="HA Ingress", '
                'DeviceId="ha-web-proxy", Version="12.4.0", '
                'Token="' + session['token'] + '"')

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
              create_token=None, selected='shared', owner=None,
              web_link_token=None, linked_key=None, unlink_token=None,
              create_operation=None, create_label='', pending_creates=None):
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
    if create_token is not None and create_operation is None:
        create_operation = secrets.token_urlsafe(32)
    create = '' if create_token is None else f"""
    <h2>Add a household profile</h2>
    <p>Each profile has separate watch history, playback progress, and favourites.
    This profile can later be selected for any household device.</p>
    <form method="post" action="pair" autocomplete="off">
      <input type="hidden" name="csrf" value="{html.escape(create_token, quote=True)}">
      <input type="hidden" name="action" value="create">
      <input type="hidden" name="operation" value="{html.escape(create_operation, quote=True)}">
      <label for="name">Profile name</label>
      <input id="name" name="name" type="text" maxlength="32"
             value="{html.escape(create_label, quote=True)}" required
             pattern="[A-Za-z0-9][A-Za-z0-9 _.-]*">
      <button type="submit">Add profile</button>
    </form>"""
    pending_html = ''
    for pending in pending_creates or []:
        escaped_name = html.escape(pending['name'])
        if pending['recoverable']:
            pending_html += f"""
    <form method="post" action="pair" autocomplete="off">
      <input type="hidden" name="csrf" value="{html.escape(pending['csrf'], quote=True)}">
      <input type="hidden" name="action" value="create">
      <input type="hidden" name="operation" value="{html.escape(pending['operation'], quote=True)}">
      <input type="hidden" name="name" value="{html.escape(pending['name'], quote=True)}">
      <button type="submit">Resume profile: {escaped_name}</button>
    </form>"""
        else:
            pending_html += f"""<p role="status">Profile {escaped_name}
    needs administrator recovery. Native creation could not be confirmed.</p>"""
    owned = [profile for profile in profiles if owner and profile['created_by'] == owner]
    owned_options = ''.join(
        f'<option value="{html.escape(p["key"], quote=True)}"'
        f'{" selected" if p["key"] == linked_key else ""}>{html.escape(p["name"])}</option>'
        for p in owned)
    web_link = '' if not owned or web_link_token is None else f"""
    <h2>Use my profile in Jellyfin Web</h2>
    <p>Select a profile you created for yourself and also pair to your own
    phone or TV. Your Web and native devices will then share Jellyfin watch
    history, resume position, favourites and recommendation inputs.
    Existing Web-only history is not automatically merged. This changes only
    the current authenticated HA user's Web session; other household members
    cannot select your profile for theirs.</p>
    <form method="post" action="pair" autocomplete="off">
      <input type="hidden" name="csrf" value="{html.escape(web_link_token, quote=True)}">
      <input type="hidden" name="action" value="web-link">
      <label for="web-profile">My Web playback profile</label>
      <select id="web-profile" name="profile" required>{owned_options}</select>
      <button type="submit">Use this profile for my Web session</button>
    </form>"""
    unlink = '' if linked_key is None or unlink_token is None else f"""
    <h2>Disconnect Web profile</h2>
    <p>Stop sharing watch history and resume position with this profile in
    HA Web. Your TVs and phones remain linked and retain all their watch data.
    Your next Web sign-in uses the previous Web-only account, not this profile.</p>
    <form method="post" action="pair" autocomplete="off">
      <input type="hidden" name="csrf" value="{html.escape(unlink_token, quote=True)}">
      <input type="hidden" name="action" value="web-unlink">
      <button type="submit">Disconnect my Web profile</button>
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
    {feedback}{form}{create}{pending_html}{web_link}{unlink}
    <p><small>Codes expire after 10 minutes. Only pair devices you recognise.
    All Home Assistant administrators can pair any household profile.</small></p>
    </body></html>""".encode('utf-8')


def jellyfin_web_menu_config(ingress, stock_config):
    """Stock Jellyfin Web menu entry; never include native tokens or HA IDs.

    Only the Supervisor-verified HA ingress may request this response.
    All other stock Web config keys and native/direct client behavior stay
    untouched. The linked page requires fresh HA user/CSRF on actions.
    """
    if not isinstance(ingress, str) or not INGRESS.fullmatch(ingress):
        raise ValueError('Invalid trusted ingress path')
    if not isinstance(stock_config, dict):
        raise ValueError('Missing native Jellyfin Web config')
    links = stock_config.get('menuLinks')
    if (not isinstance(links, list) or len(links) > 32 or
            any(not isinstance(link, dict) for link in links)):
        raise ValueError('Unexpected native Jellyfin Web menu links')
    url = ingress + '/jellyfin/pair'
    result = dict(stock_config)
    # Preserve native menu entries; avoid duplicate broker entries on replay.
    result['menuLinks'] = [dict(link) for link in links]
    if not any(link.get('url') == url for link in result['menuLinks']):
        result['menuLinks'].append({
            'name': 'Profiles & devices', 'url': url, 'icon': 'people',
        })
    return result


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
        if self.path == '/web-config' and self.check_ingress():
            user = self.headers.get('X-Media-Ha-User-Id', '')
            if (not isinstance(user, str) or not 1 <= len(user) <= 128 or
                    any(ord(c) < 32 or ord(c) == 127 for c in user)):
                return self.respond(403)
            try:
                stock = _jellyfin_request('GET', '/web/config.json')
                config = jellyfin_web_menu_config(
                    self.headers['X-Ingress-Path'], stock)
                body = json.dumps(config, ensure_ascii=True,
                                  separators=(',', ':')).encode('utf-8')
            except (OSError, ValueError, KeyError, TypeError):
                return self.respond(503)
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == '/authorize' and self.check_ingress():
            user = self.headers.get('X-Media-Ha-User-Id', '')
            method = self.headers.get('X-Media-Request-Method', '')
            scheme = self.headers.get('X-Forwarded-Proto', '')
            host = self.headers.get('X-Forwarded-Host', '')
            origin = self.headers.get('X-Media-Request-Origin', '')
            if (not user or len(user) > 128 or
                    method not in ('GET', 'HEAD', 'OPTIONS', 'POST', 'PUT', 'PATCH', 'DELETE') or
                    scheme not in ('http', 'https') or
                    not host or '/' in host or '\r' in host or '\n' in host or
                    (method not in ('GET', 'HEAD', 'OPTIONS') and
                     origin != f'{scheme}://{host}')):
                return self.respond(403)
            try:
                header = backend_web_authorization(
                    user, self.headers.get('X-Media-Request-Uri', ''))
            except (OSError, ValueError, KeyError):
                return self.respond(401)
            self.send_response(204)
            self.send_header('X-Jellyfin-Backend-Authorization', header)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if self.path == '/pair' and self.check_ingress():
            user = self.headers.get('X-Media-Ha-User-Id', '')
            if not user or len(user) > 128:
                return self.respond(403)
            try:
                profiles = list_profiles()
                links = _load_web_links()
                linked_key = next((link['profile_key'] for link in links
                                   if link['ha_id'] == user), None)
                token = new_pair_token(user, 'pair')
                create = new_pair_token(user, 'create')
                pending_creates = pending_profile_creates(user, profiles)
                for pending in pending_creates:
                    if pending['recoverable']:
                        pending['csrf'] = new_pair_token(user, 'create')
                web_link_token = (new_pair_token(user, 'web-link') if any(
                    p['created_by'] == user for p in profiles) else None)
                unlink_token = (new_pair_token(user, 'web-unlink') if linked_key else None)
            except (OSError, ValueError):
                return self.respond(503)
            return self.html_response(pair_page(self.headers['X-Ingress-Path'],
                                               token=token, create_token=create,
                                               profiles=profiles, owner=user,
                                               linked_key=linked_key,
                                               web_link_token=web_link_token,
                                               unlink_token=unlink_token,
                                               pending_creates=pending_creates))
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
                                  max_num_fields=5)
                purpose = params.get('action', [''])[0]
                if purpose not in ('pair', 'create', 'web-link', 'web-unlink'):
                    return self.respond(400)
                allowed = ({'csrf', 'action', 'profile', 'code'} if purpose == 'pair'
                           else {'csrf', 'action', 'profile'} if purpose == 'web-link'
                           else {'csrf', 'action'} if purpose == 'web-unlink'
                           else {'csrf', 'action', 'name', 'operation'})
                if set(params) != allowed or any(len(values) != 1 for values in params.values()):
                    if purpose == 'create':
                        return self.html_response(
                            pair_page('', message='Malformed profile creation request'), 400)
                    return self.respond(400)
                token = params['csrf'][0]
                if not consume_pair_token(token, user, purpose):
                    return self.respond(403)
                if purpose == 'web-unlink':
                    unlink_web_profile(user)
                    profiles = list_profiles()
                    return self.html_response(pair_page(
                        '', token=new_pair_token(user, 'pair'),
                        create_token=new_pair_token(user, 'create'),
                        web_link_token=(new_pair_token(user, 'web-link') if any(
                            p['created_by'] == user for p in profiles) else None),
                        owner=user, profiles=profiles,
                        message='Web profile disconnected. Reopen Jellyfin Web to use your separate Web-only account.'))
                if purpose == 'web-link':
                    linked = link_web_profile(user, params['profile'][0])
                    profiles = list_profiles()
                    return self.html_response(pair_page(
                        '', token=new_pair_token(user, 'pair'),
                        create_token=new_pair_token(user, 'create'),
                        web_link_token=new_pair_token(user, 'web-link'),
                        owner=user, linked_key=linked['key'],
                        unlink_token=new_pair_token(user, 'web-unlink'), profiles=profiles,
                        message='Web profile linked. Open Jellyfin Web again to use the same profile as your devices.'))
                if purpose == 'create':
                    create_operation = params['operation'][0]
                    create_name = params['name'][0]
                    try:
                        profile = create_profile(create_name, user, create_operation)
                    except (OSError, ValueError):
                        # The same durable operation ID MUST be retained when
                        # refreshing the one-shot CSRF after an ambiguous
                        # native POST or directory fsync failure. A new ID
                        # must NEVER silently adopt a colliding user by name.
                        return self.html_response(pair_page(
                            '', token=new_pair_token(user, 'pair'),
                            create_token=new_pair_token(user, 'create'),
                            create_operation=create_operation, create_label=create_name,
                            profiles=list_profiles(), owner=user,
                            message=('Creation not confirmed. Retry this same form. '
                                     'If still pending, ask an administrator to reconcile '
                                     'the account before starting a new profile.')), 503)
                    profiles = list_profiles()
                    return self.html_response(pair_page(
                        '', token=new_pair_token(user, 'pair'),
                        create_token=new_pair_token(user, 'create'),
                        profiles=profiles, selected=profile['key'], owner=user,
                        web_link_token=new_pair_token(user, 'web-link'),
                        message='Profile created. Pair a device, then use the same profile for your Web session if it is yours.'))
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
        user = self.headers.get('X-Media-Ha-User-Id', '')
        scheme = self.headers.get('X-Forwarded-Proto', '')
        host = self.headers.get('X-Forwarded-Host', '')
        if (not user or len(user) > 128 or scheme not in ('http', 'https') or
                not host or '/' in host or '\r' in host or '\n' in host or
                self.headers.get('Origin', '') != f'{scheme}://{host}'):
            return self.respond(403)
        try:
            count = int(self.headers.get('Content-Length', '-1'))
            if (not 1 <= count <= 256 or
                    self.headers.get('Content-Type', '').split(';', 1)[0] != 'application/json'):
                return self.respond(400)
            incoming = json.loads(self.rfile.read(count))
            if not isinstance(incoming, dict) or set(incoming) != {'deviceId'}:
                return self.respond(400)
            data = new_web_session(user, incoming['deviceId'])
            body = json.dumps(data).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError, http.client.HTTPException):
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


def _operator_recovery_cli(argv):
    parser = argparse.ArgumentParser(
        description='Root-only, exact UID profile-create reconciliation; dry-run by default')
    parser.add_argument('--operation', required=True)
    parser.add_argument('--creator', required=True)
    parser.add_argument('--native-uid', required=True)
    parser.add_argument('--confirm-native-uid', required=True)
    parser.add_argument('--evidence', required=True,
                        help='Non-secret explanation of independently verified native creation provenance')
    parser.add_argument('--apply', action='store_true',
                        help='Explicitly bind UID into the existing pending creation intent')
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        raise ValueError('Operator profile recovery requires root')
    result = reconcile_profile_create(
        args.operation, args.creator, args.native_uid,
        confirmed_uid=args.confirm_native_uid, evidence=args.evidence,
        apply=args.apply)
    print(json.dumps({'status': 'bound' if args.apply else 'verified-only',
                      'operation': result['operation'],
                      'creator': result['created_by'],
                      'native_uid': result['id']}))


def _operator_retire_cli(argv):
    parser = argparse.ArgumentParser(
        description='Root-only no-effect retirement; independent proof required; dry-run default')
    parser.add_argument('--operation', required=True)
    parser.add_argument('--confirm-operation', required=True)
    parser.add_argument('--creator', required=True)
    parser.add_argument('--evidence', required=True,
                        help='Non-secret independent proof that native user creation did NOT complete and cannot complete late')
    parser.add_argument('--apply', action='store_true',
                        help='Audit and permanently tombstone a proven no-effect intent; releases reserved slot/name')
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        raise ValueError('Operator profile retirement requires root')
    result = retire_no_effect_profile_create(
        args.operation, args.creator, confirmed_operation=args.confirm_operation,
        evidence=args.evidence, apply=args.apply)
    print(json.dumps({'status': 'retired' if args.apply else 'verified-only',
                      'operation': result['operation'],
                      'creator': result['created_by']}))


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'retire-no-effect':
        _operator_retire_cli(sys.argv[2:])
    elif len(sys.argv) > 1:
        _operator_recovery_cli(sys.argv[1:])
    else:
        main()
