#!/usr/bin/env python3
"""Real scoped/unscoped Media Segment Scan negative test for Jellyfin 12.4.

Run ONLY after native_intro_acceptance.py setup on a brand-new disposable
fixture; then run this script in `unshare -Urn` (bootstrap, scan CASE).
No Internet, home library, HAOS, host ports or production credentials.
"""

import hashlib
import json
import os
import pathlib
import secrets
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from native_intro_acceptance import BIN, FFMPEG, LIBS, ROOT, loopback

URL = 'http://127.0.0.1:8096'
CLIENT = 'MediaBrowser Client="Native Intro Probe", Device="Fixture", DeviceId="native-intro-segments", Version="1.0"'
MOVIE = ROOT / 'media/movies/Synthetic Movie (2026).mp4'
GUID = 'c9e41b95-63e4-45e2-9db6-b83df21ae5e7'
CASES = {
    'empty': '',
    'invalid': 'not-a-guid',
    'partial': 'f57383ab-4c04-405f-92e9-2486c6b8fc5d,not-a-guid',
    'valid': None,  # resolved from the actual native fixture library, not a guessed GUID
    'valid-mock': None,  # same actual scope; fake HTTPS backend on loopback only
    'valid-private-mock': None,  # same backend, telemetry and on-demand OFF
    'valid-rate-mock': None,  # preserve previously stored intro on 429
    'valid-error-mock': None,  # preserve previously stored intro on 503
    'valid-restart': None,  # restart without a scan, ensure persisted intro survives
    'empty-mock': '',
    'invalid-mock': 'not-a-guid',
    'partial-mock': 'f57383ab-4c04-405f-92e9-2486c6b8fc5d,not-a-guid',
}


def request(method, path, body=None, token=None):
    headers = {}
    if token:
        headers['Authorization'] = f'{CLIENT}, Token="{token}"'
    elif path == '/Users/AuthenticateByName':
        headers['Authorization'] = CLIENT
    content = json.dumps(body).encode() if body is not None else None
    if body is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(URL + path, data=content, method=method, headers=headers)
    for attempt in range(65):
        try:
            with urllib.request.urlopen(req, timeout=12) as response:
                raw = response.read(2_000_000)
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            if exc.code == 503 and attempt < 64:  # Jellyfin startup phase only
                time.sleep(.45)
                continue
            raise
        except urllib.error.URLError:
            # The public endpoint can return 200 briefly while Jellyfin's
            # first-boot migrations restart its own listener. No write is
            # retried here; only safe setup/readiness/auth requests.
            if attempt < 64 and path in ('/System/Info/Public', '/Startup/User',
                                        '/Users/AuthenticateByName'):
                time.sleep(.45)
                continue
            raise
    raise AssertionError('Jellyfin never became ready for ' + path)


def value(obj, name):
    return obj.get(name, obj.get(name[:1].lower() + name[1:]))


def stored_segments(item_id):
    """Read actual persisted native Jellyfin SQLite segments, including IDs."""
    import sqlite3
    file = ROOT / 'data/jellyfin/data/jellyfin.db'
    with sqlite3.connect('file:' + str(file) + '?mode=ro', uri=True) as db:
        return db.execute(
            'SELECT Id, StartTicks, EndTicks, Type, SegmentProviderId '
            'FROM MediaSegments WHERE upper(replace(ItemId, \'-\', \'\')) = ? '
            'ORDER BY Id', (str(item_id).replace('-', '').upper(),)).fetchall()


