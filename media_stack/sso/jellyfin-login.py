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
import json
import os
from pathlib import Path
import re
import secrets
import socketserver
import threading
import time
from urllib.parse import parse_qs, quote, urlsplit

DATA = Path(os.environ.get('MEDIA_STACK_DATA_DIR', '/data'))
PASSWORD = DATA / 'internal/jellyfin.admin-password'
VIEWER_ID = DATA / 'internal/jellyfin.viewer-id'
SOCKET_PATH = Path('/run/media-stack-jellyfin-login.sock')
INGRESS = re.compile(r'^/api/hassio_ingress/[a-zA-Z0-9_-]{1,128}$')
DEVICE = re.compile(r'^[a-zA-Z0-9._:-]{8,100}$')
PAIR_CODE = re.compile(r'^[1-9][0-9]{5}$')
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


def pair_page(prefix, token=None, message=None, success=False):
    # No browser credential or admin token ever enters the generated HTML.
    heading = 'Device linked' if success else 'Connect a phone or TV'
    form = '' if token is None else f"""
    <form method="post" action="pair" autocomplete="off">
      <input type="hidden" name="csrf" value="{html.escape(token, quote=True)}">
      <label for="code">Six-digit Quick Connect code</label>
      <input id="code" name="code" type="text" inputmode="numeric"
             pattern="[1-9][0-9]{{5}}" maxlength="6" required autofocus>
      <button type="submit">Connect device</button>
    </form>"""
    feedback = f'<p role="status">{html.escape(message)}</p>' if message else ''
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Jellyfin device pairing</title><style>
    body{{max-width:40rem;margin:2rem auto;padding:1rem;background:#121923;
        color:#e9f0f7;font:16px system-ui,sans-serif;line-height:1.6}}
    input,button{{font:inherit;padding:.65rem;margin:.5rem 0}}
    input{{width:12rem;max-width:90%;display:block}}
    button{{display:block;background:#5d8dd4;border:0;border-radius:.4rem;color:#fff}}
    a{{color:#a9d1ff}}
    </style></head><body><h1>{heading}</h1>
    <p>Open Jellyfin on the device and select <b>Quick Connect</b>.
    Enter its code here to sign in as <b>Media Stack Viewer</b>
    (a non-admin Jellyfin profile).</p>
    {feedback}{form}
    <p><small>Codes expire after 10 minutes. Pair only a device you recognise.</small></p>
    </body></html>""".encode('utf-8')


def new_pair_token(user):
    now = time.monotonic()
    token = secrets.token_urlsafe(30)
    with PAIR_LOCK:
        for old, (_, deadline) in list(PAIR_TOKENS.items()):
            if deadline < now:
                del PAIR_TOKENS[old]
        if len(PAIR_TOKENS) >= 128:
            # Fail closed rather than allowing unbounded pending tokens.
            raise ValueError('Too many concurrent pairing forms')
        PAIR_TOKENS[token] = (user, now + PAIR_TTL)
    return token


def consume_pair_token(token, user):
    with PAIR_LOCK:
        record = PAIR_TOKENS.pop(token, None)
    return record is not None and record[0] == user and record[1] > time.monotonic()


def authorize_viewer(code):
    if not PAIR_CODE.fullmatch(code):
        raise ValueError('Invalid Quick Connect code')
    if VIEWER_ID.is_symlink() or not VIEWER_ID.is_file():
        raise ValueError('Playback account not configured')
    viewer_id = VIEWER_ID.read_text(encoding='ascii').strip()
    if not USER_ID.fullmatch(viewer_id):
        raise ValueError('Invalid managed playback identity')
    password = PASSWORD.read_text(encoding='utf-8').rstrip('\n')
    if not 16 <= len(password) <= 512:
        raise ValueError('Admin credential unavailable')
    header = 'MediaBrowser Client="Media Stack", Device="HA device pairing", DeviceId="ha-pairing", Version="1.0"'
    conn = http.client.HTTPConnection('127.0.0.1', 8096, timeout=10)
    try:
        payload = json.dumps({'Username': 'admin', 'Pw': password}).encode('utf-8')
        conn.request('POST', '/Users/AuthenticateByName', payload,
                     {'Authorization': header, 'Content-Type': 'application/json'})
        response = conn.getresponse()
        body = response.read(128 * 1024)
        if response.status != 200:
            raise ValueError('Jellyfin administrator authorization unavailable')
        admin_token = json.loads(body)['AccessToken']
        if not isinstance(admin_token, str) or len(admin_token) < 20:
            raise ValueError('Invalid Jellyfin token')
        # A Jellyfin administrator can authorize another user by userId.
        # Never pass the authenticated admin user ID to Quick Connect.
        path = f'/QuickConnect/Authorize?code={quote(code)}&userId={quote(viewer_id)}'
        conn.request('POST', path, headers={'Authorization': header,
                                          'X-Emby-Token': admin_token})
        response = conn.getresponse()
        answer = response.read(128 * 1024)
        if response.status != 200 or answer.strip().lower() != b'true':
            return False
        return True
    except (OSError, http.client.HTTPException, KeyError, TypeError, ValueError) as exc:
        raise ValueError('Jellyfin could not authorize this Quick Connect request') from exc
    finally:
        conn.close()


class Handler(BaseHTTPRequestHandler):
    def check_ingress(self):
        return bool(INGRESS.fullmatch(self.headers.get('X-Ingress-Path', '')))

    def do_GET(self):
        if self.path == '/pair' and self.check_ingress():
            user = self.headers.get('X-Media-Ha-User-Id', '')
            if not user or len(user) > 128:
                return self.respond(403)
            try:
                token = new_pair_token(user)
            except ValueError:
                return self.respond(503)
            return self.html_response(pair_page(self.headers['X-Ingress-Path'], token=token))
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
                if self.headers.get('Content-Type', '').split(';', 1)[0] != 'application/x-www-form-urlencoded' or not 1 <= count <= 256:
                    return self.respond(400)
                params = parse_qs(self.rfile.read(count).decode('ascii'), strict_parsing=True,
                                  max_num_fields=3)
                token = params.get('csrf', [''])[0]
                code = params.get('code', [''])[0]
                if not isinstance(token, str) or not consume_pair_token(token, user):
                    return self.respond(403)
                if not isinstance(code, str) or not PAIR_CODE.fullmatch(code):
                    return self.html_response(pair_page('', message='Invalid six-digit code'), 400)
                confirmed = authorize_viewer(code)
                return self.html_response(pair_page('', success=confirmed,
                    message=('Device authorized. Return to Jellyfin on your phone or TV.'
                             if confirmed else 'Code expired or unrecognized. Request a new code.')),
                    200 if confirmed else 400)
            except (OSError, ValueError, UnicodeError):
                return self.html_response(pair_page('', message='Could not pair device; try a fresh code.'), 503)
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
