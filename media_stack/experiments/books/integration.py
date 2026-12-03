#!/usr/bin/env python3
"""A disposable Jellyfin 12 server / BookPlayer HTTP integration test.

Invoked only for a fresh throwaway Docker instance, never against HAOS. Uses
its setup wizard to create a test admin, books library, and non-admin listener,
then performs the same native Quick Connect + downloads as BookPlayer 2026.
"""
import http.client
import json
import os
from pathlib import Path
import subprocess
import secrets
import sys
import time
from urllib.parse import urlencode

from contract import Jellyfin, ProbeError

HOST, PORT = "127.0.0.1", 18096
BASE = f"http://{HOST}:{PORT}"
AUTH = 'MediaBrowser Client="BookPlayer", Device="CI iPhone", DeviceId="media-books-ci-iphone", Version="1.0"'


def api(method, route, data=None, token=None, *, expected=(200,)):
    headers = {"Authorization": AUTH + (f', Token="{token}"' if token else ""), "Accept": "application/json"}
    body = None if data is None else json.dumps(data).encode()
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn = http.client.HTTPConnection(HOST, PORT, timeout=20)
    try:
        conn.request(method, route, body, headers)
        response = conn.getresponse()
        raw = response.read(1024 * 1024 + 1)
        if response.status not in expected or len(raw) > 1024 * 1024:
            raise ProbeError(f"Disposable Jellyfin {method} {route.split('?',1)[0]} HTTP {response.status}")
        return (json.loads(raw) if raw else None), response.status
    finally:
        conn.close()


def wait_server():
    for _ in range(90):
        try:
            info, _ = api("GET", "/System/Info/Public")
            if info.get("ServerName"):
                return
        except (OSError, ProbeError, ValueError):
            pass
        time.sleep(2)
    raise ProbeError("Disposable Jellyfin did not become ready")


def bootstrap():
    wait_server()
    config, _ = api("GET", "/Startup/Configuration")
    if config.get("IsStartupWizardCompleted"):
        raise ProbeError("Refusing to operate on an already initialized server")
    api("POST", "/Startup/Configuration", {"UICulture": "en-US", "MetadataCountryCode": "US", "PreferredMetadataLanguage": "en"}, expected=(200, 204))
    # Jellyfin 12 lazily creates its initial user in GET /Startup/User.
    # POST /Startup/User on a pristine server returns 404 before that call.
    first_user, _ = api("GET", "/Startup/User")
    if not first_user.get("Name"):
        raise ProbeError("First-run Jellyfin user did not initialize")
    password = secrets.token_urlsafe(36)
    api("POST", "/Startup/User", {"Name": "admin", "Password": password}, expected=(200, 204))
    api("POST", "/Startup/RemoteAccess", {"EnableRemoteAccess": False, "EnableAutomaticPortMapping": False}, expected=(200, 204))
    api("POST", "/Startup/Complete", expected=(200, 204))
    result, _ = api("POST", "/Users/AuthenticateByName", {"Username": "admin", "Pw": password})
    token = result["AccessToken"]
    if not token:
        raise ProbeError("No admin login after startup")
    return token, password


