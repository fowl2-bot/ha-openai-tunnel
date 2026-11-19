#!/usr/bin/env python3
"""Read Seerr's global key through its documented admin settings API.

Root-only, one-shot internal provisioning following Seerr initialization.
The returned key is *never* passed to a browser, URL, log, Jellyfin Web
plugin, or another service without an explicit future permission review.
"""
import http.client
import json
import os
from pathlib import Path
import re
import stat
import sys

DATA = Path(os.environ.get('MEDIA_STACK_DATA_DIR', '/data'))
PORT = int(os.environ.get('MEDIA_STACK_SEERR_INTERNAL_PORT', '5056'))


class SeerrKeyError(RuntimeError):
    pass


def guarded_file(path):
    if path.is_symlink() or not path.is_file():
        raise SeerrKeyError('Credential path missing or unsafe')
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise SeerrKeyError('Credential is not root-private')
    return path.read_text(encoding='utf-8').rstrip('\n')


def fetch_key(password: str, port: int = PORT):
    if len(password) < 16:
        raise SeerrKeyError('Missing Jellyfin admin credential')
    body = json.dumps({'username': 'admin', 'password': password}).encode()
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=12)
    try:
        conn.request('POST', '/api/v1/auth/jellyfin', body,
                     {'Content-Type': 'application/json'})
        result = conn.getresponse()
        cookie = next((value.split(';', 1)[0] for key, value in result.getheaders()
                       if key.lower() == 'set-cookie' and value.startswith('connect.sid=')), None)
        result.read(128 * 1024)
        if result.status != 200 or cookie is None or len(cookie) > 4096 or any(c in cookie for c in '\r\n'):
            raise SeerrKeyError('Seerr administrator authentication unavailable')
        conn.request('GET', '/api/v1/settings/main', headers={'Cookie': cookie})
        result = conn.getresponse()
        if result.status != 200:
            raise SeerrKeyError(f'Seerr settings returned HTTP {result.status}')
        payload = json.loads(result.read(128 * 1024))
        key = payload.get('apiKey')
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9+/]{24,256}={0,2}', key):
            raise SeerrKeyError('Seerr settings returned an invalid API key')
        return key
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise SeerrKeyError('Seerr settings API connection failed') from exc
    finally:
        conn.close()


def store_key(value, path):
    parent = path.parent
    if parent.is_symlink() or not parent.is_dir():
        raise SeerrKeyError('Unsafe root credential directory')
    if stat.S_IMODE(parent.stat().st_mode) & 0o077:
        raise SeerrKeyError('Secret directory must be root-only')
    if path.is_symlink():
        raise SeerrKeyError('Unsafe Seerr API key symlink')
    if path.exists():
        if guarded_file(path) != value:
            raise SeerrKeyError('Seerr global API key changed; explicit rotation required')
        return 'preserved'
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, 'O_NOFOLLOW'):
        flags |= os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags, 0o600), 'w', encoding='utf-8') as out:
        out.write(value + '\n')
    return 'initialized'


def main():
    try:
        if os.geteuid() != 0:
            raise SeerrKeyError('Root privileges required for server-only secret broker')
        password = guarded_file(DATA / 'internal/jellyfin.admin-password')
        key = fetch_key(password)
        result = store_key(key, DATA / 'internal/seerr.key')
        print('Seerr global API key ' + result + ' in root-private storage')
    except SeerrKeyError as exc:
        # No response bodies, cookie, password or key are logged.
        print(f'Seerr API key provision failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
