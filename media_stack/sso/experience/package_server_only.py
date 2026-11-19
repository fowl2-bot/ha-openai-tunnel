#!/usr/bin/env python3
"""Reproducible review-only JE 12.16 server-only ZIP for 2.6's offline installer.

DO NOT replace the pinned upstream reference ZIP with this unreviewed artifact.
This wraps only a CI-built, exact-source-patched DLL, not the upstream binary.
The resulting lock is compatible with the 2.6 plugin manager's *shape* and
is deliberately not added to the production plugin catalog or published.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
from zipfile import ZipFile, ZipInfo, ZIP_STORED

from je_seerr import ExperienceError
from clr_assets import ManagedAssemblyError, audit_server_only

COMMIT = '321701aeb2f27eee5d9514a8ec8ce87b90074247'
GUID = 'f69e946a-4b3c-4e9a-8f0a-8d7c1b2c4d9b'
DLL = 'Jellyfin.Plugin.JellyfinEnhanced.dll'
ARCHIVE = 'jellyfin-enhanced-server-only-12.16.0.0.zip'
VERSION = '12.16.0.0'
ABI = '12.4.0.0'
VARIANT = 'media-stack-server-only-ci-not-production'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_regular(path, *, limit):
    path = Path(path)
    if path.is_symlink():
        raise ExperienceError('Symlinked build input is forbidden')
    fd = None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ExperienceError('Unexpected build input size or file type')
        with os.fdopen(fd, 'rb') as stream:
            fd = None
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ExperienceError('Oversized build input')
        return raw
    except OSError:
        raise ExperienceError('Cannot read reviewed build input') from None
    finally:
        if fd is not None:
            os.close(fd)


def reviewed_bytes(binary, provenance, patch):
    raw = read_regular(binary, limit=32 * 1024 * 1024)
    try:
        proof = json.loads(read_regular(provenance, limit=16 * 1024))
    except (ValueError, UnicodeDecodeError):
        raise ExperienceError('Malformed source/binary provenance') from None
    if not isinstance(proof, dict) or set(proof) != {
            'upstream_commit', 'upstream_version', 'jellyfin_abi',
            'variant', 'assembly_sha256', 'source_patch_sha256'}:
        raise ExperienceError('Unexpected provenance schema')
    if (proof['upstream_commit'] != COMMIT or proof['upstream_version'] != VERSION or
            proof['jellyfin_abi'] != '12.4' or proof['variant'] != VARIANT or
            proof['assembly_sha256'] != sha(raw) or
            proof['source_patch_sha256'] != sha(read_regular(patch, limit=256 * 1024))):
        raise ExperienceError('Source patch or compiled binary digest mismatch')
    try:
        audit_server_only(raw, require_json=True)
    except ManagedAssemblyError as exc:
        raise ExperienceError('Unsafe server-only JE managed assembly: ' + str(exc)) from None
    return raw


def zip_entry(name, raw):
    info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = ZIP_STORED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    info.flag_bits = 0
    return info, raw


def package(binary, provenance, patch):
    raw = reviewed_bytes(binary, provenance, patch)
    metadata = {'name': 'Jellyfin Enhanced', 'guid': GUID,
                'version': VERSION, 'targetAbi': ABI,
                'autoUpdate': False, 'status': 'Active'}
    payload = json.dumps(metadata, sort_keys=True, separators=(',', ':')).encode() + b'\n'
    output = io.BytesIO()
    with ZipFile(output, 'w', strict_timestamps=True) as archive:
        # Exact filenames and fixed timestamps make independent identical runs
        # produce the exact same archive digest for 2.6's pin.
        for name, data in (('meta.json', payload), (DLL, raw)):
            info, content = zip_entry(name, data)
            archive.writestr(info, content)
    packed = output.getvalue()
    catalog = {'server_abi': ABI, 'plugins': [{
        'slug': 'jellyfin-enhanced-server-only', 'name': 'Jellyfin Enhanced',
        'guid': GUID, 'version': VERSION, 'target_abi': ABI,
        'web_injection': False, 'sha256': sha(packed),
    }]}
    return packed, catalog


def write_bundle(output, archive_name, archive_data, lock_name, lock):
    """Write both review artifacts exclusively; never follow an existing link.

    All outputs are deliberately local CI/build staging, not the deployed Nix
    store. A failed second output must not leave a misleading orphan archive.
    """
    output = Path(output)
    if output.is_symlink() or not output.is_dir():
        raise ExperienceError('Output directory must already exist and must not be a symlink')
    if any(not name or name != Path(name).name for name in (archive_name, lock_name)):
        raise ExperienceError('Unsafe package artifact name')
    archive = output / archive_name
    lockfile = output / lock_name
    if any(path.exists() or path.is_symlink() for path in (archive, lockfile)):
        raise ExperienceError('Refusing to replace existing review artifact')
    lock = dict(lock)
    lock['plugins'] = [dict(plugin) for plugin in lock['plugins']]
    lock['plugins'][0]['archive'] = str(archive.resolve())
    contents = ((archive, archive_data),
                (lockfile, (json.dumps(lock, sort_keys=True, indent=2) + '\n').encode()))
    created = []
    try:
        for path, body in contents:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            created.append(path)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(body)
                stream.flush()
                os.fsync(stream.fileno())
    except OSError:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise ExperienceError('Unable to write complete reviewed package') from None
    return archive, lockfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dll', type=Path, required=True)
    parser.add_argument('--provenance', type=Path, required=True)
    parser.add_argument('--patch', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        packed, catalog = package(args.dll, args.provenance, args.patch)
        write_bundle(args.output, ARCHIVE, packed, 'server-only-plugin.lock.json', catalog)
        print('Server-only review ZIP SHA256:', sha(packed))
    except (ExperienceError, OSError) as exc:
        print(f'Server-only packaging refused: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
