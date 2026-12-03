#!/usr/bin/env python3
"""Fail-closed HA Seerr browser sign-in broker.

Seerr's stock /auth/jellyfin endpoint cannot exchange a verified HA identity
for a least-privileged Seerr session. The previous broker signed every HA
administrator in as the *same* Seerr administrator, exposing household rights.
Until a proven per-user session protocol and real two-user acceptance exist,
this socket does not read Jellyfin admin credentials, contact Seerr, or issue
any cookies. Native Jellyfin/JE's independently authenticated APIs are not
altered here. Do not restore the shared-admin SSO as a workaround.
"""
from http.server import BaseHTTPRequestHandler
import os
from pathlib import Path
import re
import socketserver

SOCKET_PATH = Path('/run/media-stack-seerr-login.sock')
INGRESS = re.compile(r'^/api/hassio_ingress/[a-zA-Z0-9_-]{1,128}$')


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        prefix = self.headers.get('X-Ingress-Path', '')
        user = self.headers.get('X-Media-Ha-User-Id', '')
        if (self.path != '/login' or not INGRESS.fullmatch(prefix) or
                not user or len(user) > 128 or
                any(ord(ch) < 32 or ord(ch) == 127 for ch in user)):
            return self.respond(403)
        # No per-HA Seerr session can be issued safely by this prototype.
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
