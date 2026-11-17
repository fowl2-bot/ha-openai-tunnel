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
import json
import os
from pathlib import Path
import re
import secrets
import socketserver

DATA = Path(os.environ.get('MEDIA_STACK_DATA_DIR', '/data'))
PASSWORD = DATA / 'internal/jellyfin.admin-password'
SOCKET_PATH = Path('/run/media-stack-jellyfin-login.sock')
INGRESS = re.compile(r'^/api/hassio_ingress/[a-zA-Z0-9_-]{1,128}$')
DEVICE = re.compile(r'^[a-zA-Z0-9._:-]{8,100}$')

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


class Handler(BaseHTTPRequestHandler):
    def check_ingress(self):
        return bool(INGRESS.fullmatch(self.headers.get('X-Ingress-Path', '')))

    def do_GET(self):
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
