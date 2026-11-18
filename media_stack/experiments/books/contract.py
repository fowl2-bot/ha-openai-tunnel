#!/usr/bin/env python3
"""Read-only BookPlayer/Jellyfin 12 API compatibility probe.

No HAOS changes, no credentials in URLs or exception messages. Requires a
non-admin Jellyfin session: JELLYFIN_URL, JELLYFIN_TOKEN, JELLYFIN_USER_ID.
Synthetic/controlled tests may explicitly opt in to modifying progress.
"""
import argparse
import http.client
import json
import os
import re
from urllib.parse import urlencode, urlsplit

ITEM_ID = re.compile(r"^[a-fA-F0-9-]{32,36}$")


class ProbeError(RuntimeError):
    pass


class Jellyfin:
    def __init__(self, url: str, token: str, user_id: str, *, allow_http=False):
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ProbeError("Invalid Jellyfin server URL")
        if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1") and not allow_http:
            raise ProbeError("Non-loopback Jellyfin credentials require HTTPS")
        if not isinstance(token, str) or not token or any(c in token for c in '"\r\n'):
            raise ProbeError("Missing or unsafe Jellyfin access token")
        if not ITEM_ID.fullmatch(user_id):
            raise ProbeError("Invalid Jellyfin user ID")
        self.url, self.token, self.user_id = parsed, token, user_id

    def request(self, method: str, path: str, *, data=None, expect=(200,), range_header=None, auth=True):
        if not path.startswith("/") or path.startswith("//") or ".." in path or "\n" in path:
            raise ProbeError("Invalid local API path")
        prefix = self.url.path.rstrip("/")
        full_path = prefix + path
        headers = {"Accept": "application/json", "Authorization":
            'MediaBrowser Client="BookPlayer", Device="BookPlayer contract test", DeviceId="bookplayer-contract-ci", Version="1.0"' +
            (f', Token="{self.token}"' if auth else "")}
        if range_header:
            headers["Range"] = range_header
        payload = None if data is None else json.dumps(data).encode("utf-8")
        if payload is not None:
            headers["Content-Type"] = "application/json"
        conn_type = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
        conn = conn_type(self.url.hostname, self.url.port, timeout=15)
        try:
            conn.request(method, full_path, payload, headers)
            response = conn.getresponse()
            # Bound allocations, even if a malicious server returns gigabytes.
            body = response.read(32 if range_header else 1024 * 1024 + 1)
            if len(body) > 1024 * 1024 or response.status not in expect:
                raise ProbeError(f"Jellyfin {method} {path.split('?',1)[0]} returned HTTP {response.status} or oversized body")
            return response.status, body
        except (OSError, http.client.HTTPException) as exc:
            raise ProbeError(f"Jellyfin {method} {path.split('?',1)[0]} unreachable") from exc
        finally:
            conn.close()

    def json(self, method, path, **kwargs):
        _, body = self.request(method, path, **kwargs)
        try:
            return json.loads(body)
        except (ValueError, UnicodeError) as exc:
            raise ProbeError(f"Jellyfin {method} {path.split('?',1)[0]} did not return JSON") from exc

    def verify_identity(self):
        user = self.json("GET", "/Users/Me")
        if user.get("Id", "").replace("-", "").lower() != self.user_id.replace("-", "").lower():
            raise ProbeError("Jellyfin token belongs to a different user")
        if user.get("Policy", {}).get("IsAdministrator") is not False:
            raise ProbeError("Playback token is not confirmed non-administrator")
        return user

    def library(self, name="Audiobooks"):
        views = self.json("GET", "/Users/" + self.user_id + "/Views")
        matches = [v for v in views.get("Items", []) if v.get("Name") == name]
        if len(matches) != 1 or matches[0].get("CollectionType", "books").lower() != "books":
            raise ProbeError("Expected exactly one Books library visible to playback user")
        return matches[0]

    def books(self, library_id):
        if not ITEM_ID.fullmatch(library_id):
            raise ProbeError("Invalid library ID")
        query = urlencode({"ParentId": library_id, "IsRecursive": "true", "IncludeItemTypes": "AudioBook",
                           "Fields": "MediaSources,Chapters,Path", "EnableUserData": "true"})
        response = self.json("GET", "/Items?" + query)
        items = response.get("Items")
        if not isinstance(items, list):
            raise ProbeError("Malformed Jellyfin items response")
        return items

    @staticmethod
    def usable_item(item):
        sources = item.get("MediaSources") or []
        ticks = item.get("RunTimeTicks") or (sources[0].get("RunTimeTicks") if sources else None)
        container = (sources[0].get("Container") if sources else None) or str(item.get("Path") or "").rsplit(".", 1)[-1]
        return (item.get("Type") == "AudioBook" and ITEM_ID.fullmatch(item.get("Id", "")) and
                isinstance(ticks, int) and ticks > 0 and container.lower() in ("m4b", "mp3", "m4a", "aac", "flac", "ogg"))

    def verify_download(self, item_id):
        if not ITEM_ID.fullmatch(item_id):
            raise ProbeError("Invalid audiobook ID")
        path = "/Items/" + item_id + "/Download"
        status, contents = self.request("GET", path, expect=(200, 206), range_header="bytes=0-31")
        if not contents:
            raise ProbeError("Empty audiobook download")
        # Do not try to exercise media downloading with an unauthenticated token beyond
        # verifying that Jellyfin enforces credentials for the native endpoint.
        unauth_status, _ = self.request("GET", path, expect=(401, 403), range_header="bytes=0-31", auth=False)
        return {"download_http": status, "unauthenticated_http": unauth_status}

    def push_progress(self, item_id, ticks, percent):
        """Mutates *only* disposable, explicitly opted-in test data."""
        if not ITEM_ID.fullmatch(item_id) or not isinstance(ticks, int) or ticks < 0 or not 0 <= percent <= 100:
            raise ProbeError("Invalid playback progress")
        if os.environ.get("BOOKS_DISPOSABLE_WRITE_TEST") != "true":
            raise ProbeError("Progress writes require disposable BOOKS_DISPOSABLE_WRITE_TEST=true")
        return self.json("POST", f"/UserItems/{item_id}/UserData", data={
            "PlaybackPositionTicks": ticks, "PlayedPercentage": percent,
        })

    def read_progress(self, item_id):
        if not ITEM_ID.fullmatch(item_id):
            raise ProbeError("Invalid audiobook ID")
        return self.json("GET", f"/UserItems/{item_id}/UserData")


def main():
    parser = argparse.ArgumentParser(description="Audit a *non-admin* BookPlayer/Jellyfin audiobook session; read-only")
    parser.add_argument("--library", default="Audiobooks")
    parser.add_argument("--allow-http", action="store_true", help="Only on trusted private networks; HTTP reveals bearer tokens")
    args = parser.parse_args()
    try:
        client = Jellyfin(os.environ["JELLYFIN_URL"], os.environ["JELLYFIN_TOKEN"],
                          os.environ["JELLYFIN_USER_ID"], allow_http=args.allow_http)
        user = client.verify_identity()
        library = client.library(args.library)
        items = client.books(library["Id"])
        usable = [item for item in items if client.usable_item(item)]
        checked = [client.verify_download(item["Id"]) for item in usable[:2]]
        print(json.dumps({"user": user.get("Name"), "library": library["Name"],
                          "books_found": len(items), "books_playable": len(usable), "download_checks": checked}, indent=2))
        if not usable:
            raise ProbeError("No playable audiobooks found in the chosen library")
    except (KeyError, ProbeError) as exc:
        parser.exit(1, "BookPlayer contract failed: " + ("missing required environment variable" if isinstance(exc, KeyError) else str(exc)) + "\n")


if __name__ == "__main__":
    main()