def provision_books(password):
    """Run the SAME built-in startup provisioner as the future preview image."""
    directory = Path(os.environ["BOOKS_TEST_ROOT"])
    data = directory / "books-state"
    private = data / "internal"
    private.mkdir(parents=True, exist_ok=True)
    credential = private / "jellyfin.admin-password"
    credential.write_text(password, encoding="utf-8")
    credential.chmod(0o600)
    (data / "options.json").write_text('{"audiobooks": true, "auto_configure": true}')
    env = {**os.environ, "BOOKS_DISPOSABLE_CI": "true", "MEDIA_STACK_SSO_PROTOTYPE": "true",
           "MEDIA_STACK_DATA_DIR": str(data), "MEDIA_STACK_MEDIA_ROOT": str(directory / "generated"),
           "MEDIA_STACK_BOOKS_TEST_MAPPED_ROOT": "/media/media-stack", "MEDIA_STACK_BOOKS_TEST_PORT": str(PORT)}
    script = Path(__file__).resolve().parents[2] / "books" / "provision.py"
    for attempt in range(2):
        result = subprocess.run([sys.executable, str(script)], env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        if result.returncode:
            raise ProbeError("Packaged Books provisioner failed: " + result.stderr.strip()[:500])
        expected = "new Books library initialized" if attempt == 0 else "existing Books library preserved"
        if expected not in result.stdout:
            raise ProbeError("Packaged Books provisioning was not idempotent")
    return data


def add_listeners(admin):
    folders, _ = api("GET", "/Library/VirtualFolders", token=admin)
    matches = [folder for folder in folders if folder.get("Name") == "Audiobooks"]
    if len(matches) != 1 or "/media/media-stack/audiobooks" not in matches[0].get("Locations", []):
        raise ProbeError("New Books library is not mapped to the intended read-only media path")
    ids = []
    for label in ("Alice", "Bob"):
        viewer, _ = api("POST", "/Users/New", {"Name": "BookPlayer " + label, "Password": secrets.token_urlsafe(36)}, token=admin)
        if viewer.get("Policy", {}).get("IsAdministrator") is not False:
            raise ProbeError("Native playback account is admin or missing policy")
        ids.append(viewer["Id"])
    return ids


def pair_with_quick_connect(admin, viewer_id):
    enabled, _ = api("GET", "/QuickConnect/Enabled")
    if enabled is not True:
        raise ProbeError("Native Quick Connect is disabled")
    initiated, _ = api("POST", "/QuickConnect/Initiate")
    code, secret = initiated["Code"], initiated["Secret"]
    if not code or not secret:
        raise ProbeError("Quick Connect did not issue code and secret")
    pending, _ = api("GET", "/QuickConnect/Connect?" + urlencode({"secret": secret}))
    if pending.get("Authenticated") is not False:
        raise ProbeError("Unapproved native Quick Connect became authenticated")
    # A 403/401 is expected for native unauthenticated device approval attempts.
    _, denied = api("POST", "/QuickConnect/Authorize?" + urlencode({"code": code, "userId": viewer_id}), expected=(401, 403))
    if denied not in (401, 403):
        raise ProbeError("Unauthenticated device could approve its own code")
    api("POST", "/QuickConnect/Authorize?" + urlencode({"code": code, "userId": viewer_id}), token=admin)
    accepted, _ = api("GET", "/QuickConnect/Connect?" + urlencode({"secret": secret}))
    if accepted.get("Authenticated") is not True:
        raise ProbeError("Authorized code not marked authenticated")
    native, _ = api("POST", "/Users/AuthenticateWithQuickConnect", {"Secret": secret})
    if native.get("User", {}).get("Id", "").replace("-", "").lower() != viewer_id.replace("-", "").lower():
        raise ProbeError("Native Quick Connect unexpectedly authenticated another user")
    if native.get("User", {}).get("Policy", {}).get("IsAdministrator") is not False:
        raise ProbeError("Native Quick Connect returned administrator session")
    return native["AccessToken"]


def check_books(user_id, token):
    client = Jellyfin(BASE, token, user_id)
    client.verify_identity()
    library = client.library()
    books = []
    for _ in range(40):
        books = client.books(library["Id"])
        if len([item for item in books if client.usable_item(item)]) >= 2:
            break
        time.sleep(2)
    playable = [item for item in books if client.usable_item(item)]
    if len(playable) < 2:
        unfiltered, _ = api("GET", "/Items?" + urlencode({
            "ParentId": library["Id"], "IsRecursive": "true"}), token=token)
        types = sorted({str(item.get("Type")) for item in unfiltered.get("Items", [])})
        raise ProbeError(f"Jellyfin Books: playable={len(playable)} scanned={len(books)} item_types={types}")
    formats = set()
    for item in playable:
        source = (item.get("MediaSources") or [{}])[0]
        container = str(source.get("Container") or item.get("Path", "").rsplit(".", 1)[-1]).lower()
        formats.add(container)
        if container == "m4b":
            names = [c.get("Name") for c in item.get("Chapters") or []]
            if names != ["Opening", "Middle", "Finale"]:
                raise ProbeError(f"M4B chapter titles missing: count={len(names)}")
    if not {"mp3", "m4b"}.issubset(formats):
        raise ProbeError("Jellyfin did not expose MP3 and chaptered M4B")
    m4b = next(item["Id"] for item in playable if str((item.get("MediaSources") or [{}])[0].get("Container")).lower() == "m4b")
    checked = client.verify_download(m4b)
    return client, m4b, sorted(formats), checked


def check_personal_progress(alice, bob, item_id, admin):
    """BookPlayer-style writes survive reconnect but never cross native users."""
    initial = [client.read_progress(item_id).get("PlaybackPositionTicks", 0) for client in (alice, bob)]
    if any(value not in (0, None) for value in initial):
        raise ProbeError("New household accounts unexpectedly share listening position")
    os.environ["BOOKS_DISPOSABLE_WRITE_TEST"] = "true"
    try:
        alice.push_progress(item_id, 20000000, 22.2)
        bob.push_progress(item_id, 50000000, 55.5)
    finally:
        os.environ.pop("BOOKS_DISPOSABLE_WRITE_TEST", None)
    # Read again through fresh native sessions, not a cached in-process value.
    alice_again = Jellyfin(BASE, pair_with_quick_connect(admin, alice.user_id), alice.user_id)
    bob_again = Jellyfin(BASE, pair_with_quick_connect(admin, bob.user_id), bob.user_id)
    for client, expected in ((alice_again, 20000000), (bob_again, 50000000)):
        client.verify_identity()
        observed = client.read_progress(item_id).get("PlaybackPositionTicks", 0)
        if abs(observed - expected) > 100:
            raise ProbeError("Jellyfin lost or mixed individual account listening positions")
    print(json.dumps({"result": "passed", "account": "two non-admin native Quick Connect profiles",
                      "library": "opt-in provisioner, idempotent Books", "formats": ["m4b", "mp3"],
                      "m4b_chapters": 3, "download_auth_http": 206, "download_unauth_http": 401,
                      "alice_progress_ticks": 20000000, "bob_progress_ticks": 50000000,
                      "progress_survives_native_reconnection": True}, indent=2))


def verify_after_restart():
    """Read the SAME Jellyfin DB after container restart with brand-new tokens."""
    wait_server()
    data = Path(os.environ["BOOKS_TEST_ROOT"]) / "books-state"
    record = json.loads((data / "progress-fixture.json").read_text(encoding="utf-8"))
    password = (data / "internal/jellyfin.admin-password").read_text(encoding="utf-8")
    auth, _ = api("POST", "/Users/AuthenticateByName", {"Username": "admin", "Pw": password})
    for label, ticks in (("alice", 20000000), ("bob", 50000000)):
        user_id = record[label]
        token = pair_with_quick_connect(auth["AccessToken"], user_id)
        client = Jellyfin(BASE, token, user_id)
        client.verify_identity()
        client.library()
        actual = client.read_progress(record["item"]).get("PlaybackPositionTicks", 0)
        if abs(actual - ticks) > 100:
            raise ProbeError("Listening position lost/crossed after Jellyfin process restart")
    print("Individual BookPlayer progress persisted through actual Jellyfin container restart")


def main():
    try:
        if os.environ.get("BOOKS_DISPOSABLE_CI") != "true":
            raise ProbeError("Requires BOOKS_DISPOSABLE_CI=true and isolated Docker on port 18096")
        if sys.argv[1:] == ["--check-restart"]:
            verify_after_restart()
            return 0
        if sys.argv[1:]:
            raise ProbeError("Invalid disposable integration mode")
        admin, password = bootstrap()
        provision_books(password)
        alice_id, bob_id = add_listeners(admin)
        alice = Jellyfin(BASE, pair_with_quick_connect(admin, alice_id), alice_id)
        bob = Jellyfin(BASE, pair_with_quick_connect(admin, bob_id), bob_id)
        alice_client, book_id, a_formats, a_download = check_books(alice_id, alice.token)
        bob_client, bob_book, b_formats, b_download = check_books(bob_id, bob.token)
        if book_id != bob_book or a_formats != b_formats or a_download != b_download:
            raise ProbeError("Household accounts disagree about audiobook catalog/download")
        check_personal_progress(alice_client, bob_client, book_id, admin)
        state = Path(os.environ["BOOKS_TEST_ROOT"]) / "books-state" / "progress-fixture.json"
        state.write_text(json.dumps({"alice": alice_id, "bob": bob_id, "item": book_id}), encoding="ascii")
        state.chmod(0o600)
    except (KeyError, ValueError, OSError, ProbeError) as error:
        print(f"BookPlayer live contract failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
