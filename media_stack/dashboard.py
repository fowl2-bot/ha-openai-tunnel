#!/usr/bin/env python3
"""Ingress-only status page. No tokens, upstream proxying or admin endpoints."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import ipaddress
import os
from pathlib import Path
import json
import socket
import re
import secrets
from urllib.parse import urlsplit

# HAOS Supervisor's ingress proxy IP per its official ingress guide. Do not
# trust other containers that can connect to the internal Docker network.
# CI can override this explicitly for its disposable Docker bridge.
TRUSTED_PEERS = os.environ.get(
    "MEDIA_STACK_INGRESS_ALLOWED_NETWORKS", "172.30.32.2/32"
)
DATA_ROOT = Path(os.environ.get("MEDIA_STACK_DATA_DIR", "/data"))
STATUS_FILE = DATA_ROOT / "status/provisioning.json"
OVERVIEW_FILE = DATA_ROOT / "status/overview.json"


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


def read_overview() -> dict | None:
    # Dashboard is non-root. The collector writes a strictly sanitized file,
    # and the dashboard never opens or receives any API credential.
    try:
        with OVERVIEW_FILE.open("rb") as source:
            data = source.read(64 * 1024 + 1)
        if len(data) > 64 * 1024:
            return None
        result = json.loads(data)
        if result.get("schema") != 1 or not isinstance(result.get("services"), dict):
            return None
        return result
    except (OSError, ValueError, AttributeError):
        return None


def render_activity() -> str:
    overview = read_overview()
    if overview is None:
        return "<p>Download activity is not available yet.</p>"
    fragments = []
    for service, label in (("sonarr", "TV downloads"), ("radarr", "Movie downloads")):
        value = overview["services"].get(service)
        if not isinstance(value, dict) or value.get("state") != "ok":
            fragments.append(f"<section><h3>{label}</h3><p>Not available</p></section>")
            continue
        total = value.get("total", 0)
        if not isinstance(total, int) or isinstance(total, bool) or total < 0:
            total = 0
        lines = []
        for item in value.get("items", [])[:6]:
            if not isinstance(item, dict):
                continue
            title = html.escape(str(item.get("title", "Untitled"))[:120], quote=True)
            status = item.get("status", "unknown")
            if status not in ("queued", "paused", "downloading", "completed", "failed", "warning",
                              "delay", "downloadClientUnavailable", "fallback", "unknown"):
                status = "unknown"
            percent = item.get("progress")
            progress = f" · {percent}%" if isinstance(percent, int) and not isinstance(percent, bool) and 0 <= percent <= 100 else ""
            lines.append(f"<li><span>{title}</span><small>{html.escape(status)}{progress}</small></li>")
        if not lines:
            lines.append("<li><span>No active downloads</span></li>")
        fragments.append(
            f"<section><h3>{label} <small>({min(total, 99999)} queued)</small></h3>"
            f"<ul>{''.join(lines)}</ul></section>"
        )
    return "".join(fragments)


SERVICES = (
    ("Seerr", 5055),
    ("Jellyfin", 8096),
    ("Sonarr", 8989),
    ("Radarr", 7878),
    ("Prowlarr", 9696),
    ("qBittorrent", 8080),
)


def linked_host(forwarded_host: str | None) -> str | None:
    """Extract the browser-facing hostname passed by HA Core's ingress proxy.

    Do not use the container Host header, which usually identifies Supervisor.
    Never trust a forwarded URL or userinfo as a link destination. Supervisor
    is our only accepted HTTP peer; this is still strictly validated to avoid
    HTML injection or accidental links to a forged domain.
    """
    if not forwarded_host or len(forwarded_host) > 255:
        return None
    try:
        forwarded_host.encode("ascii")
        if any(c.isspace() or c in "/\\@?#," for c in forwarded_host):
            return None
        parsed = urlsplit("//" + forwarded_host)
        name = parsed.hostname
        # Verify an optional incoming HA port has valid syntax.
        _ = parsed.port
        if not name or parsed.username or parsed.password or parsed.path:
            return None
        if ":" in name:
            # Bracketed IPv6 literals are valid; unbracketed are not.
            return "[" + str(ipaddress.IPv6Address(name)) + "]"
        try:
            return str(ipaddress.IPv4Address(name))
        except ipaddress.AddressValueError:
            pass
        labels = name.rstrip(".").split(".")
        if not all(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                   for label in labels):
            return None
        return name.lower()
    except (ValueError, UnicodeError):
        return None


# Remain mounted while native UIs navigate: Home Assistant does not rebuild its
# ingress iframe when the already-selected sidebar entry is clicked again.
# HA frontend navigate() emits "location-changed" even for a same-path click.
# This script listens on the *same-origin* HA parent and resets the child UI.
# An explicit Dashboard button is retained as a fallback for other frontends.
SSO_SHELL_SCRIPT = r"""
(() => {
  'use strict';
  const home = document.getElementById('media-home');
  const view = document.getElementById('media-app-view');
  const frame = document.getElementById('media-app-frame');
  const back = document.getElementById('media-home-button');
  const heading = document.getElementById('media-app-name');
  if (!home || !view || !frame || !back || !heading) return;

  const showDashboard = () => {
    if (view.hidden) return;
    view.hidden = true;
    home.hidden = false;
    document.body.classList.remove('sso-active');
    // Tear down the nested app, including active websockets and media playback.
    // Sessions are kept by each native app, not by this iframe instance.
    frame.removeAttribute('src');
    heading.textContent = '';
    document.getElementById('media-home-title').focus();
  };
  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-embedded="true"]');
    if (!link || !home.contains(link)) return;
    event.preventDefault();
    // All six links are generated internally and remain under this ingress
    // session. Refuse any malformed or cross-origin navigation as a defense
    // against future dashboard changes.
    const target = new URL(link.getAttribute('href'), window.location.href);
    if (target.origin !== window.location.origin ||
        !target.pathname.startsWith(window.location.pathname)) return;
    heading.textContent = link.getAttribute('data-service-name') || 'Media app';
    home.hidden = true;
    view.hidden = false;
    document.body.classList.add('sso-active');
    frame.title = heading.textContent;
    frame.src = target.href;
  });
  back.addEventListener('click', showDashboard);
  // Preserve the old periodic status refresh only while on the dashboard.
  window.setInterval(() => {
    if (view.hidden && !document.hidden) window.location.reload();
  }, 20000);

  // Dedicated HAOS app panel iframe has the same origin as its parent. The
  // Home Assistant navigation helper fires this event when the user clicks
  // the *already selected* sidebar app entry. Do not inspect the sidebar DOM
  // or monkeypatch HA's router: both would depend on private frontend markup.
  try {
    const host = window.parent;
    if (host !== window && host.location.origin === window.location.origin) {
      const panelPath = host.location.pathname;
      const onNavigation = () => {
        if (host.location.pathname === panelPath) showDashboard();
      };
      host.addEventListener('location-changed', onNavigation);
      window.addEventListener('pagehide', () => {
        host.removeEventListener('location-changed', onNavigation);
      }, {once: true});
    }
  } catch (_) {
    // Cross-origin previews can still use the visible Dashboard button.
  }
})();
"""


def render_services(forwarded_host: str | None) -> str:
    host = linked_host(forwarded_host)
    parts = []
    for name, port in SERVICES:
        running = available(port)
        label = html.escape(name)
        if running and name == "qBittorrent" and os.environ.get("MEDIA_STACK_SONARR_INGRESS") == "true":
            # qBittorrent WebUI assumes window.parent === window for its main
            # page (ClientData and MooTools dialogs). Running in our nested
            # dashboard iframe breaks its own JS. A new tab retains the HA
            # ingress guard without rewriting fragile upstream scripts.
            button = ('<a class="launch" href="qbittorrent/" target="_blank" '
                      'rel="noopener noreferrer" referrerpolicy="no-referrer" '
                      'aria-label="Open qBittorrent in a new tab">Open</a>')
        elif (running and name in ("Sonarr", "Radarr", "Prowlarr", "Seerr", "Jellyfin")
                and os.environ.get("MEDIA_STACK_SONARR_INGRESS") == "true"):
            path = name.lower() + ("/sso" if name in ("Seerr", "Jellyfin") else "/")
            button = (f'<a class="launch" href="{path}" target="_self" '
                      f'data-embedded="true" data-service-name="{label}" '
                      f'aria-label="Open {label} through Home Assistant">Open</a>')
        elif host and running:
            path = "/web/" if name == "Jellyfin" else "/"
            uri = html.escape(f"http://{host}:{port}{path}", quote=True)
            button = (f'<a class="launch" href="{uri}" target="_blank" '
                      f'rel="noopener noreferrer" aria-label="Open {label}">Open</a>')
        else:
            button = ""
        parts.append(
            f'<li><span>{label} <code>:{port}</code></span>'
            f'<small>{"Running" if running else "Starting / unavailable"}</small>'
            f'{button}</li>'
        )
    return "".join(parts)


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
        items = render_services(self.headers.get("X-Forwarded-Host"))
        if os.environ.get("MEDIA_STACK_SONARR_INGRESS") == "true":
            link_hint = ("All Open links stay within your Home Assistant session. "
                         "The six native applications do not require a separate "
                         "browser sign-in. Direct ports are disabled by default "
                         "in this preview; Jellyfin devices use their own native "
                         "credentials when that API port is enabled.")
        else:
            link_hint = ("Direct UI links use this Home Assistant hostname and the standard "
                         "app ports (enabled by default on fresh installations). "
                         "If a link fails, check the installed app's Network mapping; "
                         "an existing installation can retain disabled or remapped ports. "
                         "LAN/Tailscale names work, but cloud/external proxy URLs may not. "
                         "Each app retains its own login."
                         if linked_host(self.headers.get("X-Forwarded-Host")) else
                         "Launch links are only available through Home Assistant ingress "
                         "when it supplies the browser-facing hostname.")
        sso = os.environ.get("MEDIA_STACK_SONARR_INGRESS") == "true"
        host = linked_host(self.headers.get("X-Forwarded-Host"))
        server_url = f"http://{host}:8096" if host else None
        onboarding = ""
        if sso:
            native_address = (f'<code>{html.escape(server_url)}</code>' if server_url else
                              '<code>http://YOUR-HA-HOST:8096</code>')
            onboarding = (
                '<section class="onboarding"><h2>Watch with Jellyfin</h2>'
                '<p>Jellyfin is your library, player and everyday media app. '
                'The other services run behind it for requests, downloads and organisation.</p>'
                '<p><a class="primary-link" href="jellyfin/sso" data-embedded="true" '
                'data-service-name="Jellyfin" aria-label="Watch in Jellyfin">'
                'Open Jellyfin</a></p>'
                '<h2>Connect a phone or TV</h2>'
                '<p>In the Jellyfin app, add this server: '
                f'{native_address}. Select <strong>Quick Connect</strong> to get a '
                'six-digit code, then approve it here. The device signs in to a '
                '<strong>non-admin playback account</strong>.</p>'
                '<p><a class="primary-link" href="jellyfin/pair" data-embedded="true" '
                'data-service-name="Connect device" aria-label="Pair a phone or TV">'
                'Pair a phone or TV</a></p>'
                '<h2>Listen with BookPlayer on iPhone</h2>'
                '<p>Enable <strong>Audiobooks</strong> in this preview’s options '
                'to create a separate Jellyfin Books library at '
                '<code>/media/media-stack/audiobooks</code>. Add your own '
                'M4B or MP3 files there; existing media is never retagged. '
                'In BookPlayer, open <strong>Media Servers → Jellyfin</strong>, '
                f'enter the same server address {native_address}, then '
                'choose <strong>Quick Connect</strong>. Approve the code '
                'using <strong>Pair a phone or TV</strong> above, selecting '
                'your individual household profile for separate listening '
                'progress. BookPlayer may require its streaming entitlement '
                'for playback without downloading.</p>'
                '<p><small>Cross-client resume into BookPlayer has not been '
                'verified; progress uploaded to Jellyfin is per profile. '
                'BookPlayer offline playback and Apple Watch/CarPlay still '
                'require iPhone acceptance testing.</small></p>'
                '<p><small>For phones and TVs, enable TCP 8096 in this app’s Network '
                'settings if it is disabled. The address must be reachable by the '
                'device (LAN or Tailscale). Never forward an unencrypted port '
                'directly onto the public internet.</small></p></section>'
            )
        nonce = secrets.token_urlsafe(24) if sso else ""
        shell_header = (
            '<section id="media-app-view" class="app-shell" hidden>'
            '<div class="app-toolbar">'
            '<button id="media-home-button" type="button">← Dashboard</button>'
            '<strong id="media-app-name" aria-live="polite"></strong>'
            '</div><iframe id="media-app-frame" title="Media app" '
            'referrerpolicy="no-referrer" allow="fullscreen"></iframe>'
            '</section>' if sso else ""
        )
        shell_script = f'<script nonce="{nonce}">{SSO_SHELL_SCRIPT}</script>' if sso else ""
        refresh = "" if sso else '<meta http-equiv="refresh" content="20">'
        body = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
{refresh}<title>HAOS Media Stack</title>
<style>
body {{font-family:system-ui,sans-serif;max-width:560px;margin:40px auto;padding:0 18px;background:#121923;color:#edf3f9}}
h1 {{font-size:1.7rem}} h2 {{margin-top:1.8rem}} h3 {{margin-bottom:0.5rem}}
p {{color:#bdc9d4}} ul {{list-style:none;padding:0}}
li {{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;border:1px solid #34404e;border-radius:10px;padding:14px;margin:9px 0}}
li span {{overflow-wrap:anywhere}} small {{color:#bdc9d4}}
li .launch {{margin-left:auto;color:#b9d6f4;border:1px solid #52627a;border-radius:8px;padding:9px 13px;text-decoration:none;white-space:nowrap}}
li .launch:focus-visible {{outline:2px solid #b9d6f4;outline-offset:3px}}
.onboarding {{border:1px solid #536786;border-radius:12px;padding:12px 18px;margin:22px 0}}
.primary-link {{display:inline-block;border:1px solid #5c9aff;border-radius:8px;
    padding:10px 14px;color:#e8f0ff;text-decoration:none;background:#274567}}
.onboarding code {{overflow-wrap:anywhere}}
code {{color:#b9d6f4}} em {{font-size:.75rem;color:#8fe3b1;font-style:normal}}
small {{color:#a9b5bf}}
[hidden] {{display:none !important}}
body.sso-active {{overflow:hidden;max-width:none;margin:0;padding:0}}
.app-shell {{position:fixed;inset:0;z-index:2;display:flex;flex-direction:column;
    background:#121923;max-width:none;height:100vh;height:100dvh}}
.app-toolbar {{display:flex;align-items:center;gap:16px;min-height:48px;padding:6px 12px;
    box-sizing:border-box;border-bottom:1px solid #34404e}}
.app-toolbar button {{background:#34404e;color:#edf3f9;border:1px solid #52627a;
    border-radius:8px;padding:9px 12px;font:inherit;cursor:pointer}}
.app-toolbar button:focus-visible {{outline:2px solid #b9d6f4;outline-offset:2px}}
#media-app-frame {{display:block;width:100%;flex:1;min-height:0;border:0;background:#121923}}
</style></head><body><main id="media-home"><h1 id="media-home-title" tabindex="-1">Media Stack</h1>
<p>One Supervisor app, six independently supervised services.</p>
{identity_line}
<p>Automatic provisioning: <strong>{html.escape(provisioning_state())}</strong></p>
{onboarding}
<h2>Services and diagnostics</h2>
<ul>{items}</ul>
<h2>Download activity</h2>
{render_activity()}<p><small>{html.escape(link_hint)}</small></p>
</main>{shell_header}{shell_script}
</body></html>""".encode()
        csp = (
            f"default-src 'none'; script-src 'nonce-{nonce}'; "
            "style-src 'unsafe-inline'; frame-src 'self'; base-uri 'none'"
            if sso else "default-src 'none'; style-src 'unsafe-inline'"
        )
        self.respond(200, body, "text/html; charset=utf-8", csp=csp)

    def respond(self, status: int, body: bytes, kind: str, csp: str | None = None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", csp or "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("MEDIA_STACK_DASHBOARD_PORT", "8099")))
                        if os.environ.get("MEDIA_STACK_SONARR_INGRESS") == "true"
                        else ("0.0.0.0", 8099), Handler).serve_forever()
