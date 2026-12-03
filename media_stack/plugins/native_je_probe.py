#!/usr/bin/env python3
"""Real native Jellyfin 12.4 JE 12.16 server-only least-privilege probe.

Run in `unshare -Urn` after scratch setup and initial bootstrap. Does not start
Seerr or contact the Internet; Seerr URL and secret are synthetic loopback
configuration values, never real application credentials.
"""
import hashlib
import json
import os
import pathlib
import secrets
import signal
import subprocess
import sys

from native_intro_acceptance import BIN, FFMPEG, LIBS, ROOT, loopback
from native_jellyfin_dual_session import api, expect, wait_ready, make_household_user, quick_connect

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'sso/experience'))
from je_seerr import configure, select_plugin

KEY_NAME = 'je-synthetic-test-key'
EXPECTED_NAME = ('JE Household A', 'JE Household B')
# Jellyfin may persist unrelated plugin defaults/counters on a clean restart.
# Assert the exact security-sensitive policy, not volatile entire config JSON.
PRIVILEGED_FIELDS = (
    'JellyseerrEnabled', 'JellyseerrUrls', 'JellyseerrApiKey',
    'JellyseerrAutoImportUsers', 'JellyseerrShowSearchResults',
    'JellyseerrShowAdvanced', 'JellyseerrEnable4KRequests',
    'JellyseerrEnable4KTvRequests', 'JellyseerrShowReportButton',
    'RecommendationsPageEnabled', 'DisableScriptInjectionMiddleware',
    'DisableBrandingMiddleware',
)


def status(method, endpoint, *, token=None, expect_status=(200,), device='je-review'):
    code, payload = api(method, endpoint, token=token, device=device)
    if code not in expect_status:
        raise AssertionError(f'JE privacy endpoint {endpoint} returned unexpected HTTP {code}')
    return code, payload


def checked_public_json(endpoint, token, synthetic_key):
    code, result = status('GET', endpoint, token=token)
    if not isinstance(result, dict) or synthetic_key in json.dumps(result):
        raise AssertionError('JE public endpoint leaked synthetic server-wide Seerr key')
    return result


