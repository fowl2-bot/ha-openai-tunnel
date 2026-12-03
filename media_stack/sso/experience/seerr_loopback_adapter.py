"""UNWIRED Seerr 3.5 Quick Connect HTTP adapter for local isolated acceptance.

Only loopback is permitted. No HTTP redirect, proxy, remote DNS, browser
request, Jellyfin credentials or production ingress calls are possible here.
The Seerr browser nginx config still unconditionally returns HTTP 503.
"""
import http.client
import json
import re
from urllib.parse import unquote

from je_seerr import ExperienceError
from seerr_quickconnect_contract import COOKIE, SECRET

API_KEY = re.compile(r'^[A-Za-z0-9+/]{24,256}={0,2}$')
ADMIN_READ = frozenset(('/settings/main', '/settings/network', '/user?take=1000'))
PUBLIC_CSRF = '/settings/public'
CSRF_VALUE = re.compile(r'[A-Za-z0-9%_.~-]{8,512}')
QUICK = '/auth/jellyfin/quickconnect/'
PATH_INITIATE = QUICK + 'initiate'
PATH_AUTHENTICATE = QUICK + 'authenticate'
PATH_ME = '/auth/me'
PATH_LOGOUT = '/auth/logout'


class LoopbackSeerr:
    """Seerr-only HTTP boundary: narrow paths, caller role and response shape."""
    def __init__(self, port, api_key, *, timeout=5):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ExperienceError('Invalid private Seerr loopback port')
        if not isinstance(api_key, str) or not API_KEY.fullmatch(api_key):
            raise ExperienceError('Invalid private Seerr API key')
        if type(timeout) not in (float, int) or not 0 < timeout <= 15:
            raise ExperienceError('Invalid private Seerr request timeout')
        self.port, self.key, self.timeout = port, api_key, timeout

    def _read(self, method, path, *, payload=None, actor=None, cookie=None,
              expected_status=200):
        if path not in ADMIN_READ | {PATH_INITIATE, PATH_AUTHENTICATE,
                                     PATH_ME, PATH_LOGOUT, PUBLIC_CSRF}:
            raise ExperienceError('Unexpected Seerr API endpoint')
        if ((path in ADMIN_READ) != (actor == 'admin') or
                ((path in {PATH_ME, PATH_LOGOUT}) != (cookie is not None)) or
                (path not in ADMIN_READ and actor == 'admin')):
            raise ExperienceError('Invalid Seerr API actor')
        if method not in ('GET', 'POST') or (path in ADMIN_READ | {PATH_ME, PUBLIC_CSRF}) != (method == 'GET'):
            raise ExperienceError('Unexpected Seerr API method')
        if expected_status != 200 and not (
                expected_status == 403 and method == 'GET' and
                path == PATH_ME and actor is None and cookie is not None):
            raise ExperienceError('Unexpected Seerr API status expectation')
        headers = {'Accept': 'application/json'}
        if actor == 'admin':
            headers['X-Api-Key'] = self.key
        if cookie is not None:
            if not isinstance(cookie, str) or not COOKIE.fullmatch(cookie):
                raise ExperienceError('Unverified Seerr cookie')
            headers['Cookie'] = cookie
        body = None
        if method == 'POST':
            # Native middleware is initialized at process startup; the
            # configured setting alone is not proof of enforcement.
            # Fetch a native pair for each mutation, never an admin pair.
            secret, token = self._csrf_pair(cookie)
            headers['Cookie'] = (cookie + '; ' if cookie else '') + '_csrf=' + secret
            headers['X-XSRF-TOKEN'] = token
            if not isinstance(payload, dict):
                raise ExperienceError('Invalid Seerr request body')
            body = json.dumps(payload, separators=(',', ':')).encode('ascii')
            headers['Content-Type'] = 'application/json'
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=self.timeout)
        try:
            conn.request(method, '/api/v1' + path, body=body, headers=headers)
            reply = conn.getresponse()
            status, reply_headers = reply.status, reply.getheaders()
            data = reply.read(131073)
        except (OSError, http.client.HTTPException):
            raise ExperienceError('Private Seerr API unavailable') from None
        finally:
            conn.close()
        if status != expected_status or len(data) > 131072:
            raise ExperienceError('Unexpected Seerr API status or size')
        try:
            parsed = json.loads(data)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ExperienceError('Invalid private Seerr JSON response') from None
        if not isinstance(parsed, dict):
            raise ExperienceError('Unexpected Seerr JSON payload')
        return parsed, reply_headers

    def _csrf_pair(self, cookie):
        settings, _ = self._read('GET', '/settings/network', actor='admin')
        if settings.get('csrfProtection') is not True:
            raise ExperienceError('Native Seerr CSRF protection unconfirmed')
        _, headers = self._read('GET', PATH_ME if cookie else PUBLIC_CSRF,
                                cookie=cookie)
        values = {}
        for name, raw in headers:
            if name.lower() != 'set-cookie':
                continue
            label, sep, value = raw.split(';', 1)[0].partition('=')
            canonical = label.strip().lower()
            if canonical not in ('_csrf', 'xsrf-token'):
                continue
            expected = 'XSRF-TOKEN' if canonical == 'xsrf-token' else '_csrf'
            if not sep or label != expected or label in values:
                raise ExperienceError('Ambiguous native Seerr CSRF cookie')
            values[label] = value
        if set(values) != {'_csrf', 'XSRF-TOKEN'}:
            raise ExperienceError('Missing native Seerr CSRF pair')
        secret, token = values['_csrf'], unquote(values['XSRF-TOKEN'])
        if not CSRF_VALUE.fullmatch(secret) or not CSRF_VALUE.fullmatch(token):
            raise ExperienceError('Malformed native Seerr CSRF pair')
        return secret, token

    def call(self, method, path, data=None):
        if method != 'GET' or data is not None or path not in ADMIN_READ:
            raise ExperienceError('Seerr adapter is read-only for admin API')
        return self._read('GET', path, actor='admin')[0]

    def settings(self):
        return self.call('GET', '/settings/main')

    def initiate(self):
        return self._read('POST', PATH_INITIATE, payload={})[0]

    def authenticate(self, secret):
        if not isinstance(secret, str) or not SECRET.fullmatch(secret):
            raise ExperienceError('Invalid Quick Connect secret')
        user, headers = self._read('POST', PATH_AUTHENTICATE, payload={'secret': secret})
        cookies = [value.split(';', 1)[0].strip()
                   for key, value in headers if key.lower() == 'set-cookie' and
                   value.strip().startswith('connect.sid=')]
        if len(cookies) != 1 or not COOKIE.fullmatch(cookies[0]):
            raise ExperienceError('Missing or ambiguous Seerr session cookie')
        return user, cookies[0]

    def whoami(self, cookie):
        return self._read('GET', PATH_ME, cookie=cookie)[0]

    def logout(self, cookie):
        response, _ = self._read('POST', PATH_LOGOUT, payload={}, cookie=cookie)
        if response.get('status') != 'ok':
            return False
        # Native Seerr 3.5.2 auth middleware returns 403 for an
        # unauthenticated /auth/me. A transport error, other status,
        # or a still-authenticated 200 must not count as revocation.
        self._read('GET', PATH_ME, cookie=cookie, expected_status=403)
        return True
