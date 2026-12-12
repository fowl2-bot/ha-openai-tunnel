"""Unprivileged production WSGI launcher for native proxy identity."""
from __future__ import annotations

import hashlib
import ipaddress
import io
import json
import os
from pathlib import Path
import re
import sys
import zipfile

ORCH_ROOT = Path("/data/workspace/meta-orchestrator")
ORCH_STATE = Path("/data/workspace/meta-orchestrator-state")
SUPERVISOR_PEER = "172.30.32.2"
PORT = 8097
RELEASE_PREFIX = Path("/data/home/.local/share/orch-releases")
RELEASE_CACHE = Path("/data/home/.cache/orch/releases")
ORCH_PYTHON = "/data/home/.local/share/orch-runtime/cpython-3.12.16-waitress-3.0.2/bin/python"


def active_release_id(prefix=RELEASE_PREFIX):
    # The activator atomically switches this relative, content-addressed link.
    target = Path(os.readlink(prefix / "current"))
    if (len(target.parts) != 3 or target.parts[0] != "releases"
            or not re.fullmatch(r"[0-9a-f]{64}", target.parts[1])
            or target.name != "orch"):
        raise ValueError("invalid Orch release link")
    return target.parts[1]


def release_interpreter(digest, prefix=RELEASE_PREFIX):
    """Select a path only; the unprivileged child verifies release metadata."""
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid release digest")
    directory = prefix / "releases" / digest
    marker = directory / "wheel-ready.json"
    if marker.exists() or marker.is_symlink():
        venv = directory / "venv"
        if (directory.is_symlink() or marker.is_symlink() or not marker.is_file()
                or venv.is_symlink() or not venv.is_dir()):
            raise ValueError("invalid wheel release layout")
        return str(venv / "bin/python")
    return ORCH_PYTHON


