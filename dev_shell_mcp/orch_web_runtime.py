"""Unprivileged production WSGI launcher for native proxy identity."""
from __future__ import annotations

import ipaddress
import os
from pathlib import Path
import re
import sys

ORCH_ROOT = Path("/data/workspace/meta-orchestrator")
ORCH_STATE = Path("/data/workspace/meta-orchestrator-state")
SUPERVISOR_PEER = "172.30.32.2"
PORT = 8097


def valid_login(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[!-~]{1,254}", value)) and not any(c in value for c in ",; ")


def parse_tailnet(peer, logins):
    # Explicit opt-in only after host owner verifies connection provenance.
    if not peer and not logins:
        return None, frozenset()
    if not peer or not logins:
        raise ValueError("both tailnet proxy peer and login allowlist are required")
    address = ipaddress.IPv4Address(peer)
    if (str(address) == SUPERVISOR_PEER or address.is_loopback or
            address.is_unspecified or address.is_multicast or
            address.is_link_local or address.is_reserved or address.packed[0] == 0):
        raise ValueError("ambiguous or invalid tailnet proxy peer")
    # Do not blanket reject the HA bridge subnet: a verified host-network
    # Serve route can originate at its gateway. An exact address is necessary
    # but not sufficient; deployment must prove the network trust boundary.
    allowed = frozenset(v.strip() for v in logins.split(","))
    if not allowed or not all(valid_login(v) for v in allowed):
        raise ValueError("invalid tailnet login allowlist")
    return str(address), allowed


def proxy_authenticate(tailnet_peer=None, allowed_logins=frozenset()):
    if tailnet_peer == SUPERVISOR_PEER:
        raise ValueError("proxy peers must be distinct")
    allowed = frozenset(allowed_logins)

    def authenticate(env):
        peer = env.get("REMOTE_ADDR")
        # The actual TCP peer chooses the only identity namespace we trust.
        # Never use forwarded IP or accept Basic credentials in production.
        if peer == SUPERVISOR_PEER:
            # This is a trusted-proxy contract, not an app role lookup.
            # Supervisor must enforce panel_admin and replace identity headers.
            # Do not enable HA Ingress if that contract fails live acceptance.
            user = env.get("HTTP_X_REMOTE_USER_ID", "")
            if isinstance(user, str) and re.fullmatch(r"[0-9a-fA-F]{32}", user):
                return "ha:" + user.lower()
            return None
        if tailnet_peer is not None and peer == tailnet_peer:
            login = env.get("HTTP_TAILSCALE_USER_LOGIN", "")
            if valid_login(login) and login in allowed:
                return "tailscale:" + login
        return None
    return authenticate


def ingress_mount(app, authenticate):
    """Only a peer-authenticated Supervisor request may set the HA mount."""
    def wrapped(env, start_response):
        env = dict(env)
        env["SCRIPT_NAME"] = ""
        if env.get("REQUEST_METHOD", "GET").upper() in ("GET", "HEAD") and env.get("REMOTE_ADDR") == SUPERVISOR_PEER and authenticate(env):
            prefix = env.get("HTTP_X_INGRESS_PATH", "")
            if not isinstance(prefix, str) or not re.fullmatch(r"/api/hassio_ingress/[A-Za-z0-9_-]{1,512}/?", prefix):
                start_response("400 Bad Request", [("Content-Length", "0")])
                return [b""]
            env["SCRIPT_NAME"] = prefix.rstrip("/")
        return app(env, start_response)
    return wrapped


def build_app(peer=None, logins=frozenset(), *, root=ORCH_ROOT, state=ORCH_STATE, db_path=None):
    sys.path.insert(0, str(root))
    from orch.policy import build_config
    from orch.web_ui import create_app
    auth = proxy_authenticate(peer, logins)
    return ingress_mount(create_app(build_config(root=root, state_dir=state, db_path=db_path),
                                   authenticate=auth), auth)


def main():
    try:
        peer, logins = parse_tailnet(os.environ.pop("ORCH_WEB_TAILSCALE_PEER", ""),
                                    os.environ.pop("ORCH_WEB_TAILSCALE_LOGINS", ""))
    except ValueError:
        # A bad optional tailnet configuration must not break HA Ingress.
        peer, logins = None, frozenset()
    from waitress import serve
    app = build_app(peer, logins)
    # No trusted_proxy configuration: preserve the real connection peer.
    serve(app, host="0.0.0.0", port=PORT, threads=4,
          clear_untrusted_proxy_headers=True, channel_timeout=30,
          max_request_header_size=8192, max_request_body_size=1024,
          connection_limit=32, expose_tracebacks=False)


if __name__ == "__main__":
    main()
