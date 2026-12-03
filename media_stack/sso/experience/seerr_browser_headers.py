"""UNWIRED ISSUE-14 native Seerr browser authentication header contract.

The HTTP adapter must supply the trusted HA subject, configured external
origin, native CSRF-enabled setting and *raw* duplicate-preserving headers.
Returns server-only upstream authentication headers, never a browser response.
The native Seerr CSRF middleware, not this module, verifies token/secret
cryptography. No request forwarding or production route is implemented here.
"""
import re
from urllib.parse import urlsplit

from je_seerr import ExperienceError
from seerr_per_request_contract import authorize_household_request
from seerr_quickconnect_contract import COOKIE

_HEADER = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]{1,128}")
_CSRF = re.compile(r'[A-Za-z0-9%_.~-]{8,512}')
_SAFE = {'GET', 'HEAD'}
_MUTATING = {'POST', 'PUT', 'PATCH', 'DELETE'}
_PROTECTED = {'connect.sid', '_csrf', 'xsrf-token'}


def _origin(value):
    # Configured by the trusted adapter, never derived from browser Host,
    # Origin, X-Forwarded-Host or X-Forwarded-Proto.
    if (not isinstance(value, str) or not value or len(value) > 512
            or any(ord(c) <= 32 or ord(c) >= 127 for c in value)):
        raise ExperienceError('Invalid configured Seerr browser origin')
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.path or parsed.query or parsed.fragment
                or value != parsed.scheme + '://' + parsed.netloc
                or parsed.port == 0):
            raise ValueError
    except ValueError:
        raise ExperienceError('Invalid configured Seerr browser origin') from None
    return value


def _auth_fields(headers):
    if not isinstance(headers, (list, tuple)) or len(headers) > 128:
        raise ExperienceError('Raw Seerr browser headers required')
    picked = {}
    size = 0
    for field in headers:
        if not isinstance(field, (tuple, list)) or len(field) != 2:
            raise ExperienceError('Invalid Seerr browser header')
        key, value = field
        if (not isinstance(key, str) or not _HEADER.fullmatch(key)
                or not isinstance(value, str) or len(value) > 8192
                or any(ord(c) < 32 or ord(c) >= 127 for c in value)):
            raise ExperienceError('Invalid Seerr browser header')
        size += len(key) + len(value)
        if size > 32768:
            raise ExperienceError('Seerr browser headers exceed bound')
        key = key.lower()
        if key not in ('cookie', 'origin', 'x-xsrf-token'):
            continue
        if key in picked:
            raise ExperienceError('Ambiguous Seerr browser authentication header')
        picked[key] = value
    return picked


def _cookies(raw):
    if not raw or '\\' in raw or ',' in raw:
        raise ExperienceError('Missing or ambiguous Seerr cookies')
    picked = {}
    for part in raw.split(';'):
        key, sep, value = part.strip().partition('=')
        canonical = key.strip().lower()
        if canonical not in _PROTECTED:
            continue
        expected = 'XSRF-TOKEN' if canonical == 'xsrf-token' else canonical
        if not sep or key != expected or canonical in picked:
            raise ExperienceError('Ambiguous Seerr authentication cookie')
        picked[canonical] = value
    sid = 'connect.sid=' + picked.get('connect.sid', '')
    secret = picked.get('_csrf')
    browser_token = picked.get('xsrf-token')
    if (not COOKIE.fullmatch(sid)
            or (secret is not None and not _CSRF.fullmatch(secret))
            or (browser_token is not None and not _CSRF.fullmatch(browser_token))):
        raise ExperienceError('Malformed Seerr browser cookie')
    return sid, secret


def authorize_browser_headers(ha_id, method, raw_headers, *, expected_origin,
                              csrf_enabled, resolve_ha, jellyfin, sessions, whoami):
    """Check browser shape and existing principal before constructing headers.

    Native CSRF must be confirmed enabled by trusted configuration. Mutations
    additionally require an exact same-origin header and a native secret/token
    pair; never substitute a broker-issued admin token or CSRF pair. A complete
    pair is not user-bound; the independent session guard binds the user.
    """
    if csrf_enabled is not True:
        raise ExperienceError('Native Seerr CSRF protection unconfirmed')
    if not isinstance(method, str) or method not in _SAFE | _MUTATING:
        raise ExperienceError('Unsupported Seerr browser method')
    expected_origin = _origin(expected_origin)
    fields = _auth_fields(raw_headers)
    origin = fields.get('origin')
    if ((origin is not None and origin != expected_origin)
            or (method in _MUTATING and origin != expected_origin)):
        raise ExperienceError('Seerr browser origin rejected')
    sid, secret = _cookies(fields.get('cookie'))
    token = fields.get('x-xsrf-token')
    if method in _MUTATING and (secret is None or token is None
                                or not _CSRF.fullmatch(token)):
        raise ExperienceError('Missing or malformed native Seerr CSRF pair')

    # Never forward any browser auth header, HA cookie or unrelated cookie.
    verified = authorize_household_request(
        ha_id, sid, resolve_ha=resolve_ha, jellyfin=jellyfin,
        sessions=sessions, whoami=whoami)
    if verified != sid:
        raise ExperienceError('Unexpected Seerr session authorization result')
    result = {'Cookie': verified}
    if secret is not None:
        result['Cookie'] += '; _csrf=' + secret
    if method in _MUTATING:
        result['X-XSRF-TOKEN'] = token
    return result
