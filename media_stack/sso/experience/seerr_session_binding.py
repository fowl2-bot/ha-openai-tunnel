"""UNWIRED candidate: bind Seerr cookie to current HA identity per request.

A Seerr login cookie by itself is not an HA authorization. Browser cookies
survive HA account switches and could otherwise impersonate the previous
household member. The protected nginx auth_request must refuse unrelated,
expired, revoked, elevated or stale sessions, and forward ONLY the verified
cookie to Seerr. This module is tested offline; production ingress currently
returns 503 on all Seerr browser routes until native tests and review.
"""
import hashlib
import hmac
import secrets
import threading
import time

from je_seerr import ExperienceError
from profile_seerr import normalized_id
from seerr_quickconnect_contract import COOKIE, _verified_seerr_user


def one_sid_cookie(header):
    if not isinstance(header, str) or not header or len(header) > 8192 or any(
            ord(c) < 32 or ord(c) == 127 or c == '\\' for c in header):
        raise ExperienceError('Missing or unsafe Seerr browser cookie')
    cookies = [part.strip() for part in header.split(';')]
    matches = [part for part in cookies if part.startswith('connect.sid=')]
    if len(matches) != 1 or not COOKIE.fullmatch(matches[0]):
        raise ExperienceError('Ambiguous or missing Seerr session cookie')
    # A browser can supply arbitrary other cookies; never forward them.
    return matches[0]


class SeerrSessionBindings:
    def __init__(self, ttl=1800):
        if type(ttl) is not int or not 1 <= ttl <= 3600:
            raise ValueError('Invalid Seerr session lifetime')
        self._ttl = ttl
        self._secret = secrets.token_bytes(32)
        self._lock = threading.RLock()
        self._sessions = {}

    def _digest(self, cookie):
        return hmac.new(self._secret, cookie.encode('ascii'), hashlib.sha256).digest()

    def install(self, verified):
        if not isinstance(verified, dict):
            raise ExperienceError('Unverified Seerr session mapping')
        ha_id = verified.get('ha_id')
        uid = normalized_id(verified.get('jellyfin_user_id'))
        seerr_id = verified.get('seerr_user_id')
        cookie = verified.get('cookie')
        if (not isinstance(ha_id, str) or not 1 <= len(ha_id) <= 128 or
                any(ord(c) < 32 or ord(c) == 127 for c in ha_id) or
                type(seerr_id) is not int or seerr_id <= 0 or
                not isinstance(cookie, str) or not COOKIE.fullmatch(cookie)):
            raise ExperienceError('Invalid Seerr/HA session binding')
        digest = self._digest(cookie)
        with self._lock:
            now = time.monotonic()
            # A Seerr principal/cookie must NEVER be associated with two HA
            # identities, even if both have distinct Seerr session cookies.
            # This protects against reintroducing the shared-admin bridge.
            for owner, (existing, linked_uid, linked_sid, expiry) in self._sessions.items():
                if expiry <= now:
                    continue
                if owner != ha_id and (hmac.compare_digest(digest, existing) or
                                       linked_sid == seerr_id or linked_uid == uid):
                    raise ExperienceError('Seerr principal already bound to another HA user')
                if owner == ha_id and (linked_sid != seerr_id or linked_uid != uid):
                    raise ExperienceError('Seerr account switch requires explicit revocation')
            self._sessions[ha_id] = (digest, uid, seerr_id, now + self._ttl)

    def revoke(self, ha_id):
        with self._lock:
            self._sessions.pop(ha_id, None)

    def _revoke_if_current(self, ha_id, session):
        # An in-flight failed whoami/owner check for an OLD cookie must not
        # delete a NEW verified session installed during that network call.
        # Compare TUPLE OBJECT identity, not value equality: a same-cookie
        # reinstall in the same monotonic tick has identical tuple fields.
        with self._lock:
            if self._sessions.get(ha_id) is session:
                self._sessions.pop(ha_id, None)

    def authorize(self, ha_id, browser_cookie, *, resolve_ha, whoami):
        """Return only the trusted Seerr cookie, never browser-supplied headers."""
        cookie = one_sid_cookie(browser_cookie)
        with self._lock:
            session = self._sessions.get(ha_id)
            now = time.monotonic()
            if not session or now >= session[3] or not hmac.compare_digest(
                    self._digest(cookie), session[0]):
                raise ExperienceError('No current Seerr session for this HA user')
            _, uid, sid, _ = session
        identity = resolve_ha(ha_id)
        if (not isinstance(identity, dict) or identity.get('ha_id') != ha_id or
                normalized_id(identity.get('id')) != uid):
            self._revoke_if_current(ha_id, session)
            raise ExperienceError('Seerr session HA/Jellyfin link changed')
        # Real Seerr session must still belong to the same least-privileged
        # account; a rights elevation, logout or back-end session change fails.
        try:
            _verified_seerr_user(whoami(cookie), uid=uid, seerr_id=sid)
        except (ExperienceError, KeyError, TypeError, ValueError):
            self._revoke_if_current(ha_id, session)
            raise ExperienceError('Seerr session principal or rights revoked') from None
        with self._lock:
            # Same-cookie reinstall in the same tick is a NEW installation
            # even when all tuple fields (including expiry) are identical.
            if self._sessions.get(ha_id) is not session:
                raise ExperienceError('Seerr session changed during authorisation')
            # Back-end whoami and HA owner callbacks may take the session
            # across its TTL. Never authorize based solely on entry-time TTL.
            if time.monotonic() >= session[3]:
                self._sessions.pop(ha_id, None)
                raise ExperienceError('Seerr session expired during authorisation')
        return cookie
