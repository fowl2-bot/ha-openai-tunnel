#!/usr/bin/env python3
"""Deterministic, source-attested Jellyfin Enhanced *server-only* ZIP builder.

Source is pinned to n00bcodr/Jellyfin-Enhanced commit 321701a... and patched
with our fail-closed source transforms. This packaging tool does NOT accept an
unreviewed upstream ZIP, and creates no scripts or browser assets.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import zipfile
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'sso/experience'))
from clr_assets import audit_server_only

PINNED_SOURCE = '321701aeb2f27eee5d9514a8ec8ce87b90074247'
PINNED_PATCH = '35392ddd81623dea215c081cbed9a9211868835613544b1517dbcf459fe25309'
PINNED_ASSEMBLY = '2ebf8acd8a78bc0455f75500513729a01143ebd5b89a18e8405fec399ad1753f'
PLUGIN_DLL = 'Jellyfin.Plugin.JellyfinEnhanced.dll'
METADATA = {'category': 'General', 'name': 'Jellyfin Enhanced',
            'guid': 'f69e946a-4b3c-4e9a-8f0a-8d7c1b2c4d9b',
            'version': '12.16.0.0', 'targetAbi': '12.0.0.0',
            'description': 'Reviewed server-only build: no injected Jellyfin Web scripts',
            'autoUpdate': False, 'status': 'Active'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pack(assembly: bytes, patch_source: bytes, provenance: dict) -> bytes:
    if (sha(assembly) != PINNED_ASSEMBLY or sha(patch_source) != PINNED_PATCH or
        provenance.get('variant') != 'media-stack-server-only-ci-not-production' or
        provenance.get('upstream_commit') != PINNED_SOURCE or
        provenance.get('assembly_sha256') != PINNED_ASSEMBLY or
        provenance.get('source_patch_sha256') != PINNED_PATCH):
        raise ValueError('Unreviewed or unpinned Jellyfin Enhanced binary/source patch')
    # Exact source provenance is necessary but insufficient: also validate
    # *compiled CLR metadata* contains no browser JS/HTML and retains the
    # server-required JSON resource vocabulary.
    audit_server_only(assembly, require_json=True)
    artifact_provenance = {
        'upstream': 'n00bcodr/Jellyfin-Enhanced',
        'upstream_commit': PINNED_SOURCE,
        'source_patch_sha256': PINNED_PATCH,
        'assembly_sha256': PINNED_ASSEMBLY,
        'variant': 'media-stack-server-only; web endpoints and injection removed',
    }
    from io import BytesIO
    buf = BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in (
            (PLUGIN_DLL, assembly),
            ('meta.json', (json.dumps(METADATA, sort_keys=True, separators=(',', ':')) + '\n').encode()),
            ('source-provenance.json', (json.dumps(artifact_provenance, sort_keys=True, separators=(',', ':')) + '\n').encode()),
        ):
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (0o100644 << 16)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry._compresslevel = 9
            archive.writestr(entry, data)
    return buf.getvalue()


def read_regular(path: Path, limit: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, 'rb') as f:
        state = os.fstat(f.fileno())
        if not stat.S_ISREG(state.st_mode) or state.st_nlink != 1 or state.st_size > limit:
            raise ValueError('Unsafe or oversized JE attestation input')
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('Oversized JE attestation input')
    return raw


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--assembly', type=Path, required=True)
    parser.add_argument('--provenance', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    patch_source = Path(__file__).resolve().parent.parent / 'sso/experience/patch_je_server_only.py'
    binary = pack(read_regular(args.assembly, 32 * 1024 * 1024),
                  read_regular(patch_source, 256 * 1024),
                  json.loads(read_regular(args.provenance, 16 * 1024)))
    if args.verify:
        if args.output.is_symlink() or read_regular(args.output, 32 * 1024 * 1024) != binary:
            raise ValueError('Reviewed JE bundle does not match CI-built binary or provenance')
    else:
        # No implicit rewrite: Nix source artifacts must be immutable once pinned.
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
        fd = os.open(args.output, flags, 0o600)
        with os.fdopen(fd, 'wb') as output:
            output.write(binary)
            output.flush()
            os.fsync(output.fileno())
    print('Pinned server-only JE package SHA256:', sha(binary))


if __name__ == '__main__':
    main()
