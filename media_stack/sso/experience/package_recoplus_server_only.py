#!/usr/bin/env python3
"""Deterministic, unpublishable Reco+ server-only plugin package for 2.6 tests.

Only CI-built, pinned-source-patched native recommendation assemblies are
accepted. This artifact has NO Web administration UI and is not in the Nix
plugin catalog. It is not a release or a permission to deploy on HAOS.
"""
import argparse
import json
from pathlib import Path
import sys
from zipfile import ZipFile
import io

from je_seerr import ExperienceError
from package_server_only import sha, read_regular, zip_entry
from patch_recoplus_server_only import SOURCE_COMMIT

VERSION = '1.0.42.0'
ABI = '12.4.0.0'
GUID = '6b1f3c52-8d0e-4f7a-9c41-2e5d7a90c3b8'
SLUG = 'recoplus-server-only'
PLUGIN = 'Jellyfin.Plugin.RecoPlus.dll'
ENGINE = 'RecoPlus.Engine.dll'
ARCHIVE = 'recoplus-server-only-1.0.42.0.zip'
VARIANT = 'media-stack-recoplus-server-only-ci-not-production'
# This exact reviewed transform removes the Web injection registration,
# client.js route and embedded admin JS. Provenance alone is not sufficient
# because an attacker could fabricate a self-consistent unreviewed patch.
APPROVED_PATCH_SHA256 = '440423dc339a2e627884e0407f009562a5beac609284e1cfd2e429dac5e7910f'


def reviewed_assemblies(plugin_path, engine_path, provenance_path, patch_path):
    plugin = read_regular(plugin_path, limit=32 * 1024 * 1024)
    engine = read_regular(engine_path, limit=32 * 1024 * 1024)
    try:
        manifest = json.loads(read_regular(provenance_path, limit=16 * 1024))
    except (ValueError, UnicodeDecodeError):
        raise ExperienceError('Invalid Reco+ source/binary provenance') from None
    if not isinstance(manifest, dict) or set(manifest) != {
            'upstream_commit', 'upstream_version', 'jellyfin_abi', 'variant',
            'plugin_sha256', 'engine_sha256', 'source_patch_sha256'}:
        raise ExperienceError('Unexpected Reco+ provenance schema')
    if (manifest['upstream_commit'] != SOURCE_COMMIT or
            manifest['upstream_version'] != VERSION or manifest['jellyfin_abi'] != '12.4' or
            manifest['variant'] != VARIANT or manifest['plugin_sha256'] != sha(plugin) or
            manifest['engine_sha256'] != sha(engine) or
            manifest['source_patch_sha256'] != APPROVED_PATCH_SHA256 or
            sha(read_regular(patch_path, limit=256 * 1024)) != APPROVED_PATCH_SHA256):
        raise ExperienceError('Reco+ source patch or binary digest mismatch')
    if any(len(raw) < 16 or raw[:2] != b'MZ' for raw in (plugin, engine)):
        raise ExperienceError('Reco+ artifact was not a compiled .NET assembly')
    return plugin, engine


def package(plugin_path, engine_path, provenance_path, patch_path):
    plugin, engine = reviewed_assemblies(plugin_path, engine_path, provenance_path, patch_path)
    metadata = {'name': 'Reco+', 'category': 'General', 'guid': GUID,
                'version': VERSION, 'targetAbi': ABI, 'autoUpdate': False,
                'status': 'Active', 'assemblies': [PLUGIN, ENGINE]}
    raw_meta = json.dumps(metadata, sort_keys=True, separators=(',', ':')).encode() + b'\n'
    buffer = io.BytesIO()
    with ZipFile(buffer, 'w') as archive:
        for name, raw in (('meta.json', raw_meta), (PLUGIN, plugin), (ENGINE, engine)):
            info, content = zip_entry(name, raw)
            archive.writestr(info, content)
    packed = buffer.getvalue()
    lock = {'server_abi': ABI, 'plugins': [{
        'slug': SLUG, 'name': 'Reco+', 'guid': GUID, 'version': VERSION,
        'target_abi': ABI, 'web_injection': False, 'sha256': sha(packed),
    }]}
    return packed, lock


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plugin', type=Path, required=True)
    parser.add_argument('--engine', type=Path, required=True)
    parser.add_argument('--provenance', type=Path, required=True)
    parser.add_argument('--patch', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        target = args.output
        if target.is_symlink() or not target.is_dir():
            raise ExperienceError('Output directory must already be a regular directory')
        raw, lock = package(args.plugin, args.engine, args.provenance, args.patch)
        output = target / ARCHIVE
        if output.is_symlink() or output.exists():
            raise ExperienceError('Refusing to overwrite Reco+ build artifact')
        import os
        fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        lock['plugins'][0]['archive'] = str(output.resolve())
        (target / 'recoplus-server-only-plugin.lock.json').write_text(
            json.dumps(lock, sort_keys=True, indent=2) + '\n')
        print('Server-only Reco+ review ZIP SHA256:', sha(raw))
    except (ExperienceError, OSError) as exc:
        print(f'Reco+ source package refused: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
