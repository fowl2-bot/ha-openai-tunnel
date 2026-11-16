#!/usr/bin/env python3
"""Ingress-only status page. No tokens, upstream proxying or admin endpoints."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import json
import socket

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
        if self.path.rstrip("/") == "/healthz":
            status = {name: available(port) for name, port in SERVICES}
            body = json.dumps(status).encode()
            return self.respond(200 if all(status.values()) else 503, body, "application/json")
        if self.path not in ("/", "/index.html", "/ui/", "/ui"):
            return self.respond(404, b"Not found\n", "text/plain; charset=utf-8")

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
<ul>{items}</ul><p><small>The application UIs use their listed ports.
By default the ports are not published outside the container.
Enable only the ports required under the HAOS app Network settings after securing authentication.</small></p>
</body></html>""".encode()
        self.respond(200, body, "text/html; charset=utf-8")

    def respond(self, status: int, body: bytes, kind: str):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8099), Handler).serve_forever()
