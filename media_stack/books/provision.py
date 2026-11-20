#!/usr/bin/env python3
"""Opt-in, additive Jellyfin Books library provisioning for BookPlayer.

Runs inside the SSO preview's root-only startup configurator, AFTER the
standard Jellyfin/Arrsenal setup. No media imported, retagged, or downloaded.
Existing user-managed Jellyfin libraries are never adopted or rewritten.
"""
import http.client
import json
import os
from pathlib import Path
import stat
import sys
from urllib.parse import urlencode

LIBRARY_NAME = "Audiobooks"
COLLECTION_TYPE = "books"
DEFAULT_MEDIA_ROOT = Path("/media/media-stack")
DATA = Path(os.environ.get("MEDIA_STACK_DATA_DIR", "/data"))
MEDIA_ROOT = Path(os.environ.get("MEDIA_STACK_MEDIA_ROOT", str(DEFAULT_MEDIA_ROOT)))
PASSWORD = DATA / "internal/jellyfin.admin-password"
AUTH = 'MediaBrowser Client="Media Stack", Device="Books Provisioning", DeviceId="media-stack-books", Version="1.0"'
MAX_RESPONSE = 128 * 1024


class BooksError(RuntimeError):
    pass


def books_enabled(options_path=None) -> bool:
    """Off by default, strict Supervisor bool; applies only to the SSO preview."""
    if options_path is None:
        options_path = DATA / "options.json"
    if not options_path.exists():
        return False
    if options_path.is_symlink() or not options_path.is_file():
        raise BooksError("Unsafe Supervisor options path")
    raw = json.loads(options_path.read_text(encoding="utf-8"))
    value = raw.get("audiobooks", False)
    if type(value) is not bool:
        raise BooksError("audiobooks option must be a boolean")
    return value


def checked_media_directory(root: Path, *, create: bool, manage_ownership=True) -> Path:
    """Refuse symlinks/foreign data; never chmod/chown an existing directory."""
    if not root.is_absolute() or root in (Path("/"), Path("/media")):
        raise BooksError("Media root must be an absolute media folder")
    if root.is_symlink() or not root.is_dir():
        raise BooksError("Media root is missing or is not a real directory")
    for parent in (root, *root.parents):
        if parent.is_symlink():
            raise BooksError("Symlink in audiobook media path")
    path = root / "audiobooks"
    if path.is_symlink():
        raise BooksError("Refusing symlinked audiobook directory")
    if path.exists():
        if not path.is_dir():
            raise BooksError("Existing audiobook path is not a directory")
        return path
    if create:
        # This is the only media filesystem write performed by provisioning.
        # The launcher already verified the mounted persistent media volume.
        path.mkdir(mode=0o775)
        if manage_ownership and os.geteuid() == 0:
            os.chown(path, 0, 2100)  # HAOS 'media' group; newly created dir only
        path.chmod(0o2775)
    return path


def normalize_paths(locations):
    if not isinstance(locations, list) or not all(isinstance(x, str) for x in locations):
        raise BooksError("Unexpected Jellyfin virtual-folder locations")
    return [os.path.normpath(location) for location in locations]


def _list_virtual_folders(request):
    """Validate API listing on both initial discovery and post-create verification."""
    folders = request("GET", "/Library/VirtualFolders")
    if not isinstance(folders, list) or not all(isinstance(item, dict) for item in folders):
        raise BooksError("Malformed Jellyfin virtual-folder listing")
    return folders


