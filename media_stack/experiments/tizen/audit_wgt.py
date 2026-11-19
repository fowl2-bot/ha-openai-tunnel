#!/usr/bin/env python3
"""Fail-closed, read-only WGT digest/source audit for offline preparation.

Validating XML reference hashes only detects payload alteration relative to the
included manifests; it does NOT authenticate XML signatures, a certificate
chain, the author, or the upstream supply chain. This is never an install gate
by itself. Run inspect_wgt.py separately for ZIP structure and privileges.
"""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from urllib.parse import unquote

from inspect_wgt import PackageError, inspect_package, MAX_MANIFEST_BYTES

DSIG = '{http://www.w3.org/2000/09/xmldsig#}'
SHA512_URI = 'http://www.w3.org/2001/04/xmlenc#sha512'
SIGNATURES = ('author-signature.xml', 'signature1.xml')
# Provenance pin for the actual upstream adapter version reviewed in this stream.
UPSTREAM_TIZEN_SHA256 = 'b5e57eb1bb1f7a3647e1da40f37670277ce4b36cfdb6f4bce8215fc36e7b9c7c'
UPSTREAM_CONFIG_SHA256 = '05f12287ddf633f2a81e88b4909c55b019b4b8f3bc56eea7358b60dd07593237'
BUILD_STAMP = re.compile(rb'(appVersion: tizen\.application\.getCurrentApplication\(\)\.appInfo\.version) \+ " compiled [0-9]{4}/[0-9]{2}/[0-9]{2} @ [0-9]{2}h[0-9]{2} with Jellyfin-12\.z"')


def hash_member(archive, name):
    digest = hashlib.sha512()
    with archive.open(name) as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.digest()


def audit_signature(archive, name, entries):
    if name not in entries:
        raise PackageError(f'Missing {name}; cannot audit declared payload digests')
    if archive.getinfo(name).file_size > MAX_MANIFEST_BYTES:
        raise PackageError(f'{name} exceeds XML inspection size limit')
    try:
        root = ET.fromstring(archive.read(name))
    except (ET.ParseError, RuntimeError) as exc:
        raise PackageError(f'{name}: malformed XML') from exc
    if root.tag != DSIG + 'Signature':
        raise PackageError(f'{name}: not an XML signature')
    references = root.findall(f'./{DSIG}SignedInfo/{DSIG}Reference')
    # Only the two signature files themselves are exempt from reference hashes.
    expected = entries - {name, 'signature1.xml'} if name == 'author-signature.xml' else entries - {'signature1.xml'}
    # XML signatures also reference their own SignedProperties node (#prop).
    # That C14N11 transform is NOT audited here, so treat it as unverified.
    if len(references) != len(expected) + 1:
        raise PackageError(f'{name}: incomplete or duplicate reference set ({len(references)} vs {len(expected) + 1})')
    props = [r for r in references if r.get('URI') == '#prop']
    if len(props) != 1 or not any(el.attrib.get('Id') == 'prop' for el in root.iter()):
        raise PackageError(f'{name}: missing unique signed-properties reference')
    seen = set()
    for reference in references:
        if reference.get('URI') == '#prop':
            continue
        # Tizen XML signatures percent-escape '/' in member paths,
        # e.g. www%2Findex.html. Only decoded existing members are accepted.
        raw_uri = reference.get('URI')
        try:
            uri = unquote(raw_uri, errors='strict') if raw_uri else None
        except UnicodeError as exc:
            raise PackageError(f'{name}: invalid encoded member URI') from exc
        if not uri or uri not in expected or uri in seen:
            raise PackageError(f'{name}: unexpected/missing/duplicate reference {uri!r}')
        seen.add(uri)
        if reference.find(f'{DSIG}Transforms') is not None:
            raise PackageError(f'{name}: transformed reference not independently audited: {uri}')
        method = reference.find(f'{DSIG}DigestMethod')
        value = reference.find(f'{DSIG}DigestValue')
        if method is None or method.get('Algorithm') != SHA512_URI or value is None or value.text is None:
            raise PackageError(f'{name}: unsupported/missing digest for {uri}')
        try:
            claimed = base64.b64decode(''.join(value.text.split()), validate=True)
        except ValueError as exc:
            raise PackageError(f'{name}: invalid base64 digest for {uri}') from exc
        if claimed != hash_member(archive, uri):
            raise PackageError(f'{name}: payload digest mismatch for {uri}')
    if seen != expected:
        raise PackageError(f'{name}: reference coverage incomplete')
    return {'signature_file': name, 'sha512_file_references_verified': len(seen),
            'signed_properties_c14n11_reference_verified': False,
            'xml_signature_authenticity_verified': False}


def audit_wgt(wgt, upstream_tizen_dir=None):
    summary = inspect_package(wgt)
    with zipfile.ZipFile(wgt) as archive:
        entries = set(archive.namelist())
        signatures = [audit_signature(archive, name, entries) for name in SIGNATURES]
        provenance = None
        if upstream_tizen_dir is not None:
            root = Path(upstream_tizen_dir)
            config = (root / 'config.xml').read_bytes()
            adapter = (root / 'tizen.js').read_bytes()
            if hashlib.sha256(config).hexdigest() != UPSTREAM_CONFIG_SHA256:
                raise PackageError('Reference config.xml does not match pinned upstream hash')
            if hashlib.sha256(adapter).hexdigest() != UPSTREAM_TIZEN_SHA256:
                raise PackageError('Reference tizen.js does not match pinned upstream hash')
            if archive.read('config.xml') != config:
                raise PackageError('WGT config.xml differs from pinned upstream source')
            stamped = archive.read('tizen.js')
            # Strip precisely the timestamp + Jellyfin Web label added by the
            # community builder. Any other change is an audit failure.
            cleaned, replaced = BUILD_STAMP.subn(rb'\1', stamped)
            if replaced != 1 or cleaned != adapter:
                raise PackageError('WGT Tizen adapter differs from upstream beyond known build stamp')
            provenance = {
                'config_byte_for_byte_matches_pinned_upstream': True,
                'tizen_adapter_matches_after_one_build_stamp': True,
                'bundled_jellyfin_web_source_verified': False,
            }
    return {'wgt_sha256': summary['sha256'], 'files': summary['file_count'],
            'signature_reference_audits': signatures,
            'pinned_upstream_adapter_comparison': provenance,
            'CAUTION': 'Payload hash consistency is NOT cryptographic signature/authorship verification; bundled Web JavaScript not source-reproduced'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wgt')
    parser.add_argument('--upstream-tizen-dir', help='Pinned jellyfin-tizen source checkout for strict config/adapter comparison')
    args = parser.parse_args()
    try:
        result = audit_wgt(args.wgt, args.upstream_tizen_dir)
    except (PackageError, OSError, zipfile.BadZipFile) as exc:
        print(f'WGT digest audit FAILED: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