def start_probe(verify_restart=False):
    loopback()
    if not (ROOT / 'admin-password').is_file() or not (ROOT / 'fixture-library-id').is_file():
        raise AssertionError('native JE fixture must be bootstrapped first')
    for p in (BIN, FFMPEG, LIBS):
        if not p or not p.exists():
            raise AssertionError('Missing pinned native Jellyfin runtime path')
    password = (ROOT / 'admin-password').read_text()
    synthetic_file = ROOT / KEY_NAME
    if verify_restart:
        if not synthetic_file.is_file() or synthetic_file.is_symlink() or synthetic_file.stat().st_mode & 0o077:
            raise AssertionError('missing or unsafe private synthetic test key')
        synthetic_key = synthetic_file.read_text()
    else:
        if synthetic_file.exists():
            raise AssertionError('native JE seed needs a newly bootstrapped fixture')
        synthetic_key = secrets.token_urlsafe(48)
        with synthetic_file.open('x') as secretfile:
            secretfile.write(synthetic_key)
        synthetic_file.chmod(0o600)
    data = ROOT / 'data/jellyfin'
    env = os.environ.copy()
    env.update({'HOME': str(ROOT / 'home'), 'LD_LIBRARY_PATH': str(LIBS),
                'DOTNET_SYSTEM_GLOBALIZATION_INVARIANT': '0',
                'DOTNET_CLI_TELEMETRY_OPTOUT': '1',
                'MEDIA_EXPERIENCE_DISPOSABLE': '1'})
    args = [str(BIN), '--ffmpeg', str(FFMPEG), '--nowebclient', '--nonetchange',
            '-d', str(data), '-c', str(data / 'config'),
            '-C', str(data / 'cache'), '-l', str(data / 'log')]
    name = 'restart' if verify_restart else 'initial'
    log = ROOT / ('je-' + name + '.stdout.log')
    with log.open('wb') as stream:
        server = subprocess.Popen(args, env=env, cwd=ROOT,
                                  stdout=stream, stderr=subprocess.STDOUT,
                                  start_new_session=True)
        try:
            wait_ready(server)
            auth = expect('POST', '/Users/AuthenticateByName',
                          data={'Username': 'admin', 'Pw': password})
            admin = auth.get('AccessToken')
            del password
            if not isinstance(admin, str) or len(admin) < 20:
                raise AssertionError('disposable native admin sign-in failed')
            plugins = expect('GET', '/Plugins', token=admin)
            je_id = select_plugin(plugins)
            if len([entry for entry in plugins if entry.get('Name') == 'TheIntroDB'
                    and entry.get('Status') == 'Active']) != 1:
                raise AssertionError('pinned TheIntroDB did not load alongside JE')
            if verify_restart:
                users = expect('GET', '/Users', token=admin)
                selected = []
                for expected_name in EXPECTED_NAME:
                    matches = [u for u in users if u.get('Name') == expected_name]
                    if len(matches) != 1:
                        raise AssertionError('JE review user missing after restart')
                    selected.append(matches[0]['Id'])
            else:
                selected = [make_household_user(admin, expected_name) for expected_name in EXPECTED_NAME]
            if selected[0] == selected[1]:
                raise AssertionError('JE review selected same user identity twice')
            a = quick_connect(admin, selected[0], 'je-review-user-a')
            b = quick_connect(admin, selected[1], 'je-review-user-b')
            if a == b:
                raise AssertionError('JE review users shared access bearer')
            print('JE_TWO_DISTINCT_NATIVE_NONADMIN_SESSION_PASS', name, flush=True)
            if not verify_restart:
                prior_disposable = os.environ.get('MEDIA_EXPERIENCE_DISPOSABLE')
                os.environ['MEDIA_EXPERIENCE_DISPOSABLE'] = '1'
                try:
                    result = configure('http://127.0.0.1:8096', admin,
                                       'http://127.0.0.1:5056', synthetic_key, apply=True)
                finally:
                    if prior_disposable is None:
                        os.environ.pop('MEDIA_EXPERIENCE_DISPOSABLE', None)
                    else:
                        os.environ['MEDIA_EXPERIENCE_DISPOSABLE'] = prior_disposable
                if result.get('web_injection') is not False:
                    raise AssertionError('JE unexpected Web injection')
                print('JE_SYNTHETIC_SERVER_ONLY_ADMIN_CONFIGURATION_PASS', flush=True)
            privileged_path = '/Plugins/' + je_id + '/Configuration'
            cfg = expect('GET', privileged_path, token=admin)
            if (cfg.get('JellyseerrApiKey') != synthetic_key or
                    cfg.get('DisableScriptInjectionMiddleware') is not True or
                    cfg.get('JellyseerrAutoImportUsers') is not False or
                    cfg.get('JellyseerrShowAdvanced') is not False):
                raise AssertionError('JE persisted admin configuration did not retain safe settings')
            # Hash exact policy fields including synthetic secret. A native
            # startup may fill unrelated defaults, so the security invariant
            # is stronger and more accurate than hashing volatile full JSON.
            if any(field not in cfg for field in PRIVILEGED_FIELDS):
                raise AssertionError('JE security-sensitive config schema changed')
            security_values = {field: cfg[field] for field in PRIVILEGED_FIELDS}
            expected_digest = hashlib.sha256(json.dumps(
                security_values, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            digest_path = ROOT / 'je-security-fields-sha256'
            if verify_restart:
                if (not digest_path.is_file() or digest_path.is_symlink() or
                        digest_path.stat().st_mode & 0o077 or
                        digest_path.read_text() != expected_digest):
                    raise AssertionError('security-sensitive JE fields changed across restart')
            else:
                with digest_path.open('x') as digest_file:
                    digest_file.write(expected_digest)
                digest_path.chmod(0o600)
            print('JE_ADMIN_PRIVATE_CONFIG_PERSISTED_PASS', name, flush=True)
            denial_receipts = []  # redacted native HTTP result codes only
            asset_receipts = []
            for label, token in (('A', a), ('B', b)):
                denied, _ = api('GET', '/Plugins/' + je_id + '/Configuration',
                                token=token, device='je-review-user-' + label.lower())
                if denied not in (401, 403, 404):
                    raise AssertionError(f'JE private plugin settings exposed to {label}: HTTP {denied}')
                # Real attempted privileged mutation, not just HTTP GET.
                # This is a disposable server with a synthetic key. Attack
                # payload explicitly tries enabling JS and automatic Seerr
                # imports; neither must change even transiently.
                attempted = dict(cfg)
                attempted.update({
                    'JellyseerrApiKey': 'forged-synthetic-' + label + '-' + synthetic_key,
                    'JellyseerrAutoImportUsers': True,
                    'DisableScriptInjectionMiddleware': False,
                    'JellyseerrShowAdvanced': True,
                })
                write_code, _ = api('POST', privileged_path, token=token,
                                    device='je-review-user-' + label.lower(),
                                    data=attempted)
                if write_code not in (401, 403):
                    raise AssertionError(f'JE privileged POST did not deny nonadmin {label}: HTTP {write_code}')
                admin_readback = expect('GET', privileged_path, token=admin)
                if admin_readback != cfg:
                    raise AssertionError('JE privileged configuration was mutated by nonadmin POST ' + label)
                print('JE_NONADMIN_CONFIG_POST_DENIED_UNCHANGED', label, write_code, flush=True)
                # Jellyfin normally exposes POST for this route. PUT is also
                # probed to ensure it never accidentally changes config; 405
                # means unsupported method, NOT independent auth proof.
                put_code, _ = api('PUT', privileged_path, token=token,
                                  device='je-review-user-' + label.lower(),
                                  data=attempted)
                if put_code not in (401, 403, 404, 405):
                    raise AssertionError(f'JE privileged PUT accepted or unexpected for {label}: {put_code}')
                if expect('GET', privileged_path, token=admin) != cfg:
                    raise AssertionError('JE privileged settings changed after nonadmin PUT ' + label)
                print('JE_NONADMIN_CONFIG_PUT_NO_MUTATION', label, put_code, flush=True)
                denial_receipts.append({
                    'actor': label,
                    'method': 'POST', 'http_status': write_code,
                    'admin_readback_unchanged': True,
                    'secondary_method': 'PUT', 'secondary_http_status': put_code,
                    'secondary_method_supported': put_code != 405,
                    'admin_readback_after_secondary_unchanged': True,
                })
                private = checked_public_json('/JellyfinEnhanced/private-config', token, synthetic_key)
                if private != {}:
                    raise AssertionError('JE private-config contains nonadmin fields')
                bootstrap = checked_public_json('/JellyfinEnhanced/bootstrap', token, synthetic_key)
                if bootstrap.get('privateConfig') not in (None, {}):
                    raise AssertionError('JE bootstrap includes nonadmin privateConfig')
                denied_roster, _ = api('GET', '/JellyfinEnhanced/jellyseerr/user',
                                       token=token, device='je-review-user-' + label.lower())
                if denied_roster not in (401, 403, 404):
                    raise AssertionError('nonadmin user can enumerate Seerr roster')
                checked_public_json('/JellyfinEnhanced/public-config', token, synthetic_key)
            for token in (None, admin):
                checked_public_json('/JellyfinEnhanced/public-config', token, synthetic_key)
            for endpoint in ('script', 'js/plugin.js', 'bundle.js',
                             'bundle.js.map', 'Configuration/jeAdmin.js'):
                # Do not infer anonymous safety from only an admin route:
                # the real HTTP origin must serve neither authorization state.
                for viewer, token in (('anonymous', None), ('nonadmin-A', a),
                                      ('nonadmin-B', b), ('admin', admin)):
                    code, _ = api('GET', '/JellyfinEnhanced/' + endpoint, token=token)
                    if code not in (401, 403, 404):
                        raise AssertionError('JE browser asset exposed to ' + viewer + ': ' + endpoint)
                    if viewer == 'admin' and code != 404:
                        raise AssertionError('JE admin browser route expected 404: ' + endpoint)
                    asset_receipts.append({
                        'asset': endpoint, 'actor': viewer, 'http_status': code,
                    })
            file = data / 'plugins/configurations/Jellyfin.Plugin.JellyfinEnhanced.xml'
            if not file.is_file() or file.is_symlink() or file.stat().st_mode & 0o077:
                raise AssertionError('native JE plugin XML secrets were readable by other UIDs')
            print('JE_NATIVE_PRIVACY_MATRIX_PASS', name,
                  'two_nonadmins=True', 'public_config_clean=True',
                  'no_js_assets=True', 'private_xml=True', flush=True)
            for token, device in ((a, 'je-review-user-a'),
                                  (b, 'je-review-user-b'), (admin, 'je-review')):
                status('POST', '/Sessions/Logout', token=token,
                       device=device, expect_status=(204,))
        finally:
            try:
                os.killpg(server.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(server.pid, signal.SIGKILL)
                server.wait(timeout=5)
    logs = log.read_text(errors='replace')
    for expected in ('Loaded plugin: Jellyfin Enhanced 12.16.0.0',
                     'Loaded plugin: TheIntroDB 1.3.1.0', 'Startup complete'):
        if expected not in logs:
            raise AssertionError('native Jellyfin failed source-pinned plugin load: ' + expected)
    # This is a genuine API-client receipt written only after BOTH users'
    # negative HTTP checks and native startup proof have passed. It records
    # no password, bearer, Seerr key, cookie, UUID, URL or HTTP body.
    if len(denial_receipts) != 2 or [entry['actor'] for entry in denial_receipts] != ['A', 'B']:
        raise AssertionError('missing one native JE principal receipt')
    if len(asset_receipts) != 5 * 4:
        raise AssertionError('missing native JE asset privacy checks')
    redacted = {
        'schema': 'media-stack-je-denial-v1', 'stage': name,
        'source_file_sha256': hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(),
        'server_version': '12.4.0', 'je_version': '12.16.0.0',
        'theintrodb_version': '1.3.1.0',
        'synthetic_policy_sha256': expected_digest,
        'two_distinct_native_nonadmin_quickconnect_sessions': True,
        'nonadmin_configuration_writes': denial_receipts,
        'js_asset_denials': asset_receipts,
        'both_plugins_loaded_and_started': True,
        'private_xml_mode_restricted': True,
    }
    receipt_path = ROOT / ('je-' + name + '-denials.redacted.json')
    if receipt_path.exists() or receipt_path.is_symlink():
        raise AssertionError('refusing to overwrite native JE evidence receipt')
    if verify_restart:
        prior = ROOT / 'je-initial-denials.redacted.json'
        if not prior.is_file() or prior.is_symlink() or prior.stat().st_mode & 0o077:
            raise AssertionError('no private initial native JE receipt to compare')
        earlier = json.loads(prior.read_text())
        if (earlier.get('schema') != redacted['schema'] or
                earlier.get('stage') != 'initial' or
                earlier.get('synthetic_policy_sha256') != expected_digest or
                earlier.get('nonadmin_configuration_writes') != denial_receipts or
                earlier.get('source_file_sha256') != redacted['source_file_sha256']):
            raise AssertionError('native restart receipt disagrees with prior A/B results')
    receipt_bytes = (json.dumps(redacted, indent=2, sort_keys=True) + '\n').encode()
    fd = os.open(receipt_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                 getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'wb') as evidence:
        evidence.write(receipt_bytes)
    if receipt_path.stat().st_mode & 0o077:
        raise AssertionError('redacted native receipt is not private')
    print('JE_NATIVE_REDACTED_DENIAL_RECEIPT_PASS', name,
          'sha256=' + hashlib.sha256(receipt_bytes).hexdigest(), flush=True)
    print('JE_NATIVE_BOTH_PINNED_PLUGINS_STARTUP_PASS', name, 'exit=', server.returncode, flush=True)


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in ('test', 'verify-restart'):
        raise SystemExit('usage: native_je_probe.py test|verify-restart')
    start_probe(verify_restart=sys.argv[1] == 'verify-restart')
