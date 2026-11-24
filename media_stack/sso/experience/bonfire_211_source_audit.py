#!/usr/bin/env python3
"""Read-only audit of pinned public Bonfire 2.1.1 profile/account behavior.

Usage: python3 bonfire_211_source_audit.py /path/to/Bonfire-v2.1.1
No download, server installation, accounts, API calls or side effects.
"""
import hashlib
import zipfile
from pathlib import Path
import subprocess
import sys

TAG = "ad536d51295c5f5c970dbfd0c24ee82fb87572c0"
HASHES = {
    "Controllers/ProfilesController.Accounts.cs": "10c5d6853b2a9ec42f606492ab1a4046841044e6a919eeee8fa30a093ecafa32",
    "Controllers/ProfilesController.cs": "8c3bf052a122f6c4a63ce8beba0fc908e36787bed0cd100bf23dbe8c846c241d",
    "Controllers/ProfilesBaseController.cs": "8ed7399335eb8dc20ec8d163cece456f67148c99880c0031c620e0ece2aab0af",
    "Configuration/LinkedAccounts.cs": "e324b5dc1aaa462ee502d1e940e27693ecdefc5aedb9a8d7b8045d419384dd15",
    "docs/developer-api.md": "101bb5e500e326991914197f0e4cb9c0b28285fdf7f42cfc64ee484c5b28d563",
    "Web/profiles.js": "9b136e14659d9f79b70b4d7c1f20ca1a23b90ce2316388001330575908c6a8e7",
}


class AuditError(Exception):
    pass


def need(condition, why):
    if not condition:
        raise AuditError(why)


def route(source, name):
    """Select an annotated controller route, ending at the next route."""
    marker = '[HttpPost("' + name + '")]'
    need(source.count(marker) == 1, "route missing or ambiguous: " + name)
    a = source.index(marker)
    b = source.find("\n        [Http", a + len(marker))
    return source[a:b if b >= 0 else None]


def audit(path):
    actual = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"],
        check=True, text=True, capture_output=True).stdout.strip()
    need(actual == TAG, "wrong Bonfire commit: " + actual)
    files = {}
    for relative, digest in HASHES.items():
        raw = (path / relative).read_bytes()
        need(hashlib.sha256(raw).hexdigest() == digest,
             "source digest changed: " + relative)
        files[relative] = raw.decode("utf-8")

    account = files["Controllers/ProfilesController.Accounts.cs"]
    controller = files["Controllers/ProfilesController.cs"]
    base = files["Controllers/ProfilesBaseController.cs"]
    links = files["Configuration/LinkedAccounts.cs"]
    web = files["Web/profiles.js"]
    docs = files["docs/developer-api.md"]

    for name in ("accounts/links/add", "admin/links"):
        body = route(account, name)
        need("live.LinkedAccounts.Add(new LinkedAccount" in body,
             "link does not persist existing ID: " + name)
        need("Plugin.Instance?.SaveConfiguration();" in body,
             "link not persisted: " + name)
        for unsafe in ("ChangePasswordCompat(", "RevokeUserTokens(",
                       "UpdatePolicyAsync(", "AuthenticateDirect(",
                       "UpdateUserAsync(", "_sessionManager.Logout("):
            need(unsafe not in body, "link account mutates Jellyfin: " + unsafe)
    need("PasswordMatchesAsync(account, request.Password!)" in
         route(account, "accounts/links/add"), "password consent omitted")
    need("RequireAdministrator(" in route(account, "admin/links"),
         "admin credential check missing")
    convert = route(account, "admin/make-profile")
    for important in ("request.UserId", "ChangePasswordCompat(",
                      "RevokeUserTokens(", "policy.IsHidden = true",
                      "KeepAccountOnDelete = !request.DeleteWithProfile"):
        need(important in convert, "conversion changed: " + important)

    for important in ("AlreadyHereMessage", "ProfileMessage",
                      "if (isAdministrator && string.IsNullOrEmpty(row?.PinHash))"):
        need(important in links, "link policy changed: " + important)
    need("linkedAccounts.TryGetValue(targetId, out var linkedIsAdmin)" in base,
         "linked account target not selectable")
    native_switch = route(controller, "switch")
    for important in ("AuthenticateDirect(authRequest)",
                      "ActiveProfileToken = session.AccessToken",
                      "if (request.EndPreviousSession)"):
        need(important in native_switch, "switch semantics changed: " + important)
    need("if (targetUser != null && mapping.KeepAccountOnDelete)" in
         route(controller, "delete"), "account preservation changed")
    need("const key = p.isLinked" in web and
         "this.showAddedAccount(profile)" in web,
         "Web switcher no longer handles linked accounts")
    need("doesn't show added accounts." in docs and
         "moonfin" in docs, "separate native beta picker caveat changed")

    print("PASS exact v2.1.1 tag and six source SHA256 pins")
    print("PASS linked-account routes do not directly mutate native password/session")
    print("PASS conversion rotates password and revokes existing sessions")
    print("PASS linked admin PIN restrictions and Web/native picker differences")
    print("PASS browser switch emits real native Jellyfin token")
    print("LIMIT released ZIP, live Jellyfin account/history and browser path UNTESTED")


def audit_zip(path):
    raw = path.read_bytes()
    need(len(raw) == 2745978, "wrong v2.1.1 release ZIP size")
    need(hashlib.sha256(raw).hexdigest() ==
         "77c72c047048a404f978127d55f51f69db8aeaa6ec2099ddd8a569f464ead6be",
         "released asset SHA256 mismatch (GitHub release metadata)")
    need(hashlib.md5(raw).hexdigest() ==
         "90c49d622a79a25539db6c8a24ed7991",
         "released asset manifest MD5 mismatch")
    with zipfile.ZipFile(path) as release:
        need(release.namelist() == ["Jellyfin.Profiles.dll"],
             "unexpected plugin ZIP entries")
        need(release.getinfo("Jellyfin.Profiles.dll").file_size == 5297152,
             "unexpected plugin DLL size")
        need(release.testzip() is None, "plugin ZIP CRC failed")
    print("PASS published Bonfire v2.1.1 ZIP SHA256, manifest MD5, DLL entry and ZIP CRC")
    print("LIMIT released DLL was NOT executed or provenance-rebuilt from tag")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("Usage: bonfire_211_source_audit.py /pinned/Bonfire/source [official-zip]")
    try:
        audit(Path(sys.argv[1]))
        if len(sys.argv) == 3:
            audit_zip(Path(sys.argv[2]))
    except (AuditError, OSError, subprocess.CalledProcessError) as ex:
        sys.exit("FAIL: " + str(ex))
