"""Unwired server-rendered Who's watching? UI for ISSUE-171.

A future trusted ingress adapter MUST authenticate the HA subject, enforce
same-origin POST, validate a unique HttpOnly browser cookie and extract the
public route nonce and generation from the canonical request path. Never pass a form-supplied HA
subject or cookie handle to this controller. This is not a deployed route.
"""
from dataclasses import dataclass
from html import escape
import re

from browser_profile_session_candidate import PROFILE, SESSION, ProfileSessionDenied

INGRESS = re.compile(r'/api/hassio_ingress/[A-Za-z0-9_-]{1,256}')


@dataclass(frozen=True)
class Selection:
    # Server-side response instructions. Do not serialize to browser JSON.
    session_cookie: str
    generation: int
    route_nonce: str
    location: str


class ProfilePicker:
    def __init__(self, *, sessions, list_profiles, issue_open_csrf, consume_open_csrf):
        self.sessions = sessions
        self.list_profiles = list_profiles
        self.issue_open_csrf = issue_open_csrf
        self.consume_open_csrf = consume_open_csrf

    @staticmethod
    def _root(ingress):
        if not isinstance(ingress, str) or not INGRESS.fullmatch(ingress):
            raise ProfileSessionDenied('Invalid ingress')
        return ingress + '/jellyfin'

    def _owned(self, trusted_ha):
        if (not isinstance(trusted_ha, str) or not 1 <= len(trusted_ha) <= 128
                or any(ord(c) < 32 or ord(c) == 127 for c in trusted_ha)):
            raise ProfileSessionDenied('Invalid trusted HA subject')
        rows = self.list_profiles()
        if not isinstance(rows, list) or len(rows) > 16:
            raise ProfileSessionDenied('Invalid household profile inventory')
        result = {}
        for row in rows:
            if not isinstance(row, dict):
                raise ProfileSessionDenied('Invalid household profile')
            if row.get('created_by') != trusted_ha:
                continue
            key, name = row.get('key'), row.get('name')
            if (not isinstance(key, str) or not PROFILE.fullmatch(key)
                    or not isinstance(name, str) or not 1 <= len(name) <= 32
                    or any(ord(c) < 32 or ord(c) == 127 for c in name)
                    or key in result):
                raise ProfileSessionDenied('Invalid owned profile')
            result[key] = name
        return result

    @staticmethod
    def _csrf(value):
        if not isinstance(value, str) or not SESSION.fullmatch(value):
            raise ProfileSessionDenied('Invalid picker CSRF')
        return value

    def render(self, trusted_ha, ingress, *, handle=None, generation=None, route_nonce=None):
        root = self._root(ingress)
        owned = self._owned(trusted_ha)
        selected = None
        if handle is None and generation is None and route_nonce is None:
            csrf = self._csrf(self.issue_open_csrf(trusted_ha))
            action = root + '/profiles'
        elif handle is not None and type(generation) is int:
            context = self.sessions.picker_context(trusted_ha, handle, generation, route_nonce=route_nonce)
            selected = context['profile']
            if selected not in owned:
                raise ProfileSessionDenied('Selected profile no longer owned')
            csrf = self._csrf(context['csrf'])
            action = root + '/_profile_route/' + route_nonce + '/' + str(generation) + '/profiles'
        else:
            raise ProfileSessionDenied('Incomplete browser binding')
        cards = []
        for key, name in owned.items():
            current = ' <span>Current</span>' if key == selected else ''
            initial = escape(name[0].upper())
            cards.append(
                '<button type="submit" name="profile" value="' + escape(key, quote=True)
                + '"><span class="avatar" aria-hidden="true">' + initial
                + '</span><strong>' + escape(name) + '</strong>' + current + '</button>')
        empty = '<p>No profiles yet. Ask a household administrator to add one.</p>' if not cards else ''
        return ('''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>Who's watching?</title><style>
*{box-sizing:border-box}body{margin:0;background:#111;color:#f5f5f5;font:1rem system-ui,sans-serif}
main{min-height:100vh;display:grid;place-content:center;text-align:center;padding:2rem}
h1{font-size:clamp(1.8rem,5vw,3.5rem);margin:0 0 2rem}
.cards{display:flex;flex-wrap:wrap;justify-content:center;gap:1rem;max-width:60rem}
button{display:flex;flex-direction:column;align-items:center;gap:.6rem;background:#252525;
color:inherit;border:2px solid #555;border-radius:12px;padding:1rem;min-width:9rem;
max-width:15rem;font:inherit;cursor:pointer;overflow-wrap:anywhere}
button:focus-visible{outline:3px solid #83ceff;outline-offset:4px}
.avatar{display:grid;place-items:center;width:5rem;height:5rem;border-radius:14px;
background:#284d64;font-size:2rem}a{color:#a7d8ff}footer{margin-top:2rem}
</style></head><body><main><h1>Who's watching?</h1>'''
                + '<form method="post" action="' + escape(action, quote=True)
                + '" autocomplete="off"><input type="hidden" name="csrf" value="'
                + escape(csrf, quote=True) + '"><div class="cards">' + ''.join(cards)
                + '</div></form>' + empty
                + '<footer><a href="' + escape(root + '/pair', quote=True)
                + '">Profiles &amp; devices (administrator)</a></footer></main></body></html>')

    def select(self, trusted_ha, ingress, fields, *, same_origin, handle=None, generation=None, route_nonce=None):
        root = self._root(ingress)
        if same_origin is not True:
            raise ProfileSessionDenied('Picker requires same-origin POST')
        if not isinstance(fields, dict) or set(fields) != {'csrf', 'profile'}:
            raise ProfileSessionDenied('Unexpected picker fields')
        csrf = self._csrf(fields['csrf'])
        key = fields['profile']
        if not isinstance(key, str) or key not in self._owned(trusted_ha):
            raise ProfileSessionDenied('Profile not owned')
        if handle is None and generation is None and route_nonce is None:
            if self.consume_open_csrf(csrf, trusted_ha) is not True:
                raise ProfileSessionDenied('Invalid or used open CSRF')
            receipt = self.sessions.open(trusted_ha, key, device='ha-picker')
            handle = receipt['session']
        elif handle is not None and type(generation) is int:
            receipt = self.sessions.switch(trusted_ha, handle, generation, csrf, key, route_nonce=route_nonce)
        else:
            raise ProfileSessionDenied('Incomplete browser binding')
        gen = receipt['generation']
        # Native UID and bearer are deliberately absent. The adapter stores
        # the opaque handle in an ingress-path-scoped HttpOnly cookie and
        # MUST not use this experimental route until transport is accepted.
        nonce = receipt['route_nonce']
        return Selection(handle, gen, nonce, root + '/_profile_route/' + nonce + '/' + str(gen) + '/web/index.html')
