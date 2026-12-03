"""UNWIRED ISSUE-171 candidate: HA-trusted, per-browser Jellyfin profile sessions.

Not an endpoint, plugin or deployed proxy. All returned Jellyfin bearer tokens
must remain private to the nginx internal-auth broker. A real integration MUST
prove every Jellyfin Web/media/WebSocket path carries the requested route nonce AND generation
before this can replace the existing HA-subject-wide WEB_SESSIONS map.
"""
from dataclasses import dataclass
import re
import secrets
import threading
import time

SESSION = re.compile(r'^[A-Za-z0-9_-]{32,128}$')
ROUTE_NONCE = re.compile(r'^[0-9a-f]{32}$')
PROFILE = re.compile(r'^p-[0-9a-f]{24}$')
DEVICE = re.compile(r'^[A-Za-z0-9._:-]{8,100}$')
JELLYFIN_ID = re.compile(
    r'^(?:[a-fA-F0-9]{32}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})$')


class ProfileSessionDenied(ValueError):
    """No authenticated per-browser Jellyfin authority available."""


@dataclass
class _Browser:
    ha_id: str
    selected_key: str
    user_id: str
    name: str
    token: str
    device: str
    csrf: str
    generation: int
    route_nonce: str
    expires_at: float
    active: bool = True
    revision: int = 0  # External revocation and in-flight switch fencing.