def prepare(case):
    if case == 'bootstrap':
        if MOVIE.exists() or (ROOT / 'admin-password').exists():
            raise AssertionError('bootstrap requires a fresh staged fixture')
        MOVIE.parent.mkdir(parents=True)
        subprocess.run([str(FFMPEG), '-hide_banner', '-nostdin', '-loglevel', 'error',
                        '-f', 'lavfi', '-i', 'color=c=blue:s=160x90:r=8:d=4',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=8000:duration=4',
                        '-shortest', '-c:v', 'mpeg4', '-c:a', 'aac', '-y', str(MOVIE)],
                       check=True, timeout=30)
    else:
        xml = ROOT / 'data/jellyfin/plugins/configurations/TheIntroDB.xml'
        if not MOVIE.exists() or not (ROOT / 'admin-password').is_file() or not xml.is_file():
            raise AssertionError('run bootstrap phase before any scan phase')
        tree = ET.parse(xml)
        fields = tree.getroot()
        selected = (ROOT / 'fixture-library-id').read_text().strip() if case in ('valid', 'valid-mock', 'valid-private-mock', 'valid-rate-mock', 'valid-error-mock', 'valid-restart') else CASES[case]
        if case in ('valid', 'valid-mock', 'valid-private-mock', 'valid-rate-mock', 'valid-error-mock', 'valid-restart'):
            import uuid
            uuid.UUID(selected)  # refuse fabricated or malformed scope
        fields.find('SelectedLibraryIds').text = selected
        fields.find('SelectedShowIds').text = 'b4af8ee6-67d6-430e-9354-489c48c902e9'
        enabled = 'false' if case in ('valid-private-mock', 'valid-rate-mock', 'valid-error-mock', 'valid-restart') else 'true'
        fields.find('EnableOnDemandFetch').text = enabled
        fields.find('EnableAnonymousUsageReporting').text = enabled
        if case in ('valid-rate-mock', 'valid-error-mock'):
            # Force the real plugin fetch/error path rather than skipping a
            # previously stored intro due to default existing-segment policy.
            fields.find('IgnoreMediaWithExistingSegments').text = 'false'
        tree.write(xml, encoding='utf-8', xml_declaration=True)
        # Native provider logging proves the real scheduled task invoked it.
        logging = ROOT / 'data/jellyfin/config/logging.default.json'
        config = json.loads(logging.read_text())
        config['Serilog']['MinimumLevel']['Override']['TheIntroDB'] = 'Debug'
        logging.write_text(json.dumps(config, indent=2))
    return hashlib.sha256(MOVIE.read_bytes()).hexdigest()


