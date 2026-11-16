#!/usr/bin/env python3
"""Ingress-only status page. No tokens, upstream proxying or admin endpoints."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import ipaddress
import os
from pathlib import Path
import json
import socket

# HAOS Supervisor's ingress proxy IP per its official ingress guide. Do not
# trust other containers that can connect to the internal Docker network.
# CI can override this explicitly for its disposable Docker bridge.
TRUSTED_PEERS = os.environ.get(
    "MEDIA_STACK_INGRESS_ALLOWED_NETWORKS", "172.30.32.2/32"
)
STATUS_FILE = Path(os.environ.get("MEDIA_STACK_DATA_DIR", "/data")) / "status/provisioning.json"


def is_trusted_peer(address: str, cidrs: str = TRUSTED_PEERS) -> bool:
    peer = ipaddress.ip_address(address)
    return any(
        peer in ipaddress.ip_network(cidr.strip(), strict=False)
        for cidr in cidrs.split(",") if cidr.strip()
    )


def provisioning_state() -> str:
    try:
        raw = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
        state = raw.get("status", "unknown")
        if state in ("complete", "waiting", "applying", "failed", "disabled"):
            return state
    except (OSError, ValueError):
        pass
    return "unknown"


SERVICES = (
    ("Seerr", 5055),
    ("Jellyfin", 8096),
    ("Sonarr", 8989),
    ("Radarr", 7878),
    ("Prowlarr", 9696),
    ("qBittorrent", 8080),
)


def available(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.45):
            return True
    except OSError:
        return False


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        # Deliberately do not authorize by Host or X-Forwarded-For.
        # The Supervisor is the only allowed HTTP peer.
        if not is_trusted_peer(self.client_address[0]):
            return self.respond(403, b"Forbidden\n", "text/plain; charset=utf-8")
        if self.path.rstrip("/") == "/healthz":
            status = {name: available(port) for name, port in SERVICES}
            body = json.dumps(status).encode()
            return self.respond(200 if all(status.values()) else 503, body, "application/json")
        if self.path not in ("/", "/index.html", "/ui/", "/ui"):
            return self.respond(404, b"Not found\n", "text/plain; charset=utf-8")

        # Identity comes from Supervisor, not a browser-provided header.
        # Safe to use only after the strict trusted-peer check above.
        identity = (self.headers.get("X-Remote-User-Display-Name")
                    or self.headers.get("X-Remote-User-Name"))
        identity_line = (
            "<p>Signed in through Home Assistant as "
            + html.escape(identity, quote=True) + "</p>"
            if identity else ""
        )
        items = "".join(
            f"<li><span>{html.escape(name)}</span><code>:{port}</code>"
            f"<em>{'Running' if available(port) else 'Starting / unavailable'}</em></li>"
            for name, port in SERVICES
        )
        body = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="refresh" content="20"><title>HAOS Media Stack</title>
<style>
body {{font-family:system-ui,sans-serif;max-width:560px;margin:40px auto;padding:0 18px;background:#121923;color:#edf3f9}}
h1 {{font-size:1.7rem}} p {{color:#bdc9d4}} ul {{list-style:none;padding:0}}
li {{display:flex;gap:12px;align-items:center;justify-content:space-between;border:1px solid #34404e;border-radius:10px;padding:14px;margin:9px 0}}
code {{color:#b9d6f4}} em {{font-size:.75rem;color:#8fe3b1;font-style:normal}}
small {{color:#a9b5bf}}
</style></head><body><h1>Media Stack</h1>
<p>One Supervisor app, six independently supervised services.</p>
{identity_line}
<p>Automatic provisioning: <strong>{html.escape(provisioning_state())}</strong></p>
<ul>{items}</ul><p><small>The component UIs use the ports shown above, and
are not exposed to the LAN by default. To open them, enable the ports in
Settings → Apps → Media Stack → Network (only on trusted networks).
Use the admin password supplied during installation to sign in.
Seerr uses the Jellyfin account.</small></p>
</body></html>""".encode()
        self.respond(200, body, "text/html; charset=utf-8")

    def respond(self, status: int, body: bytes, kind: str):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8099), Handler).serve_forever()
