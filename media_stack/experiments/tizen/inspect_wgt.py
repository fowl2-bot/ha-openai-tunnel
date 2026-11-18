#!/usr/bin/env python3
"""Read-only, offline Samsung Tizen WGT inspection. Not a signature/security verifier.

    python inspect_wgt.py downloaded-client.wgt --target-tizen 6.0

Never invokes SDB, network APIs, Home Assistant or the TV itself.
"""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat
import sys
import xml.etree.ElementTree as ET
import zipfile

MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_EXPANDED_BYTES = 1024 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_ENTRIES = 50_000
MAX_RATIO = 500
TIZEN_NS = 'http://tizen.org/ns/widgets'
WIDGET_NS = 'http://www.w3.org/ns/widgets'


class PackageError(ValueError):
    """The package is malformed, hostile, or outside our inspection limits."""


def version_tuple(value):
    try:
        parts = tuple(int(item) for item in value.split('.'))
    except (AttributeError, ValueError) as exc:
        raise PackageError(f'Invalid Tizen version: {value!r}') from exc
    if not parts or len(parts) > 4:
        raise PackageError(f'Invalid Tizen version: {value!r}')
    return parts


def inspect_package(path, target_tizen=None):
    path = Path(path)
    if not path.is_file():
        raise PackageError('WGT file does not exist')
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise PackageError('Archive exceeds offline inspection limit')
    with path.open('rb') as stream:
        file_hash = hashlib.file_digest(stream, 'sha256').hexdigest()
    try:
        package = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise PackageError('Not a readable ZIP/WGT') from exc

    with package:
        infos = package.infolist()
        if not infos or len(infos) > MAX_ENTRIES:
            raise PackageError('Empty archive or too many files')
        entries = set()
        expanded = 0
        for item in infos:
            name = item.filename
            parts = PurePosixPath(name).parts
            if (not name or name.startswith('/') or '\\' in name
                    or any(part in ('.', '..') for part in parts)
                    or name.startswith('./') or ':' in parts[0]):
                raise PackageError(f'Unsafe archive path: {name!r}')
            if name in entries:
                raise PackageError(f'Duplicate archive entry: {name!r}')
            entries.add(name)
            mode = item.external_attr >> 16
            if stat.S_IFMT(mode) == stat.S_IFLNK:
                raise PackageError(f'Symlink in archive: {name!r}')
            expanded += item.file_size
            if expanded > MAX_EXPANDED_BYTES:
                raise PackageError('Expanded archive exceeds offline inspection limit')
            if item.file_size > max(item.compress_size, 1) * MAX_RATIO and item.file_size > 1_000_000:
                raise PackageError(f'Suspicious compression ratio: {name!r}')
        if 'config.xml' not in entries:
            raise PackageError('Missing Tizen config.xml manifest')
        manifest_entry = package.getinfo('config.xml')
        if manifest_entry.file_size > MAX_MANIFEST_BYTES:
            raise PackageError('Manifest exceeds offline inspection limit')
        try:
            root = ET.fromstring(package.read('config.xml'))
        except (ET.ParseError, RuntimeError, zipfile.BadZipFile) as exc:
            raise PackageError('Invalid Tizen config.xml manifest') from exc
        if root.tag != f'{{{WIDGET_NS}}}widget':
            raise PackageError('Manifest root is not a Tizen widget')
        app = root.find(f'{{{TIZEN_NS}}}application')
        if app is None:
            raise PackageError('Missing Tizen application declaration')
        minimum = app.attrib.get('required_version')
        if not minimum:
            raise PackageError('Missing required_version')
        min_ver = version_tuple(minimum)
        compatible = None
        if target_tizen is not None:
            compatible = version_tuple(target_tizen) >= min_ver
        content = root.find(f'{{{WIDGET_NS}}}content')
        entrypoint = content.get('src') if content is not None else None
        if not entrypoint or entrypoint not in entries:
            raise PackageError('Declared HTML entrypoint not present')
        origins = [element.get('origin', '') for element in root.findall(f'{{{WIDGET_NS}}}access')]
        privileges = [element.get('name', '') for element in root.findall(f'{{{TIZEN_NS}}}privilege')]
        warnings = []
        if '*' in origins:
            warnings.append('Manifest grants wildcard network origins; review the bundled web code and its destinations')
        if not entries.intersection({'author-signature.xml', 'signature1.xml'}):
            warnings.append('No signature file found; installation may require signing')
        if compatible is False:
            warnings.append('Tizen API minimum exceeds the target; installation is not expected to work')
        warnings.append('Static inspection does not authenticate signatures, verify bundled code, or prove playback works')
        return {
            'file': str(path),
            'sha256': file_hash,
            'package_id': root.get('id'),
            'app_id': app.get('id'),
            'version': root.get('version'),
            'minimum_tizen_api': minimum,
            'target_tizen': target_tizen,
            'minimum_api_satisfied': compatible,
            'entrypoint': entrypoint,
            'file_count': len(infos),
            'uncompressed_bytes': expanded,
            'access_origins': origins,
            'privileges': privileges,
            'warnings': warnings
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wgt', help='Local .wgt archive; does not connect to a television')
    parser.add_argument('--target-tizen', metavar='VERSION', help='Target Tizen platform version, e.g. 6.0')
    args = parser.parse_args(argv)
    try:
        result = inspect_package(args.wgt, args.target_tizen)
    except (PackageError, OSError) as exc:
        print(f'WGT inspection failed: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result['minimum_api_satisfied'] is not False else 1


if __name__ == '__main__':
    sys.exit(main())