class BrowserProfileSessions:
    """Fail-closed per-browser store, separate from durable HA default links.

    resolve(ha_id, profile_key) must independently check creator/delegation
    membership, Jellyfin disabled/admin policy and the exact managed name.
    issue(user_id, device) acquires a private nonadmin Jellyfin bearer.
    revoke(token, device) logs out ONLY that one token. Callers must never
    expose the returned backend bearer in browser-visible responses.
    """

    def __init__(self, *, resolve, issue, revoke, clock=time.monotonic,
                 ttl=3600, max_sessions=128):
        if (not callable(resolve) or not callable(issue) or
                not callable(revoke) or not callable(clock) or
                type(ttl) not in (int, float) or not 1 <= ttl <= 86400 or
                type(max_sessions) is not int or not 1 <= max_sessions <= 1024):
            raise ValueError('Invalid profile-session provider configuration')
        self._resolve = resolve
        self._issue = issue
        self._revoke = revoke
        self._clock = clock
        self._ttl = ttl
        self._max = max_sessions
        self._sessions = {}
        self._revoking = set()
        self._lock = threading.RLock()

    @staticmethod
    def _subject(value):
        if (not isinstance(value, str) or not 1 <= len(value) <= 128 or
                any(ord(c) < 32 or ord(c) == 127 for c in value)):
            raise ProfileSessionDenied('Invalid trusted HA identity')
        return value

    @staticmethod
    def _profile(value):
        if not isinstance(value, str) or not PROFILE.fullmatch(value):
            raise ProfileSessionDenied('Invalid managed profile key')
        return value

    @staticmethod
    def _identity(value):
        if (not isinstance(value, tuple) or len(value) != 2 or
                not isinstance(value[0], str) or
                not JELLYFIN_ID.fullmatch(value[0]) or
                not isinstance(value[1], str) or
                not value[1].startswith('Media Stack - ') or
                len(value[1]) > 96):
            raise ProfileSessionDenied('Unexpected managed Jellyfin identity')
        return value

    @staticmethod
    def _secret():
        return secrets.token_urlsafe(32)

    def _resolve_owned(self, ha_id, key):
        if (ha_id, key) in self._revoking:
            raise ProfileSessionDenied('Profile revocation in progress')
        return self._identity(self._resolve(ha_id, key))

    def _issue_private(self, user_id, device):
        result = self._issue(user_id, device)
        if (not isinstance(result, dict) or
                not isinstance(result.get('token'), str) or
                len(result['token']) < 20):
            raise ProfileSessionDenied('Missing private Jellyfin bearer')
        if (not isinstance(result.get('user_id'), str) or
                result['user_id'].replace('-', '').lower() !=
                user_id.replace('-', '').lower()):
            # A returned token for the wrong user must not remain live.
            self._revoke(result['token'], device)
            raise ProfileSessionDenied('Native Jellyfin issued wrong browser identity')
        return result['token']

    def _get(self, ha_id, handle, generation, *, route_nonce=None, csrf=None):
        self._subject(ha_id)
        if (not isinstance(handle, str) or not SESSION.fullmatch(handle) or
                type(generation) is not int or generation <= 0 or
                not isinstance(route_nonce, str) or not ROUTE_NONCE.fullmatch(route_nonce)):
            raise ProfileSessionDenied('Missing opaque browser route or generation')
        session = self._sessions.get(handle)
        if (not session or session.ha_id != ha_id or not session.active or
                session.generation != generation or
                not secrets.compare_digest(session.route_nonce, route_nonce)):
            raise ProfileSessionDenied('Stale or foreign browser session')
        if session.expires_at <= self._clock():
            session.active = False
            session.revision += 1
            # Unlink before external native logout: a synchronous callback
            # may open another browser and reenter _prune under the RLock.
            # Leaving this expired entry visible double-revokes it.
            if self._sessions.get(handle) is session:
                del self._sessions[handle]
            try:
                self._revoke(session.token, session.device)
            except Exception:
                pass  # Broker remains denied, even if Jellyfin is down.
            raise ProfileSessionDenied('Expired browser session')
        if csrf is not None and (not isinstance(csrf, str) or
                                 not SESSION.fullmatch(csrf) or
                                 not secrets.compare_digest(session.csrf, csrf)):
            raise ProfileSessionDenied('Invalid profile-switch CSRF')
        return session

    def _prune(self):
        """Bound the registry and revoke private tokens on expired/closed views.

        Must run with the registry lock. Failed native logout never
        authorizes access through this broker again.
        """
        now = self._clock()
        for handle, entry in list(self._sessions.items()):
            if entry.active and entry.expires_at > now:
                continue
            # Unlink before invoking the external logout callback: it may
            # synchronously reenter open()/_prune() under our RLock.
            # Removing afterwards double-revokes and raises KeyError.
            if self._sessions.get(handle) is not entry:
                continue
            del self._sessions[handle]
            entry.active = False
            entry.revision += 1
            try:
                self._revoke(entry.token, entry.device)
            except Exception:
                pass

    def open(self, trusted_ha, profile_key, *, device):
        self._subject(trusted_ha)
        self._profile(profile_key)
        if not isinstance(device, str) or not DEVICE.fullmatch(device):
            raise ProfileSessionDenied('Invalid browser device')
        with self._lock:
            self._prune()
            if len(self._sessions) >= self._max:
                raise ProfileSessionDenied('Maximum active browser bindings reached')
            # The browser-provided label is NEVER the Jellyfin authority
            # or native session key; every broker session gets a distinct
            # cryptographically generated Jellyfin device identifier.
            handle = self._secret()
            while handle in self._sessions:
                handle = self._secret()
            native_device = 'ha-browser-' + secrets.token_hex(16)
            # Public routing identifier is independent of the HttpOnly secret.
            route_nonce = secrets.token_hex(16)
            uid, name = self._resolve_owned(trusted_ha, profile_key)
            token = self._issue_private(uid, native_device)
            try:
                # A user can be disabled while Quick Connect issues a token.
                if self._resolve_owned(trusted_ha, profile_key) != (uid, name):
                    raise ProfileSessionDenied('Profile membership changed during login')
                # The issue/resolve callbacks may reenter open() under RLock
                # and consume the capacity inspected before remote issuance.
                # Never insert a second live browser above the configured cap.
                self._prune()
                if len(self._sessions) >= self._max:
                    raise ProfileSessionDenied('Maximum active browser bindings reached')
            except Exception:
                self._revoke(token, native_device)
                raise
            csrf = self._secret()
            self._sessions[handle] = _Browser(
                ha_id=trusted_ha, selected_key=profile_key, user_id=uid,
                name=name, token=token, device=native_device, csrf=csrf,
                generation=1, route_nonce=route_nonce, expires_at=self._clock() + self._ttl)
            return {'session': handle, 'generation': 1, 'csrf': csrf,
                    'user_id': uid, 'route_nonce': route_nonce}

    def picker_context(self, trusted_ha, handle, generation, *, route_nonce=None):
        """Browser-safe form context, not authority to access native media."""
        with self._lock:
            entry = self._get(trusted_ha, handle, generation, route_nonce=route_nonce)
            return {'profile': entry.selected_key, 'csrf': entry.csrf}

    def authorize(self, trusted_ha, handle, generation, *, assert_uri, route_nonce=None):
        """Broker-only; NEVER return the private bearer to a browser.

        This postflight proof is limited to in-process authorization. A
        real reverse proxy MUST separately fence forwarding/in-flight
        streams and sockets across profile switches. Merely returning
        a bearer under RLock does not keep it valid after lock release.
        """
        with self._lock:
            entry = self._get(trusted_ha, handle, generation, route_nonce=route_nonce)
            # Capture immutable authorization context BEFORE invoking any
            # callback. RLock is reentrant: a callback can switch this same
            # mutable entry and otherwise accidentally return a new user's
            # bearer to an old-generation request.
            original = (entry.selected_key, entry.user_id, entry.name,
                        entry.token, entry.generation, entry.device,
                        entry.revision)
            try:
                if self._resolve_owned(trusted_ha, original[0]) != (
                        original[1], original[2]):
                    raise ProfileSessionDenied('Managed profile changed')
                # The normal URI guard raises on denial and returns None.
                # Also refuse explicit False to prevent miswired callers
                # from authorizing a rejected request.
                if assert_uri(original[1]) is False:
                    raise ProfileSessionDenied('Jellyfin URI guard denied request')
                # Postflight generation/expiry check is mandatory: callbacks
                # can advance time or reentrantly mutate this session while
                # the (process-local) RLock remains held.
                current = self._get(trusted_ha, handle, generation, route_nonce=route_nonce)
                if (current is not entry or
                        (current.selected_key, current.user_id, current.name,
                         current.token, current.generation, current.device,
                         current.revision) != original):
                    raise ProfileSessionDenied('Browser authority changed during authorization')
            except Exception:
                # Fail closed even on reentrant switches or callback failures.
                # A previously-expired _get may already have revoked token.
                if entry.active:
                    entry.active = False
                    try:
                        self._revoke(entry.token, entry.device)
                    except Exception:
                        pass  # Backend failure must never restore broker access.
                raise
            return original[3]

    def switch(self, trusted_ha, handle, generation, csrf, profile_key, *, route_nonce=None):
        """Switch only THIS browser; revoke its old Jellyfin token first.

        During remote logout/login work, this store's lock serializes all
        requests and prevents a concurrent old-generation authorization.
        """
        self._profile(profile_key)
        if not isinstance(csrf, str) or not SESSION.fullmatch(csrf):
            raise ProfileSessionDenied('Missing valid profile-switch CSRF')
        with self._lock:
            old = self._get(trusted_ha, handle, generation, route_nonce=route_nonce, csrf=csrf)
            revision = old.revision
            original = (old.selected_key, old.user_id, old.name,
                        old.token, old.device, old.generation)
            new_uid, new_name = self._resolve_owned(trusted_ha, profile_key)
            # External policy callbacks can synchronously revoke/expire
            # this session despite the RLock: never resurrect a profile
            # revoked while target membership was being looked up.
            if (self._get(trusted_ha, handle, generation, route_nonce=route_nonce) is not old or
                    old.revision != revision or
                    (old.selected_key, old.user_id, old.name,
                     old.token, old.device, old.generation) != original):
                raise ProfileSessionDenied('Browser changed during switch preflight')
            old.active = False  # All backend failures must remain denied.
            old.revision += 1
            transition_revision = old.revision
            self._revoke(old.token, old.device)
            token = self._issue_private(new_uid, old.device)
            try:
                if self._resolve_owned(trusted_ha, profile_key) != (
                        new_uid, new_name):
                    raise ProfileSessionDenied('Profile changed during switch')
                # The second membership or token callback may have revoked
                # the old profile or allowed its TTL to expire. The
                # incrementing revision detects revocation even though the
                # session is intentionally inactive during the switch.
                if (self._sessions.get(handle) is not old or
                        old.revision != transition_revision or
                        old.expires_at <= self._clock() or old.active or
                        (old.selected_key, old.user_id, old.name,
                         old.token, old.device, old.generation) != original):
                    raise ProfileSessionDenied('Browser revoked or expired during switch')
            except Exception:
                self._revoke(token, old.device)
                raise
            old.selected_key = profile_key
            old.user_id = new_uid
            old.name = new_name
            old.token = token
            old.csrf = self._secret()
            old.generation += 1
            old.expires_at = self._clock() + self._ttl
            old.active = True
            return {'generation': old.generation, 'csrf': old.csrf,
                    'user_id': new_uid, 'route_nonce': old.route_nonce}

    def close(self, trusted_ha, handle, generation, csrf, *, route_nonce=None):
        if not isinstance(csrf, str) or not SESSION.fullmatch(csrf):
            raise ProfileSessionDenied('Missing valid logout CSRF')
        with self._lock:
            entry = self._get(trusted_ha, handle, generation, route_nonce=route_nonce, csrf=csrf)
            # Logout callback may synchronously call open() / _prune().
            # Remove authority before invoking remote code.
            del self._sessions[handle]
            entry.active = False
            entry.revision += 1
            self._revoke(entry.token, entry.device)

    def revoke_profile(self, trusted_ha, profile_key):
        """Fail close current broker authority after account removal/drift."""
        self._subject(trusted_ha)
        self._profile(profile_key)
        with self._lock:
            scope = (trusted_ha, profile_key)
            # Reentrant revocation is already invalidating this profile.
            if scope in self._revoking:
                return
            self._revoking.add(scope)
            try:
                # Remove ALL matching browser authorities before invoking
                # any remote native logout callback. Otherwise a callback
                # can still authorize another matching browser.
                targets = []
                for handle, entry in list(self._sessions.items()):
                    if (entry.ha_id == trusted_ha and
                            entry.selected_key == profile_key and
                            self._sessions.get(handle) is entry):
                        del self._sessions[handle]
                        entry.active = False
                        entry.revision += 1
                        targets.append(entry)
                failure = None
                for entry in targets:
                    try:
                        self._revoke(entry.token, entry.device)
                    except Exception as error:
                        failure = error
                if failure is not None:
                    raise failure
            finally:
                self._revoking.discard(scope)

    def session_count(self):
        with self._lock:
            now = self._clock()
            return sum(s.active and s.expires_at > now
                       for s in self._sessions.values())
