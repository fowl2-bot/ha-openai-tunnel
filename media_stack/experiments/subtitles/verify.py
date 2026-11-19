#!/usr/bin/env python3
"""Validate pinned plugin zips; optionally unpack into a disposable Jellyfin test tree.

Not a production installer: plugin-runtime owns upgrade/rollback integration.
"""
import argparse
import hashlib
import io
import json
import re
import stat
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from plan import CATALOG


class ArtifactError(ValueError):
    pass


def check_zip(data, entry):
    if hashlib.sha256(data).hexdigest() != entry['sha256']:
        raise ArtifactError('SHA256 mismatch')
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist()
        if entry.get('archive_format') == 'dll-only':
            if len(names) != 1 or not names[0].endswith('.dll'):
                raise ArtifactError('expected single-DLL release')
        elif 'meta.json' not in names or not any(x.endswith('.dll') for x in names):
            raise ArtifactError('plugin metadata and DLL required')
        if len(names) != len(set(names)) or len(names) > 40:
            raise ArtifactError('duplicate or excessive zip entries')
        for info in z.infolist():
            path = PurePosixPath(info.filename)
            if (path.is_absolute() or '..' in path.parts or '\\' in info.filename
                    or not info.filename or not path.parts[0] or len(path.parts) > 4):
                raise ArtifactError('unsafe archive path')
            mode = (info.external_attr >> 16)
            if stat.S_ISLNK(mode) or (mode and stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise ArtifactError('unsafe archive member type')
            if info.file_size > 20_000_000:
                raise ArtifactError('excessive archive member size')
        if sum(i.file_size for i in z.infolist()) > 30_000_000:
            raise ArtifactError('excessive archive size')
        if z.testzip() is not None:
            raise ArtifactError('bad ZIP integrity')
        if entry.get('archive_format') == 'dll-only':
            return z, {'name': entry['name'], 'version': entry['version'], 'needs_upstream_manifest': True}
        meta = json.loads(z.read('meta.json'))
        if meta.get('name') != entry['name']:
            raise ArtifactError('unexpected plugin identity')
        if meta.get('version') != entry['version']:
            raise ArtifactError('unexpected plugin version')
        abi = meta.get('targetAbi')
        if abi and int(str(abi).split('.')[0]) != 12:
            raise ArtifactError('incompatible Jellyfin API')
        if not re.fullmatch(r'[0-9a-fA-F-]{36}', str(meta.get('guid', ''))):
            raise ArtifactError('missing plugin GUID')
        return z, meta
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArtifactError('invalid plugin archive') from exc


def download(name, entry, dest=None):
    if not entry['url'].startswith('https://'):
        raise ArtifactError('HTTPS required')
    with urllib.request.urlopen(entry['url'], timeout=45) as response:
        data = response.read(30_000_001)
    if len(data) > 30_000_000:
        raise ArtifactError('plugin download too large')
    z, meta = check_zip(data, entry)
    if dest is not None:
        folder = Path(dest) / f"{name}_{entry['version']}"
        folder.mkdir(mode=0o700, parents=True, exist_ok=False)
        for info in z.infolist():
            if info.is_dir():
                (folder / info.filename).mkdir(parents=True, exist_ok=True)
            else:
                path = folder / info.filename
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('xb') as out:
                    out.write(z.read(info))
    return meta


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('plugins', nargs='*', default=[])
    p.add_argument('--dest', help='extraction dir for disposable Docker test only')
    o = p.parse_args()
    for name in (o.plugins or list(CATALOG['plugins'])):
        if name not in CATALOG['plugins']:
            p.error(f'unknown plugin: {name}')
        meta = download(name, CATALOG['plugins'][name], o.dest)
        print(f'OK {name}: {meta["name"]} {meta["version"]} SHA256 verified')


if __name__ == '__main__':
    main()
