#!/usr/bin/env python3
"""Deterministic, source-attested Jellyfin Enhanced *server-only* ZIP builder.

Source is pinned to n00bcodr/Jellyfin-Enhanced commit 321701a... and patched
with our fail-closed source transforms. This packaging tool does NOT accept an
unreviewed upstream ZIP, and creates no scripts or browser assets.
"""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

PINNED_SOURCE = '321701aeb2f27eee5d9514a8ec8ce87b90074247'
PINNED_PATCH = 'e4de9f5983bf7709f9f090c88c7b9baa89e49e8a193d2c086e107392ab424be1'
PINNED_ASSEMBLY = 'ecd9450457007f7463cc475ac5cbe1dd6d36a90151a83ad58daba5bc38455101'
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--assembly', type=Path, required=True)
    parser.add_argument('--provenance', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    patch_source = Path(__file__).resolve().parent.parent / 'sso/experience/patch_je_server_only.py'
    binary = pack(args.assembly.read_bytes(), patch_source.read_bytes(),
                  json.loads(args.provenance.read_text()))
    if args.verify:
        if not args.output.is_file() or args.output.read_bytes() != binary:
            raise ValueError('Reviewed JE bundle does not match CI-built binary or provenance')
    else:
        args.output.write_bytes(binary)
    print('Pinned server-only JE package SHA256:', sha(binary))


if __name__ == '__main__':
    main()
