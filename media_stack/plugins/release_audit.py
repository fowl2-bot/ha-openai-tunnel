#!/usr/bin/env python3
"""Offline pre-release source-attestation gate; independent of unit-test success.

This checks consistency of provenance/manifest/source, NOT DLL reproducibility,
a successful Nix build, real browser injection denial or a signed upstream.
"""
import hashlib
import json
from pathlib import Path
import sys
import zipfile


class ReleaseBlocked(ValueError):
    pass


def digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def check_je_attestation(manifest: Path, patch: Path, bundle: Path) -> dict:
    catalog = json.loads(manifest.read_text(encoding='utf-8'))
    je = [p for p in catalog['plugins'] if p.get('slug') == 'jellyfin-enhanced']
    if len(je) != 1:
        raise ReleaseBlocked('Missing or duplicate JE manifest entry')
    entry = je[0]
    if entry.get('web_injection') is not False or entry.get('variant') != 'reviewed-server-only':
        raise ReleaseBlocked('JE must be server-only, never browser injection')
    if digest(bundle.read_bytes()) != entry.get('sha256'):
        raise ReleaseBlocked('Bundled JE archive differs from pinned manifest SHA256')
    with zipfile.ZipFile(bundle) as archive:
        if set(archive.namelist()) != {'Jellyfin.Plugin.JellyfinEnhanced.dll',
                                     'meta.json', 'source-provenance.json'}:
            raise ReleaseBlocked('Unexpected JE ZIP entries')
        provenance = json.loads(archive.read('source-provenance.json'))
        dll = archive.read('Jellyfin.Plugin.JellyfinEnhanced.dll')
    if provenance.get('assembly_sha256') != digest(dll):
        raise ReleaseBlocked('JE assembly does not match provenance')
    if provenance.get('upstream_commit') != entry.get('source_commit'):
        raise ReleaseBlocked('JE source commit differs from pinned manifest')
    if provenance.get('source_patch_sha256') != digest(patch.read_bytes()):
        raise ReleaseBlocked('JE artifact predates current hardened source patch; rebuild and reattest')
    return {'je_patch_sha256': provenance['source_patch_sha256'], 'je_bundle_sha256': entry['sha256']}


def main() -> int:
    stack = Path(__file__).resolve().parent.parent
    try:
        result = check_je_attestation(stack / 'plugins/manifest.json',
                                      stack / 'sso/experience/patch_je_server_only.py',
                                      stack / 'plugins/vendor/je-server-only-12.16.0.0.zip')
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f'RELEASE BLOCKED (offline JE attestation): {exc}', file=sys.stderr)
        return 1
    print('JE source provenance consistency: PASS', result)
    print('Nix/Docker/WebKit and independent binary reproducibility remain UNVERIFIED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