def ensure_books_library(root: Path, request, *, manage_ownership=True, jellyfin_root=None) -> str:
    """Create if absent, idempotent if exact; refuse collisions and ambiguous state.

    request(method, path, payload=None, expected=(200,)) must use a trusted
    root-owned Jellyfin administrator session. It must return decoded JSON,
    not expose credentials and not perform arbitrary remote requests.
    """
    path = checked_media_directory(root, create=False, manage_ownership=manage_ownership)
    server_path = ((jellyfin_root if jellyfin_root is not None else root) / "audiobooks")
    if not server_path.is_absolute():
        raise BooksError("Invalid Jellyfin library path")
    folders = _list_virtual_folders(request)
    matching = []
    for folder in folders:
        if not isinstance(folder, dict):
            raise BooksError("Malformed Jellyfin virtual-folder entry")
        locations = normalize_paths(folder.get("Locations", []))
        name = folder.get("Name", "")
        if not isinstance(name, str):
            raise BooksError("Malformed Jellyfin virtual-folder name")
        if name.casefold() == LIBRARY_NAME.casefold():
            matching.append((folder, locations))
        elif str(server_path) in locations:
            raise BooksError("Audiobook path is already managed by a different library")
    if matching:
        if len(matching) != 1:
            raise BooksError("Duplicate Audiobooks libraries require manual reconciliation")
        folder, locations = matching[0]
        if (folder.get("Name") != LIBRARY_NAME or
            str(folder.get("CollectionType", "")).lower() != COLLECTION_TYPE or
            locations != [str(server_path)]):
            raise BooksError("Existing Audiobooks library differs; refusing to overwrite")
        if not path.exists():
            # A matching persistent Jellyfin library can survive a user deleting
            # its empty backing directory. Restore only the missing directory;
            # never change the user's collection or existing media permissions.
            checked_media_directory(root, create=True, manage_ownership=manage_ownership)
            return "existing Books library preserved; missing folder restored"
        return "existing Books library preserved"
    checked_media_directory(root, create=True, manage_ownership=manage_ownership)
    params = urlencode({"name": LIBRARY_NAME, "collectionType": COLLECTION_TYPE,
                        "paths": str(server_path), "refreshLibrary": "false"})
    request("POST", "/Library/VirtualFolders?" + params, payload={"LibraryOptions": {}}, expected=(200, 204))
    folders = _list_virtual_folders(request)
    matches = [f for f in folders if f.get("Name") == LIBRARY_NAME]
    if (len(matches) != 1 or str(matches[0].get("CollectionType", "")).lower() != COLLECTION_TYPE or
        normalize_paths(matches[0].get("Locations", [])) != [str(server_path)]):
        raise BooksError("Jellyfin did not confirm the new Books library")
    request("POST", "/Library/Refresh", expected=(200, 204))
    return "new Books library initialized"


class LocalJellyfin:
    """Only loopback port 8096. Alternate port allowed for disposable CI only."""
    def __init__(self, password_path=PASSWORD):
        self.port = 8096
        if os.environ.get("BOOKS_DISPOSABLE_CI") == "true":
            self.port = int(os.environ.get("MEDIA_STACK_BOOKS_TEST_PORT", "8096"))
        if not 1 <= self.port <= 65535:
            raise BooksError("Invalid Jellyfin local port")
        info = password_path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077:
            raise BooksError("Unsafe administrator credential file")
        password = password_path.read_text(encoding="utf-8").rstrip("\n")
        if not 16 <= len(password) <= 512:
            raise BooksError("Missing or invalid administrator credentials")
        response = self._request("POST", "/Users/AuthenticateByName", payload={"Username": "admin", "Pw": password})
        self.token = response.get("AccessToken", "")
        user = response.get("User") or {}
        if len(self.token) < 20 or user.get("Policy", {}).get("IsAdministrator") is not True:
            raise BooksError("Unverified Jellyfin administrator session")

    def _request(self, method, path, payload=None, expected=(200,)):
        if method not in ("GET", "POST") or not path.startswith("/") or path.startswith("//"):
            raise BooksError("Invalid local Jellyfin request")
        auth = AUTH + (f', Token="{self.token}"' if getattr(self, "token", None) else "")
        headers = {"Authorization": auth, "Accept": "application/json"}
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            raw = response.read(MAX_RESPONSE + 1)
            if response.status not in expected or len(raw) > MAX_RESPONSE:
                # No URL query, credential or returned body ever logged.
                raise BooksError(f"Jellyfin Books API {method} {path.split('?',1)[0]} HTTP {response.status}")
            return json.loads(raw) if raw else None
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise BooksError("Jellyfin Books API unavailable or invalid") from error
        finally:
            connection.close()

    def __call__(self, method, path, payload=None, expected=(200,)):
        return self._request(method, path, payload=payload, expected=expected)


def main():
    if os.environ.get("MEDIA_STACK_SSO_PROTOTYPE") != "true":
        raise BooksError("Books provisioning is available only in the SSO preview")
    if not books_enabled():
        print("Jellyfin Books library not selected", flush=True)
        return
    # Do not let a test-only alternate media root leak into production.
    if MEDIA_ROOT != DEFAULT_MEDIA_ROOT and os.environ.get("BOOKS_DISPOSABLE_CI") != "true":
        raise BooksError("Unexpected media root")
    # Check path before opening private administrator credentials.
    checked_media_directory(MEDIA_ROOT, create=False)
    server_root = MEDIA_ROOT
    if os.environ.get("BOOKS_DISPOSABLE_CI") == "true":
        server_root = Path(os.environ.get("MEDIA_STACK_BOOKS_TEST_MAPPED_ROOT", str(MEDIA_ROOT)))
    result = ensure_books_library(MEDIA_ROOT, LocalJellyfin(), jellyfin_root=server_root)
    print(f"Jellyfin: {result}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (BooksError, OSError, ValueError, KeyError) as exc:
        print(f"Jellyfin Books provisioning: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
