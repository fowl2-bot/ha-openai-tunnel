#!/usr/bin/env python3
"""HA-ingress-guarded Seerr sign-in broker (prototype, socket-only).

This bridge uses Seerr's existing Jellyfin authentication endpoint. The stored
Jellyfin admin password stays exclusively in the container's root-owned state,
never in response bodies, HTML, logs, URLs or JavaScript. The native Seerr
service is loopback-only and users cannot contact the bridge except through
nginx, which first verifies Supervisor proxy IP and the HA admin identity.

This currently maps HA administrators to the single provisioned Seerr admin;
per-user Jellyfin/Seerr identity mapping is future work.
"""
from http.server import BaseHTTPRequestHandler
import http.client
import json
import os
from pathlib import Path
import re
import socket
import socketserver

DATA = Path(os.environ.get('MEDIA_STACK_DATA_DIR', '/data'))
PASSWORD_FILE = DATA / 'internal/jellyfin.admin-password'
SOCKET_PATH = Path('/run/media-stack-seerr-login.sock')
INGRESS = re.compile(r'^/api/hassio_ingress/[a-zA-Z0-9_-]{1,128}$')


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        prefix = self.headers.get('X-Ingress-Path', '')
        if self.path != '/login' or not INGRESS.fullmatch(prefix):
            return self.respond(403)
        # nginx accepts only Supervisor-verified HA administrator sessions.
        # Treat the secret file as data, never user input or log material.
        try:
            password = PASSWORD_FILE.read_text(encoding='utf-8').rstrip('\n')
            if len(password) < 16:
                raise ValueError('Missing runtime password')
            body = json.dumps({'username': 'admin', 'password': password}).encode()
            conn = http.client.HTTPConnection('127.0.0.1', 5056, timeout=10)
            try:
                conn.request('POST', '/api/v1/auth/jellyfin', body,
                             {'Content-Type': 'application/json', 'Content-Length': str(len(body))})
                resp = conn.getresponse()
                cookies = resp.getheaders()
                # Drain body so connection shuts down cleanly; never forward it.
                resp.read(128 * 1024)
                if resp.status != 200:
                    return self.respond(503)
                cookie = next((v for k,v in cookies if k.lower() == 'set-cookie' and
                               v.lstrip().startswith('connect.sid=')), None)
                if not cookie:
                    return self.respond(503)
            finally:
                conn.close()
            # Only transfer the opaque session cookie, not arbitrary Seerr flags.
            sid = cookie.split(';', 1)[0]
            if len(sid) > 4096 or any(c in sid for c in '\r\n'):
                return self.respond(503)
            secure = '; Secure' if self.headers.get('X-Forwarded-Proto') == 'https' else ''
            self.send_response(302)
            self.send_header('Location', prefix + '/seerr/')
            self.send_header('Set-Cookie', sid + '; Path=' + prefix +
                             '/seerr/; HttpOnly; SameSite=Lax' + secure)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Length', '0')
            self.end_headers()
        except (OSError, ValueError, http.client.HTTPException):
            # Avoid leaking passwords, tokens or body content into app logs.
            return self.respond(503)

    def respond(self, status):
        self.send_response(status)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def log_message(self, *args):
        pass


class UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def main():
    if SOCKET_PATH.is_symlink():
        raise RuntimeError('Unsafe broker socket symlink')
    if SOCKET_PATH.exists():
        if not SOCKET_PATH.is_socket():
            raise RuntimeError('Unexpected broker socket path')
        SOCKET_PATH.unlink()
    with UnixServer(str(SOCKET_PATH), Handler) as server:
        os.chown(SOCKET_PATH, 0, 2108)  # proxy group, not shared media group
        os.chmod(SOCKET_PATH, 0o660)
        server.serve_forever()


if __name__ == '__main__':
    main()
