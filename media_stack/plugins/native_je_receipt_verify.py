#!/usr/bin/env python3
"""Read-only independent verifier of private Jellyfin JE native HTTP receipts.

Receipts contain only HTTP status codes, actor labels and SHA256 digests; the
caller must explicitly select a disposable native-intro-* fixture with
MEDIA_STACK_NATIVE_INTRO_FIXTURE. No Jellyfin process, Internet or secrets
are needed. Do not substitute a live HAOS or production Jellyfin directory.
"""
import hashlib
import json
import pathlib
import stat

from native_intro_acceptance import ROOT

ROOT = ROOT.resolve()
SOURCE = pathlib.Path(__file__).with_name('native_je_probe.py')
ACTORS = ('A', 'B')
JS_ASSETS = ('script', 'js/plugin.js', 'bundle.js', 'bundle.js.map',
             'Configuration/jeAdmin.js')
VIEWERS = ('anonymous', 'nonadmin-A', 'nonadmin-B', 'admin')
FIELDS = {'schema', 'stage', 'source_file_sha256', 'server_version',
          'je_version', 'theintrodb_version', 'synthetic_policy_sha256',
          'two_distinct_native_nonadmin_quickconnect_sessions',
          'nonadmin_configuration_writes', 'js_asset_denials',
          'both_plugins_loaded_and_started', 'private_xml_mode_restricted'}
WRITE_FIELDS = {'actor', 'method', 'http_status', 'admin_readback_unchanged',
                'secondary_method', 'secondary_http_status',
                'secondary_method_supported',
                'admin_readback_after_secondary_unchanged'}
ASSET_FIELDS = {'asset', 'actor', 'http_status'}


def private_file(path, *, max_bytes=100_000):
    if path.is_symlink() or not path.is_file():
        raise AssertionError('missing or symlinked private native fixture evidence')
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077 or path.stat().st_size > max_bytes:
        raise AssertionError('native evidence must be private and size bounded')
    return path.read_bytes()


def verify():
    if 'native-intro-' not in ROOT.name or not ROOT.is_dir() or ROOT.is_symlink():
        raise AssertionError('not a disposable native-intro-* fixture')
    source_digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    phases = []
    for stage in ('initial', 'restart'):
        receipt_path = ROOT / f'je-{stage}-denials.redacted.json'
        raw = private_file(receipt_path)
        receipt = json.loads(raw)
        if set(receipt) != FIELDS or receipt['schema'] != 'media-stack-je-denial-v1':
            raise AssertionError('JE receipt schema mismatch')
        if (receipt['stage'] != stage or
                receipt['source_file_sha256'] != source_digest or
                receipt['server_version'] != '12.4.0' or
                receipt['je_version'] != '12.16.0.0' or
                receipt['theintrodb_version'] != '1.3.1.0' or
                not receipt['two_distinct_native_nonadmin_quickconnect_sessions'] or
                not receipt['both_plugins_loaded_and_started'] or
                not receipt['private_xml_mode_restricted']):
            raise AssertionError('native JE receipt provenance mismatch')
        events = receipt['nonadmin_configuration_writes']
        if (not isinstance(events, list) or len(events) != 2 or
                [e.get('actor') for e in events] != list(ACTORS)):
            raise AssertionError('JE receipt missing a distinct nonadmin actor')
        output = private_file(ROOT / f'je-{stage}-client.stdout.log').decode('utf-8')
        for event in events:
            if (set(event) != WRITE_FIELDS or event['method'] != 'POST' or
                    event['http_status'] not in (401, 403) or
                    event['admin_readback_unchanged'] is not True or
                    event['secondary_method'] != 'PUT' or
                    event['secondary_http_status'] not in (401, 403, 404, 405) or
                    event['secondary_method_supported'] is not
                    (event['secondary_http_status'] != 405) or
                    event['admin_readback_after_secondary_unchanged'] is not True):
                raise AssertionError('native JE HTTP denial contract failed')
            if (f"JE_NONADMIN_CONFIG_POST_DENIED_UNCHANGED {event['actor']} "
                    f"{event['http_status']}" not in output or
                    f"JE_NONADMIN_CONFIG_PUT_NO_MUTATION {event['actor']} "
                    f"{event['secondary_http_status']}" not in output):
                raise AssertionError('native client stdout disagrees with receipt')
        assets = receipt['js_asset_denials']
        if (not isinstance(assets, list) or len(assets) != len(JS_ASSETS) * len(VIEWERS) or
                {(a.get('asset'), a.get('actor')) for a in assets} !=
                {(path, viewer) for path in JS_ASSETS for viewer in VIEWERS}):
            raise AssertionError('missing JE browser asset negative coverage')
        if any(set(a) != ASSET_FIELDS or a['http_status'] not in (401, 403, 404) or
               (a['actor'] == 'admin' and a['http_status'] != 404)
               for a in assets):
            raise AssertionError('unexpected JE browser asset HTTP status')
        server_log = (ROOT / f'je-{stage}.stdout.log').read_text(errors='replace')
        for entry in ('Loaded plugin: Jellyfin Enhanced 12.16.0.0',
                      'Loaded plugin: TheIntroDB 1.3.1.0', 'Startup complete'):
            if entry not in server_log:
                raise AssertionError('native plugin boot log disagrees with receipt')
        if f'JE_NATIVE_BOTH_PINNED_PLUGINS_STARTUP_PASS {stage}' not in output:
            raise AssertionError('native stdout did not confirm boot completion')
        phases.append(receipt)
        print('REDACTED_NATIVE_JE_EVIDENCE_PASS', stage,
              'SHA256='+hashlib.sha256(raw).hexdigest(),
              'A_POST='+str(events[0]['http_status']),
              'B_POST='+str(events[1]['http_status']), flush=True)
    if (phases[0]['synthetic_policy_sha256'] != phases[1]['synthetic_policy_sha256'] or
            phases[0]['nonadmin_configuration_writes'] !=
            phases[1]['nonadmin_configuration_writes'] or
            not isinstance(phases[0]['synthetic_policy_sha256'], str) or
            len(phases[0]['synthetic_policy_sha256']) != 64 or
            private_file(ROOT / 'je-security-fields-sha256').decode() !=
            phases[0]['synthetic_policy_sha256']):
        raise AssertionError('JE security policy changed across native restart')
    xml = ROOT / 'data/jellyfin/plugins/configurations/Jellyfin.Plugin.JellyfinEnhanced.xml'
    private_file(xml, max_bytes=500_000)
    print('JE_TWO_PHASE_PRIVATE_RECEIPTS_AND_RESTART_POLICY_PASS', flush=True)


if __name__ == '__main__':
    verify()