def verified_wheel_tree(artifact, digest, bundle):
    """Verify selected wheel identity; full environment hashing is activation-only."""
    directory = artifact.parent
    marker = directory / "wheel-ready.json"
    venv = directory / "venv"
    if (directory.is_symlink() or marker.is_symlink() or not marker.is_file()
            or marker.stat().st_mode & 0o222 or venv.is_symlink()
            or not venv.is_dir() or venv.stat().st_mode & 0o222):
        raise ValueError("wheel release not ready")
    source = bundle.read("orch/_release/SOURCE_SHA").decode("ascii").strip()
    receipt = json.loads(marker.read_text())
    if (not re.fullmatch(r"[0-9a-f]{40}", source) or not isinstance(receipt, dict)
            or receipt.get("digest") != digest or receipt.get("source") != source
            or receipt.get("format") != 1 or not isinstance(receipt.get("environment"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", receipt["environment"])):
        raise ValueError("wheel release receipt mismatch")
    if Path(sys.prefix).resolve() != venv.resolve():
        raise RuntimeError("wheel release interpreter mismatch")
    tree = venv / "lib/python3.12/site-packages"
    installed = tree / "orch/_release/SOURCE_SHA"
    if (installed.is_symlink() or not installed.is_file()
            or installed.stat().st_mode & 0o222 or installed.read_text() != source + "\n"):
        raise ValueError("wheel installed source mismatch")
    os.environ["ORCH_RUNNING_DIGEST"] = digest
    os.environ["ORCH_RUNNING_ARTIFACT"] = str(artifact)
    return tree


def run_wheel_cli(artifact, digest, argv):
    # The wrapper passes an exact immutable artifact rather than rereading current.
    artifact = Path(artifact)
    content = artifact.read_bytes()
    if artifact.is_symlink() or hashlib.sha256(content).hexdigest() != digest:
        raise ValueError("Orch release digest mismatch")
    with zipfile.ZipFile(io.BytesIO(content)) as bundle:
        tree = verified_wheel_tree(artifact, digest, bundle)
    if any(name == "orch" or name.startswith("orch.") for name in sys.modules):
        raise RuntimeError("Orch modules loaded before release selection")
    sys.path.insert(0, str(tree))
    from orch.cli import main
    return main(argv)


def release_tree(prefix=RELEASE_PREFIX, cache=RELEASE_CACHE, *, expected=None):
    digest = active_release_id(prefix)
    if expected is not None and digest != expected:
        raise RuntimeError("Orch activation changed before startup")
    artifact = prefix / "releases" / digest / "orch"
    if artifact.is_symlink() or not artifact.is_file():
        raise ValueError("invalid Orch release artifact")
    content = artifact.read_bytes()
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError("Orch release digest mismatch")
    # Execute only launcher bytes covered by the verified digest, rather than
    # reopening the artifact to load code after checking it.
    with zipfile.ZipFile(io.BytesIO(content)) as bundle:
        if "orch/_release/SOURCE_SHA" in bundle.namelist():
            return verified_wheel_tree(artifact, digest, bundle)
        source = bundle.read("__main__.py")
    launcher = {"__name__": "_orch_release_loader", "__file__": str(artifact)}
    exec(compile(source, str(artifact) + "/__main__.py", "exec"), launcher)
    tree = launcher["materialise"](artifact, cache)
    if (tree != cache / digest or tree.is_symlink()
            or hashlib.sha256(artifact.read_bytes()).hexdigest() != digest):
        raise RuntimeError("Orch release changed during materialisation")
    os.environ["ORCH_RUNNING_DIGEST"] = digest
    os.environ["ORCH_RUNNING_ARTIFACT"] = str(artifact)
    return tree


def load_release_modules(tree):
    # Bytecode would invalidate the CLI's strict release cache validator.
    sys.dont_write_bytecode = True
    if any(name == "orch" or name.startswith("orch.") for name in sys.modules):
        raise RuntimeError("Orch modules loaded before release selection")
    if not all((tree / name).is_file() for name in
               ("orch/__init__.py", "orch/policy.py", "orch/web_ui.py")):
        raise RuntimeError("activated release lacks Orch web modules")
    sys.path.insert(0, str(tree))
    from orch.policy import build_config
    from orch.web_ui import create_app
    return build_config, create_app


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


_INGRESS_PREFIX_RE = re.compile(r"/api/hassio_ingress/[A-Za-z0-9_-]{1,512}/?")


def _valid_ingress_prefix(value):
    return isinstance(value, str) and bool(_INGRESS_PREFIX_RE.fullmatch(value))


def ingress_mount(app, authenticate):
    """Only a peer-authenticated Supervisor request may set the HA mount."""
    def wrapped(env, start_response):
        env = dict(env)
        env["SCRIPT_NAME"] = ""
        if (env.get("REQUEST_METHOD", "GET").upper() in ("GET", "HEAD")
                and env.get("REMOTE_ADDR") == SUPERVISOR_PEER
                and authenticate(env)):
            forwarded = env.get("HTTP_X_FORWARDED_PREFIX")
            legacy = env.get("HTTP_X_INGRESS_PATH")
            # HA >= 2026.12.0 sets/sanitizes X-Forwarded-Prefix (manifest minimum).
            # Prefer the standard header; accept X-Ingress-Path only as a narrowly
            # scoped fallback when the standard header is absent. Never weaken
            # validation, never fall back on malformed/conflicting new header, and
            # never apply a prefix twice.
            if forwarded is not None:
                if not _valid_ingress_prefix(forwarded):
                    start_response("400 Bad Request", [("Content-Length", "0")])
                    return [b""]
                prefix = forwarded.rstrip("/")
                if legacy is not None and (not _valid_ingress_prefix(legacy)
                                           or legacy.rstrip("/") != prefix):
                    start_response("400 Bad Request", [("Content-Length", "0")])
                    return [b""]
            elif legacy is not None:
                if not _valid_ingress_prefix(legacy):
                    start_response("400 Bad Request", [("Content-Length", "0")])
                    return [b""]
                prefix = legacy.rstrip("/")
            else:
                start_response("400 Bad Request", [("Content-Length", "0")])
                return [b""]
            env["SCRIPT_NAME"] = prefix
        return app(env, start_response)
    return wrapped


def build_app(peer=None, logins=frozenset(), *, root=ORCH_ROOT, state=ORCH_STATE,
              db_path=None, release_prefix=RELEASE_PREFIX, release_cache=RELEASE_CACHE,
              expected_release=None):
    tree = release_tree(release_prefix, release_cache, expected=expected_release)
    build_config, create_app = load_release_modules(tree)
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
    app = build_app(peer, logins, expected_release=os.environ.pop("ORCH_WEB_RELEASE", None))
    # No trusted_proxy configuration: preserve the real connection peer.
    serve(app, host="0.0.0.0", port=PORT, threads=4,
          clear_untrusted_proxy_headers=True, channel_timeout=30,
          max_request_header_size=8192, max_request_body_size=1024,
          connection_limit=32, expose_tracebacks=False)


if __name__ == "__main__":
    main()