def do_test(phase):
    loopback()  # aborts before Jellyfin starts if outbound networking exists
    if not BIN or not FFMPEG or not LIBS or not BIN.is_file() or not FFMPEG.is_file():
        raise AssertionError('explicit portable Jellyfin/FFmpeg/libs required')
    sha = prepare(phase)
    data = ROOT / 'data/jellyfin'
    env = os.environ.copy()
    env.update({'HOME': str(ROOT / 'home'),
                'DOTNET_SYSTEM_GLOBALIZATION_INVARIANT': '0',
                'LD_LIBRARY_PATH': str(LIBS),
                'DOTNET_CLI_TELEMETRY_OPTOUT': '1'})
    proxy = None
    if phase.endswith('-mock'):
        from native_intro_mock_proxy import MockTheIntroDbProxy
        proxy = MockTheIntroDbProxy(ROOT, phase).start()
        print('SEALED_LOOPBACK_HTTPS_PROXY', proxy.inject_env(env), flush=True)
    command = [str(BIN), '--ffmpeg', str(FFMPEG), '--nowebclient', '--nonetchange',
               '-d', str(data), '-c', str(data / 'config'),
               '-C', str(data / 'cache'), '-l', str(data / 'log')]
    log_path = ROOT / ('segment-' + phase + '.stdout.log')
    with open(log_path, 'wb') as logfile:
        server = subprocess.Popen(command, env=env, stdout=logfile,
                                  stderr=subprocess.STDOUT, cwd=ROOT,
                                  start_new_session=True)
        try:
            for _ in range(70):
                if server.poll() is not None:
                    raise AssertionError('native Jellyfin exited before readiness')
                try:
                    _, public = request('GET', '/System/Info/Public')
                    if value(public, 'Version') == '12.4.0':
                        break
                except urllib.error.HTTPError as exc:
                    if exc.code != 503:
                        raise
                except (urllib.error.URLError, TimeoutError):
                    time.sleep(.5)
            else:
                raise AssertionError('Jellyfin public API never ready')
            if phase == 'bootstrap':
                _, _ = request('GET', '/Startup/User')
                password = secrets.token_urlsafe(32)
                status, _ = request('POST', '/Startup/User', {'Name': 'admin', 'Password': password})
                assert status == 204
                status, _ = request('POST', '/Startup/Complete')
                assert status == 204
                private = ROOT / 'admin-password'
                private.write_text(password)
                private.chmod(0o600)
            else:
                password = (ROOT / 'admin-password').read_text()
            _, auth = request('POST', '/Users/AuthenticateByName',
                              {'Username': 'admin', 'Pw': password})
            token = value(auth, 'AccessToken')
            assert isinstance(token, str) and len(token) > 20
            del password
            _, plugins = request('GET', '/Plugins', token=token)
            active = [p for p in plugins if value(p, 'Name') == 'TheIntroDB'
                      and str(value(p, 'Status')).lower() in ('active', 'installed')]
            if len(active) != 1:
                raise AssertionError('TheIntroDB not active on native server')
            if phase == 'bootstrap':
                params = urllib.parse.urlencode({'name': 'Fixture Movies',
                         'collectionType': 'movies', 'paths': str(MOVIE.parent)})
                status, _ = request('POST', '/Library/VirtualFolders?' + params, token=token)
                assert status in (200, 204)
                status, _ = request('POST', '/Library/Refresh', token=token)
                assert status in (200, 204)
            item_id = None
            for _ in range(85):
                _, result = request('GET', '/Items?Recursive=true&IncludeItemTypes=Movie&Limit=20', token=token)
                matching = [it for it in value(result, 'Items')
                            if (value(it, 'Name') or '').startswith('Synthetic Movie')]
                if matching:
                    item_id = value(matching[0], 'Id')
                    break
                time.sleep(.6)
            if not item_id:
                raise AssertionError('Jellyfin did not index the synthetic movie')
            print('REAL_ITEM_ID', item_id, flush=True)
            if phase == 'bootstrap':
                _, folders = request('GET', '/Library/VirtualFolders', token=token)
                fixture_folders = [f for f in folders if value(f, 'Name') == 'Fixture Movies']
                if len(fixture_folders) != 1 or not value(fixture_folders[0], 'ItemId'):
                    raise AssertionError('cannot resolve unique fixture library GUID')
                import uuid
                library_id = str(uuid.UUID(value(fixture_folders[0], 'ItemId')))
                (ROOT / 'fixture-library-id').write_text(library_id)
                # A deliberately synthetic TMDB number must get the provider past
                # its no-metadata shortcut. With a false whitelist it still must
                # not even construct an outbound TheIntroDB API request.
                _, item_dto = request('GET', '/Items/' + item_id, token=token)
                item_dto['ProviderIds'] = {'Tmdb': '99887766'}
                status, _ = request('POST', '/Items/' + item_id, item_dto, token=token)
                if status not in (200, 204):
                    raise AssertionError('Jellyfin did not accept synthetic provider ID')
                _, reloaded = request('GET', '/Items/' + item_id, token=token)
                if value(reloaded, 'ProviderIds').get('Tmdb') != '99887766':
                    raise AssertionError('synthetic provider ID not persisted')
                print('IDENTIFIED_SYNTHETIC_MOVIE', item_id, 'tmdb=99887766', flush=True)
            _, segments = request('GET', '/MediaSegments/' + item_id, token=token)
            retained = phase in ('valid-rate-mock', 'valid-error-mock', 'valid-restart')
            prior = stored_segments(item_id)
            if retained:
                if len(value(segments, 'Items')) != 1 or len(prior) != 1:
                    raise AssertionError('failure/restart fixture needs previously seeded intro')
                (ROOT / 'expected-segment.json').write_text(json.dumps(prior))
                print('EXISTING_PERSISTED_SEGMENT', prior, flush=True)
            elif value(segments, 'Items') != [] or prior != []:
                raise AssertionError('unexpected segments before controlled scan')
            if phase != 'bootstrap':
                _, plugin_cfg = request('GET', '/Plugins/' + GUID + '/Configuration', token=token)
                if (value(plugin_cfg, 'SelectedLibraryIds') or '') != ((ROOT / 'fixture-library-id').read_text().strip() if phase in ('valid', 'valid-mock', 'valid-private-mock', 'valid-rate-mock', 'valid-error-mock', 'valid-restart') else CASES[phase]):
                    raise AssertionError('persisted scope differs from invalid test input')
                expected_toggle = phase not in ('valid-private-mock', 'valid-rate-mock', 'valid-error-mock', 'valid-restart')
                if (value(plugin_cfg, 'EnableAnonymousUsageReporting') is not expected_toggle
                        or value(plugin_cfg, 'EnableOnDemandFetch') is not expected_toggle):
                    raise AssertionError('native plugin configuration toggles unexpectedly changed')
                if phase != 'valid-restart':
                    _, tasks = request('GET', '/ScheduledTasks', token=token)
                    task_ids = [value(t, 'Id') for t in tasks if (value(t, 'Name') == 'Media Segment Scan')]
                    if len(task_ids) != 1:
                        raise AssertionError('expected one real Jellyfin media scan task')
                    status, _ = request('POST', '/ScheduledTasks/Running/' + task_ids[0], token=token)
                    assert status == 204
                    last = None
                    for _ in range(90):
                        _, task = request('GET', '/ScheduledTasks/' + task_ids[0], token=token)
                        last = value(task, 'LastExecutionResult')
                        if value(task, 'State') == 'Idle' and last and value(last, 'Status') == 'Completed':
                            break
                        time.sleep(.6)
                    else:
                        raise AssertionError('media scan did not complete cleanly')
                _, segments = request('GET', '/MediaSegments/' + item_id, token=token)
                actual = value(segments, 'Items')
                if phase in ('valid-mock', 'valid-private-mock', 'valid-rate-mock', 'valid-error-mock', 'valid-restart'):
                    if len(actual) != 1:
                        raise AssertionError('expected one retained native intro segment: ' + repr(actual))
                    print('REAL_PROVIDER_SCAN_PASS', phase,
                          value(last, 'Status') if phase != 'valid-restart' else 'RestartVerified',
                          'segment_count=1', flush=True)
                else:
                    if actual != []:
                        raise AssertionError('unexpected segments in offline scan')
                    print('REAL_PROVIDER_SCAN_PASS', phase, value(last, 'Status'),
                          'segment_count=0', flush=True)
            try:
                request('POST', '/Sessions/Logout', token=token)
            except urllib.error.HTTPError as exc:
                raise AssertionError('ephemeral admin token logout failed') from exc
        finally:
            try:
                os.killpg(server.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                server.wait(timeout=12)
            except subprocess.TimeoutExpired:
                os.killpg(server.pid, signal.SIGKILL)
                server.wait(timeout=5)
            if proxy:
                proxy.stop()
    if proxy:
        if phase in ('valid-mock', 'valid-private-mock'):
            proxy.assert_safe_success(allow_analytics=phase == 'valid-mock')
        elif phase in ('valid-rate-mock', 'valid-error-mock'):
            proxy.assert_failure_response(429 if phase == 'valid-rate-mock' else 503)
        else:
            proxy.assert_no_theintrodb_attempts()
    logs = log_path.read_text(errors='replace')
    if 'Loaded plugin: TheIntroDB 1.3.1.0' not in logs or 'Startup complete' not in logs:
        raise AssertionError('server did not successfully load active plugin')
    if phase not in ('bootstrap', 'valid-restart'):
        if 'TheIntroDbSegmentProvider: GetMediaSegments called for ItemId=' not in logs:
            raise AssertionError('real plugin provider did not execute during Jellyfin scan')
        if '99887766' not in logs and phase in ('valid', 'valid-mock', 'valid-private-mock', 'valid-rate-mock', 'valid-error-mock', 'valid-restart'):
            raise AssertionError('valid-scope item metadata was not observed by provider')
        outbound_attempt = 'TheIntroDB API request: https://api.theintrodb.org/v4/media' in logs
        if phase in ('valid', 'valid-mock', 'valid-private-mock', 'valid-rate-mock', 'valid-error-mock') and not outbound_attempt:
            raise AssertionError('expected scoped native provider to reach controlled attempted-fetch path')
        if phase not in ('valid', 'valid-mock', 'valid-private-mock', 'valid-rate-mock', 'valid-error-mock') and outbound_attempt:
            raise AssertionError('unscoped TheIntroDB outbound API attempt was recorded')
        print('NATIVE_FETCH_ATTEMPT', phase, outbound_attempt, flush=True)
    if phase in ('valid-mock', 'valid-private-mock', 'valid-rate-mock', 'valid-error-mock', 'valid-restart'):
        native_rows = stored_segments(item_id)
        if len(native_rows) != 1 or native_rows[0][1:4] != (0, 20_000_000, 5):
            raise AssertionError('native persisted intro not exactly 0-2000ms: ' + repr(native_rows))
        if phase in ('valid-rate-mock', 'valid-error-mock', 'valid-restart') and native_rows != prior:
            raise AssertionError('native persisted intro changed across failure/restart: ' + repr(native_rows))
        print('NATIVE_PERSISTED_INTRO_0_TO_2000MS', native_rows, flush=True)
    if hashlib.sha256(MOVIE.read_bytes()).hexdigest() != sha:
        raise AssertionError('synthetic fixture media was mutated')
    print('NATIVE_SEGMENT_PHASE_PASS', phase, 'port_namespace_only', 'media_sha256=' + sha, flush=True)


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in ('bootstrap', *CASES):
        raise SystemExit('usage: native_intro_segment_probe.py bootstrap|empty|invalid|partial|valid|valid-mock|valid-private-mock|valid-rate-mock|valid-error-mock|valid-restart|empty-mock|invalid-mock|partial-mock')
    do_test(sys.argv[1])
