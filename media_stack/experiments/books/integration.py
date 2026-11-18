#!/usr/bin/env python3
"""A disposable Jellyfin 12 server / BookPlayer HTTP integration test.

Invoked only for a fresh throwaway Docker instance, never against HAOS. Uses
its setup wizard to create a test admin, books library, and non-admin listener,
then performs the same native Quick Connect + downloads as BookPlayer 2026.
"""
import http.client
import json
import os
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
    api("POST", "/Startup/User", {"Name": "Test Administrator", "Password": password}, expected=(200, 204))
    api("POST", "/Startup/RemoteAccess", {"EnableRemoteAccess": False, "EnableAutomaticPortMapping": False}, expected=(200, 204))
    api("POST", "/Startup/Complete", expected=(200, 204))
    result, _ = api("POST", "/Users/AuthenticateByName", {"Username": "Test Administrator", "Pw": password})
    token = result["AccessToken"]
    if not token:
        raise ProbeError("No admin login after startup")
    return token


def add_library(admin):
    params = urlencode({"name": "Audiobooks", "collectionType": "books", "paths": "/media/media-stack/audiobooks", "refreshLibrary": "true"})
    api("POST", "/Library/VirtualFolders?" + params, {"LibraryOptions": {}}, token=admin, expected=(200, 204))
    folders, _ = api("GET", "/Library/VirtualFolders", token=admin)
    matches = [folder for folder in folders if folder.get("Name") == "Audiobooks"]
    if len(matches) != 1 or "/media/media-stack/audiobooks" not in matches[0].get("Locations", []):
        raise ProbeError("New Books library is not mapped to the intended read-only media path")
    # Jellyfin 12's create-with-refresh endpoint may run before its library
    # monitor discovers the folder. Explicit scan also exercises the real API.
    api("POST", "/Library/Refresh", token=admin, expected=(200, 204))
    viewer, _ = api("POST", "/Users/New", {"Name": "BookPlayer Test Listener", "Password": secrets.token_urlsafe(36)}, token=admin)
    if viewer.get("Policy", {}).get("IsAdministrator") is not False:
        raise ProbeError("Native playback account is admin or missing policy")
    return viewer["Id"]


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
    for _ in range(70):
        books = client.books(library["Id"])
        if len([item for item in books if client.usable_item(item)]) >= 2:
            break
        time.sleep(2)
    playable = [item for item in books if client.usable_item(item)]
    if len(playable) < 2:
        # Failure-only, read-only diagnostics; never include titles, paths, tokens.
        unfiltered, _ = api("GET", "/Items?" + urlencode({
            "ParentId": library["Id"], "IsRecursive": "true"}), token=token)
        available_types = sorted({str(item.get("Type")) for item in unfiltered.get("Items", [])})
        raise ProbeError(f"Expected M4B + MP3 audiobooks; playable={len(playable)} book_items={len(books)} "
                         f"total_items={unfiltered.get('TotalRecordCount')} item_types={available_types}")
    formats = set()
    with_chapters = False
    for item in playable:
        source = (item.get("MediaSources") or [{}])[0]
        container = str(source.get("Container") or item.get("Path", "").rsplit(".", 1)[-1]).lower()
        formats.add(container)
        if container == "m4b":
            names = [c.get("Name") for c in item.get("Chapters") or []]
            if names != ["Opening", "Middle", "Finale"]:
                raise ProbeError(f"Jellyfin 12 did not preserve three synthetic M4B chapters (count={len(names)})")
            with_chapters = True
    if not {"mp3", "m4b"}.issubset(formats) or not with_chapters:
        raise ProbeError("Jellyfin did not expose both MP3 and chaptered M4B")
    checked = client.verify_download(next(item["Id"] for item in playable if str((item.get("MediaSources") or [{}])[0].get("Container")).lower() == "m4b"))
    item = playable[0]
    initial = client.read_progress(item["Id"])
    if initial.get("PlaybackPositionTicks", 0) not in (0, None):
        raise ProbeError("Disposable account unexpectedly had listening progress")
    os.environ["BOOKS_DISPOSABLE_WRITE_TEST"] = "true"
    try:
        client.push_progress(item["Id"], 25000000, 27.7)
    finally:
        os.environ.pop("BOOKS_DISPOSABLE_WRITE_TEST", None)
    progress = client.read_progress(item["Id"])
    if abs(progress.get("PlaybackPositionTicks", 0) - 25000000) > 100:
        raise ProbeError("Jellyfin did not persist BookPlayer-style UserData progress")
    print(json.dumps({"result": "passed", "account": "non-admin native Quick Connect", "library": "books",
                      "formats": sorted(formats), "m4b_chapters": 3, "nonadmin_download": checked,
                      "progress_roundtrip_ticks": progress["PlaybackPositionTicks"]}, indent=2))


def main():
    try:
        if os.environ.get("BOOKS_DISPOSABLE_CI") != "true":
            raise ProbeError("Requires BOOKS_DISPOSABLE_CI=true and isolated Docker on port 18096")
        admin = bootstrap()
        viewer = add_library(admin)
        token = pair_with_quick_connect(admin, viewer)
        check_books(viewer, token)
    except (KeyError, ValueError, OSError, ProbeError) as error:
        print(f"BookPlayer live contract failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
