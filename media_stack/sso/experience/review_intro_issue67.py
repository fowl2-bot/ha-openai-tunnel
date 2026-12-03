#!/usr/bin/env python3
"""Independent read-only verification of retained 3.0 TheIntroDB ISSUE-20.

Never starts services, runs a native scanner, accesses admin credentials or
modifies any fixture. Requires pre-existing locally sealed disposable data.
An evidence review is not a production TheIntroDB backend or HAOS approval.
"""
import hashlib
import json
import subprocess
from pathlib import Path
import sqlite3
import sys

SOURCE = Path('/data/workspace/haos-media-3.0-release')
FIXTURES = Path('/data/workspace/.media-30-native')
BASE = FIXTURES / 'native-intro-issue20-final-regression'
PRIVATE = FIXTURES / 'native-intro-issue20-private-final-regression'
MOVIE = '63b843509861764de0f3de6fa2f5dfe69f03d40238f74fcb4aba60a044e0d933'
DLL = '346f8063085bc1732066dc683e476bbd223af3e1c4e68ee88155bfd0003dac7a'
ZIP = 'b50fe4192ca63a25f3f062b4e5373cbedc3892d339c5966ff441403e5c2df369'
PATCH = '81add33dc1881113158bd26804bc0089a1a158546b384b4b5355aa97011e7710'
PROBE = '2cfec17b2c03593ebb3c6fe6de82742c966b34187b478f74b443931b9e773141'
PROXY = 'a57e779e30c487e4733808ba0f6e611eb9e7dea18ce4e3564a6acef5c20b2bdd'
ORIGINAL_COMMIT = '48d20c763bcd3b2b2a57619ad2f07c5ec492fa7e'
ORIGINAL_PROBE = '3c0ec7050f8158f9ae27e2a4f1d87eb0cfdee9e77ba9bca295b6ead0e70d886a'
ORIGINAL_PROXY = 'd0979817043144152f4a1bda8bdefd950335e3b5fcd6dac4209759397e09f3cd'
API = 'connect:CONNECT api.theintrodb.org:443 HTTP/1.1'
TLS = 'tls:GET /v4/media?tmdb_id=99887766&duration_ms=4000 HTTP/1.1'
REPO = 'connect:CONNECT repo.jellyfin.org:443 HTTP/1.1'
ANALYTICS = 'connect:CONNECT analytics.theintrodb.org:443 HTTP/1.1'


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def verify_source():
    # The retained 19:38-19:39 fixture came from original ISSUE-20 commit.
    # ISSUE-35 later extended these scripts for 429/503/restart. Verify
    # BOTH original Git blobs and the current scripts without confusing them.
    for rel, expected in (
        ('media_stack/plugins/native_intro_segment_probe.py', ORIGINAL_PROBE),
        ('media_stack/plugins/native_intro_mock_proxy.py', ORIGINAL_PROXY),
    ):
        code = subprocess.run(
            ['git', 'show', ORIGINAL_COMMIT + ':' + rel],
            cwd=SOURCE, capture_output=True, check=True).stdout
        require(hashlib.sha256(code).hexdigest() == expected,
                'original ISSUE-20 Git blob provenance changed: ' + rel)
        print('original ISSUE-20 Git blob', rel.rsplit('/', 1)[-1], 'SHA256 OK')
    for name, path, expected in (
        ('reviewed patch', SOURCE / 'media_stack/plugins/theintrodb-safety.patch', PATCH),
        ('repro script', SOURCE / 'media_stack/plugins/native_intro_segment_probe.py', PROBE),
        ('mock proxy', SOURCE / 'media_stack/plugins/native_intro_mock_proxy.py', PROXY),
        ('reviewed plugin ZIP', SOURCE / 'media_stack/plugins/vendor/theintrodb-safe-1.3.1.0.zip', ZIP),
    ):
        require(sha(path) == expected, f'{name} SHA256 mismatch')
        print(name, 'pinned SHA256 OK')


def verify_fixture(root, phases):
    require(root.is_dir(), 'missing retained native fixture')
    require(sha(root / 'media/movies/Synthetic Movie (2026).mp4') == MOVIE,
            'fixture media hash changed')
    dlls = list((root / 'data/jellyfin/plugins').rglob('TheIntroDB.dll'))
    require(len(dlls) == 1 and sha(dlls[0]) == DLL,
            'native installed TheIntroDB DLL hash mismatch')
    dbpath = root / 'data/jellyfin/data/jellyfin.db'
    require(dbpath.is_file(), 'native Jellyfin SQLite missing')
    with sqlite3.connect(f'file:{dbpath}?mode=ro', uri=True) as db:
        rows = db.execute(
            'SELECT ItemId, StartTicks, EndTicks, Type, SegmentProviderId '
            'FROM MediaSegments').fetchall()
        require(len(rows) == 1, 'expected one persisted native intro')
        itemid, start, end, kind, provider = rows[0]
        require((start, end, kind) == (0, 20_000_000, 5),
                'native persisted intro time/type mismatch')
        require(isinstance(provider, str) and len(provider) >= 8,
                'segment provider ID missing')
        item = db.execute('SELECT Name FROM BaseItems WHERE Id=?', (itemid,)).fetchone()
        require(item is not None and item[0] == 'Synthetic Movie',
                'persisted segment not attached to actual synthetic Jellyfin movie')

    for phase in phases:
        observations = root / ('mock-api-tls-' + phase) / 'observed.json'
        events = json.loads(observations.read_text())
        require(isinstance(events, list), 'bad sealed proxy event schema')
        require(events.count(REPO) == 1, 'Jellyfin unrelated repo CONNECT not accounted')
        require(all(e in (REPO, API, TLS, 'response:200', ANALYTICS)
                    for e in events), f'unexpected network event in {phase}')
        logtext = (root / ('segment-' + phase + '.stdout.log')).read_text(errors='replace')
        require('Loaded plugin: TheIntroDB 1.3.1.0' in logtext
                and 'Startup complete' in logtext
                and logtext.count('TheIntroDbSegmentProvider: GetMediaSegments called for ItemId=') == 1,
                f'native Jellyfin provider did not execute in {phase}')
        native_api = 'TheIntroDB API request: https://api.theintrodb.org/v4/media'
        if phase in ('empty-mock', 'invalid-mock', 'partial-mock'):
            require(events == [REPO] and native_api not in logtext,
                    f'invalid whitelist made metadata/telemetry attempt in {phase}')
        else:
            require(events.count(API) == events.count(TLS) == events.count('response:200') == 1,
                    f'valid phase did not make exactly one successful sealed metadata request: {phase}')
            require(native_api in logtext, 'valid native plugin never attempted metadata fetch')
            if phase == 'valid-private-mock':
                require(ANALYTICS not in events, 'telemetry-off attempted analytics')
            else:
                require(events.count(ANALYTICS) >= 1, 'telemetry-on attempt not observed')
        print(root.name, phase, 'retained native log+proxy PASS')
    print(root.name, 'installed pinned plugin and native persisted INTRO (0..2000ms) PASS')


def main():
    require(len(sys.argv) == 1, 'review accepts no user-supplied path or live service')
    verify_source()
    verify_fixture(BASE, ('empty-mock', 'invalid-mock', 'partial-mock', 'valid-mock'))
    verify_fixture(PRIVATE, ('valid-private-mock',))
    print('ISSUE67_INDEPENDENT_READONLY_RETAINED_EVIDENCE_PASS')
    print('Scope: synthetic movie/native Jellyfin/loopback TLS only; NOT public backend/TV/HAOS/release')


if __name__ == '__main__':
    main()
