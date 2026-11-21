#!/usr/bin/env python3
"""Package a reviewed TheIntroDB 1.3.1.0 DLL with its SHA-pinned upstream metadata.

No network, no auto-update, no JS; invoke only after compiling the source
commit plus media_stack/plugins/theintrodb-safety.patch and running xUnit tests.
"""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ORIGINAL_SHA = 'db9d6b4e9ccfe8fb5a3fcc9c0ad29648366d9ab7e4e5c4f94cab7623674f78cb'
GUID = 'c9e41b95-63e4-45e2-9db6-b83df21ae5e7'


def package(original: Path, assembly: Path, destination: Path) -> str:
    if hashlib.sha256(original.read_bytes()).hexdigest() != ORIGINAL_SHA:
        raise ValueError('Upstream release ZIP does not match reviewed SHA256')
    with zipfile.ZipFile(original) as archive:
        if set(archive.namelist()) != {'meta.json', 'TheIntroDB.dll'}:
            raise ValueError('Unexpected upstream ZIP files')
        metadata = archive.read('meta.json')
    meta = json.loads(metadata)
    if (str(meta.get('guid', '')).lower() != GUID or
            meta.get('name') != 'TheIntroDB' or
            meta.get('version') != '1.3.1.0' or
            meta.get('targetAbi') != '12.0.0.0'):
        raise ValueError('Unexpected plugin metadata')
    dll = assembly.read_bytes()
    if not (dll[:2] == b'MZ' and 50_000 < len(dll) < 1_000_000):
        raise ValueError('Compiled .NET plugin assembly invalid')
    if original.resolve() == destination.resolve():
        raise ValueError('Output cannot overwrite upstream archive')
    # Fixed metadata/timestamps: resulting artifact is stable given DLL bytes.
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, body in [('TheIntroDB.dll', dll), ('meta.json', metadata)]:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o100644 << 16)
            archive.writestr(info, body, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return hashlib.sha256(destination.read_bytes()).hexdigest()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('upstream_zip', type=Path)
    parser.add_argument('patched_dll', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    print(package(args.upstream_zip, args.patched_dll, args.destination))
