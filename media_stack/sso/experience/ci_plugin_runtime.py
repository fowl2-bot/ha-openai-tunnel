#!/usr/bin/env python3
"""Disposable cross-stream contract: install our reviewed ZIP using 2.6 runtime.

Never imports the production Nix bundle or connects to HAOS. Everything lives
in temporary paths. The source of runtime.py is pinned as a read-only checkout
in GitHub Actions; that stream retains ownership of installation mechanics.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile

from package_server_only import DLL, ARCHIVE, GUID, sha, ABI, VERSION


def run(runtime_path, bundle_path):
    spec = importlib.util.spec_from_file_location('cross_stream_runtime', runtime_path)
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)
    manifest = json.loads(Path(bundle_path).read_text(encoding='utf-8'))
    plugin = manifest['plugins'][0]
    assert len(manifest['plugins']) == 1
    assert manifest['server_abi'] == ABI
    assert plugin['guid'] == GUID and plugin['version'] == VERSION
    assert plugin['slug'] == 'jellyfin-enhanced-server-only'
    assert plugin['web_injection'] is False
    assert plugin['sha256'] == sha(Path(plugin['archive']).read_bytes())
    with tempfile.TemporaryDirectory(prefix='je-runtime-ci-') as temp:
        root = Path(temp)
        data = root / 'data'
        data.mkdir(mode=0o700)
        # 2.6's transaction journal intentionally uses module-global DATA;
        # override this *only* inside the fresh disposable fixture, as the
        # standalone runtime normally receives its DATA at import time.
        runtime.DATA = data
        options = data / 'options.json'
        options.write_text(json.dumps({'plugins': [plugin['slug']]}))
        assert runtime.run('plan', options, bundle_path, data=data)['desired'] == [plugin['slug']]
        assert not (data / 'jellyfin').exists(), 'Plan unexpectedly mutated persistent state'
        assert runtime.run('apply', options, bundle_path, data=data)['result'] == 'changed'
        assert runtime.run('verify', options, bundle_path, data=data)['verified'] == [plugin['slug']]
        target = data / 'jellyfin/plugins/media-stack-jellyfin-enhanced-server-only'
        assembly = target / DLL
        from zipfile import ZipFile
        with ZipFile(plugin['archive']) as archive:
            assert assembly.read_bytes() == archive.read(DLL)
        meta = json.loads((target / 'meta.json').read_text())
        assert meta['autoUpdate'] is False and meta['targetAbi'] == ABI
        assert runtime.run('apply', options, bundle_path, data=data)['result'] == 'unchanged'
        # Jellyfin can alter its plugin status on restart without changing
        # the pinned binary. Full media-stack restart is separately tested.
        meta['status'] = 'Active'
        (target / 'meta.json').write_text(json.dumps(meta))
        assert runtime.run('verify', options, bundle_path, data=data)['verified'] == [plugin['slug']]
        # Tampered assemblies MUST never validate. Restore only after failure.
        original = assembly.read_bytes()
        assembly.write_bytes(original + b'bad')
        try:
            runtime.run('verify', options, bundle_path, data=data)
        except runtime.PluginError:
            pass
        else:
            raise AssertionError('Plugin-runtime trusted a modified JE assembly')
        assembly.write_bytes(original)
        # This DLL has a private config containing a global Seerr key in real
        # deployments. Disabling the plugin must preserve that XML untouched.
        config = data / 'jellyfin/plugins/configurations'
        config.mkdir(mode=0o700)
        xml = config / 'Jellyfin.Plugin.JellyfinEnhanced.xml'
        xml.write_text('<PluginConfiguration><Sentinel>keep</Sentinel></PluginConfiguration>')
        xml.chmod(0o600)
        options.write_text(json.dumps({'plugins': []}))
        assert runtime.run('apply', options, bundle_path, data=data)['result'] == 'changed'
        assert xml.read_text().endswith('</PluginConfiguration>')
        assert not target.exists()
        options.write_text(json.dumps({'plugins': [plugin['slug']]}))
        assert runtime.run('apply', options, bundle_path, data=data)['result'] == 'changed'
        assert runtime.run('verify', options, bundle_path, data=data)['verified'] == [plugin['slug']]
        assert xml.is_file()
        print('Offline 2.6 plugin-runtime install/verify/tamper/rollback and config preservation passed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--bundle', type=Path, required=True)
    args = parser.parse_args()
    run(args.runtime, args.bundle)


if __name__ == '__main__':
    main()
