#!/usr/bin/env python3
"""Source-pinned JE + TheIntroDB native Jellyfin 12.4 disposable setup/attest.

Run `setup` only on a new native-intro-* scratch root, before the existing
`native_intro_segment_probe.py bootstrap`. Run `verify` after actual tests.
Never use real HAOS, shared storage, public Internet or live credentials.
"""

import json
import pathlib
import sys
from native_intro_acceptance import PROJECT, ROOT
from plugins import runtime

SELECTION = ('jellyfin-enhanced', 'theintrodb')


def main(command):
    if command not in ('setup', 'verify'):
        raise AssertionError('choose setup or verify')
    if command == 'setup' and ROOT.exists():
        raise AssertionError('refuse to overwrite existing native fixture')
    if command == 'verify' and not ROOT.is_dir():
        raise AssertionError('run setup first')
    if command == 'setup':
        ROOT.mkdir(mode=0o700)
        data = ROOT / 'data'
        data.mkdir(mode=0o700)
        opts = ROOT / 'options.json'
        opts.write_text(json.dumps({'plugins': list(SELECTION),
                                    'intro_libraries': ['TV Shows']}))
        catalog = json.loads((PROJECT / 'plugins/manifest.json').read_text())
        entries = []
        for slug in SELECTION:
            match = [p for p in catalog['plugins'] if p['slug'] == slug]
            if len(match) != 1 or match[0].get('web_injection') is not False:
                raise AssertionError('required server-only pinned artifact missing')
            row = dict(match[0])
            archive = PROJECT / row['local_archive'].removeprefix('./')
            if not archive.is_file() or archive.is_symlink():
                raise AssertionError('pinned local plugin bundle unavailable')
            row['archive'] = str(archive.resolve())
            entries.append(row)
        (ROOT / 'bundles.json').write_text(json.dumps({
            'server_abi': '12.4.0.0', 'plugins': entries}))
        runtime.DATA = data  # direct installer transaction journal into disposable scratch
        print('NATIVE_JE_INSTALL_PLAN', runtime.run('plan', opts,
              ROOT / 'bundles.json', data=data), flush=True)
        print('NATIVE_JE_APPLY', runtime.run('apply', opts,
              ROOT / 'bundles.json', data=data), flush=True)
    options, bundles = ROOT / 'options.json', ROOT / 'bundles.json'
    runtime.DATA = ROOT / 'data'
    result = runtime.run('verify', options, bundles, data=ROOT / 'data')
    actual = set(result.get('verified', []))
    if actual != set(SELECTION):
        raise AssertionError('native pinned JE + intro dual-plugin verification mismatch')
    print('NATIVE_JE_PINNED_BUNDLE_VERIFY_PASS', sorted(actual), flush=True)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('usage: native_je_acceptance.py setup|verify')
    main(sys.argv[1])
