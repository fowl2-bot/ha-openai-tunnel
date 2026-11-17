#!/usr/bin/env python3
"""Narrow compatibility adaptation for Arrsenal and Jellyfin 12.

Jellyfin 12 disables X-Emby-Authorization/X-Emby-Token by default.
Use Authorization: MediaBrowser ... for both login and subsequent API calls.
Fail closed if the pinned upstream source changes unexpectedly. The changes
should be contributed upstream instead of maintaining a long-lived patch.

Reference: https://github.com/jellyfin/jellyfin-plugin-ldapauth/issues/233
"""
from pathlib import Path
import sys


def apply(src: str) -> str:
    old_identity = 'WithHeader("X-Emby-Authorization", authHeader)'
    if src.count(old_identity) != 2:
        raise ValueError("Expected two Jellyfin legacy identity headers in pinned Arrsenal")
    src = src.replace(old_identity, 'WithHeader("Authorization", authHeader)')

    old_token = 'authed := NewClient(t.URL, token, "X-Emby-Token")'
    new_token = (
        'authed := NewClient(t.URL, "", "").'
        'WithHeader("Authorization", authHeader+", Token=\\\""+token+"\\\"").'
        'WithRedaction(token)'
    )
    if src.count(old_token) != 1:
        raise ValueError("Expected one Jellyfin legacy API-token client in pinned Arrsenal")
    return src.replace(old_token, new_token)


def adapt_mock_test(src: str) -> str:
    # Upstream's unit fixture requires the legacy header. In our CI, require
    # the new standards-compatible Authorization header instead.
    old = 'r.Header.Get("X-Emby-Authorization") == ""'
    new = '!strings.HasPrefix(r.Header.Get("Authorization"), "MediaBrowser Client=")'
    if src.count(old) != 1:
        raise ValueError("Expected one legacy header assertion in pinned upstream test")
    return src.replace(old, new)


def main() -> None:
    if len(sys.argv) not in (2, 3):
        raise SystemExit("Usage: patch_jellyfin12.py jellyfin.go [jellyfin_test.go]")
    path = Path(sys.argv[1])
    path.write_text(apply(path.read_text(encoding="utf-8")), encoding="utf-8")
    if len(sys.argv) == 3:
        test_path = Path(sys.argv[2])
        test_path.write_text(adapt_mock_test(test_path.read_text(encoding="utf-8")), encoding="utf-8")
    print("Applied Jellyfin 12 Authorization: MediaBrowser compatibility changes")


if __name__ == "__main__":
    main()
