#!/usr/bin/env python3
"""Create a least-privilege Jellyfin profile used ONLY for native client pairing.

Root-owned, local, idempotent. Does not change other user accounts or reveal
Jellyfin credentials. Only used by experimental SSO provisioning.
"""
import http.client
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys

DATA = Path(os.environ.get('MEDIA_STACK_DATA_DIR', '/data'))
ID_FILE = DATA / 'internal/jellyfin.viewer-id'
ADMIN_PASSWORD = DATA / 'internal/jellyfin.admin-password'
VIEWER_NAME = 'Media Stack Viewer'
UUID = re.compile(r'^[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}$')
AUTH_HEADER = 'MediaBrowser Client="Media Stack", Device="Provisioning", DeviceId="media-stack-viewer", Version="1.0"'


class JellyfinError(RuntimeError):
    pass


def request(method, path, token=None, payload=None, expected=200):
    """Talk only to loopback; never expose returned credentials to logs."""
    # Jellyfin 12 disables the legacy X-Emby-Token header by default.
    # Use its supported MediaBrowser Authorization scheme for both calls.
    auth = AUTH_HEADER + (f', Token="{token}"' if token else '')
    headers = {'Authorization': auth, 'Accept': 'application/json'}
    body = None if payload is None else json.dumps(payload).encode('utf-8')
    if body is not None:
        headers['Content-Type'] = 'application/json'
    connection = http.client.HTTPConnection('127.0.0.1', 8096, timeout=12)
    try:
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        content = response.read(128 * 1024 + 1)
        if response.status != expected or len(content) > 128 * 1024:
            raise JellyfinError(f'Jellyfin {method} {path.split("?",1)[0]} failed ({response.status})')
        return json.loads(content) if content else None
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise JellyfinError('Jellyfin local API unavailable or malformed') from exc
    finally:
        connection.close()


def admin_token():
    password = ADMIN_PASSWORD.read_text(encoding='utf-8').rstrip('\n')
    if not 16 <= len(password) <= 512:
        raise JellyfinError('Jellyfin admin password missing or invalid')
    result = request('POST', '/Users/AuthenticateByName',
                     payload={'Username': 'admin', 'Pw': password})
    token = result.get('AccessToken')
    if not isinstance(token, str) or len(token) < 20:
        raise JellyfinError('Jellyfin admin token unavailable')
    return token


def viewer_id(path=None):
    if path is None:
        path = ID_FILE
    # A dangling symlink must not look like a missing identity, especially
    # before creating an account that cannot be safely adopted later.
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > 128):
            raise JellyfinError('Unsafe viewer identity file')
        value = os.read(fd, 129).decode('ascii').strip()
    finally:
        os.close(fd)
    if not UUID.fullmatch(value):
        raise JellyfinError('Invalid persisted viewer identity')
    return value


@contextlib.contextmanager
def viewer_lock():
    parent = os.open(ID_FILE.parent,
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        info = os.fstat(parent)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise JellyfinError('Unsafe viewer identity directory')
        fd = os.open('.jellyfin.viewer.lock',
                     os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o600, dir_fd=parent)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                    info.st_mode & 0o077 or info.st_nlink != 1):
                raise JellyfinError('Unsafe viewer identity lock')
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield parent
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
    finally:
        os.close(parent)


def _save_viewer(parent, uid):
    # Already serialized by viewer_lock. Rename an fsynced temporary file:
    # an interrupted first write must never produce a truncated identity.
    if viewer_id() is not None:
        raise JellyfinError('Viewer identity unexpectedly appeared')
    temp = '.jellyfin.viewer.' + secrets.token_hex(12) + '.tmp'
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                 0o600, dir_fd=parent)
    try:
        with os.fdopen(fd, 'w', encoding='ascii') as out:
            out.write(uid + '\n')
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, ID_FILE.name, src_dir_fd=parent, dst_dir_fd=parent)
        os.fsync(parent)
    finally:
        try:
            os.unlink(temp, dir_fd=parent)
        except FileNotFoundError:
            pass


def ensure_viewer():
    with viewer_lock() as parent:
        token = admin_token()
        existing_id = viewer_id()
        users = request('GET', '/Users', token=token)
        if not isinstance(users, list):
            raise JellyfinError('Unexpected user list')
        matching_name = [user for user in users if isinstance(user.get('Name'), str)
                         and user['Name'].casefold() == VIEWER_NAME.casefold()]
        if existing_id:
            matches = [user for user in users if user.get('Id', '').replace('-', '').lower() == existing_id.replace('-', '').lower()]
            if len(matches) != 1 or matches[0].get('Name') != VIEWER_NAME:
                raise JellyfinError('Managed viewer was renamed or deleted; refusing to change users')
            user = matches[0]
        else:
            if matching_name:
                raise JellyfinError('Viewer name already exists but was not provisioned by Media Stack')
            # A strong secret is used as a fallback for local Jellyfin APIs; it is
            # never displayed or persisted to the Dashboard. Native clients pair
            # through Quick Connect, not by typing this password.
            user = request('POST', '/Users/New', token=token,
                           payload={'Name': VIEWER_NAME, 'Password': secrets.token_urlsafe(36)})
        if not isinstance(user, dict) or not UUID.fullmatch(user.get('Id', '')):
            raise JellyfinError('Jellyfin did not supply a valid viewer ID')
        policy = user.get('Policy') or {}
        if policy.get('IsAdministrator') is not False or policy.get('IsDisabled') is not False:
            raise JellyfinError('New viewer lacks a confirmed non-administrator policy')
        if not existing_id:
            _save_viewer(parent, user['Id'])
        print('Jellyfin least-privilege viewer ready', flush=True)


if __name__ == '__main__':
    try:
        ensure_viewer()
    except (JellyfinError, OSError, ValueError) as exc:
        print(f'Jellyfin viewer setup: {type(exc).__name__}: {exc}', file=sys.stderr)
        sys.exit(1)
