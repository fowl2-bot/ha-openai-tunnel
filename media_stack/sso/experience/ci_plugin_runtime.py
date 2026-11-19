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

from package_server_only import DLL as JE_DLL, ARCHIVE as JE_ARCHIVE, GUID as JE_GUID
from package_server_only import sha, ABI, VERSION as JE_VERSION
from package_recoplus_server_only import (PLUGIN as RECO_DLL, ENGINE as RECO_ENGINE,
                                           ARCHIVE as RECO_ARCHIVE, GUID as RECO_GUID,
                                           VERSION as RECO_VERSION)

SPECS = {
    'je': {'slug': 'jellyfin-enhanced-server-only', 'guid': JE_GUID,
           'version': JE_VERSION, 'archive': JE_ARCHIVE, 'dlls': [JE_DLL],
           'config': 'Jellyfin.Plugin.JellyfinEnhanced.xml'},
    'recoplus': {'slug': 'recoplus-server-only', 'guid': RECO_GUID,
                'version': RECO_VERSION, 'archive': RECO_ARCHIVE,
                'dlls': [RECO_DLL, RECO_ENGINE], 'config': 'Jellyfin.Plugin.RecoPlus.xml'},
}


def run(runtime_path, bundle_path, *, variant='je'):
    expected = SPECS[variant]
    spec = importlib.util.spec_from_file_location('cross_stream_runtime', runtime_path)
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)
    manifest = json.loads(Path(bundle_path).read_text(encoding='utf-8'))
    plugin = manifest['plugins'][0]
    assert len(manifest['plugins']) == 1
    assert manifest['server_abi'] == ABI
    assert plugin['guid'] == expected['guid'] and plugin['version'] == expected['version']
    assert plugin['slug'] == expected['slug']
    assert plugin['web_injection'] is False
    # Absolute Nix store paths are created by the eventual 2.6 derivation,
    # not by the source-build job. Actions artifacts travel between runners:
    # *never* use the producer's ephemeral archive path after downloading.
    # Rebase only this fully reviewed filename to the local artifact directory,
    # after independently checking the pinned SHA256. The manager still sees
    # an absolute, immutable-by-contract archive path as it does in Nix.
    archive = Path(bundle_path).parent / expected['archive']
    assert archive.is_file() and not archive.is_symlink()
    assert plugin['sha256'] == sha(archive.read_bytes())
    with tempfile.TemporaryDirectory(prefix='media-plugin-runtime-ci-') as temp:
        root = Path(temp)
        plugin['archive'] = str(archive.resolve())
        installed_lock = root / 'installer.lock.json'
        installed_lock.write_text(json.dumps(manifest))
        data = root / 'data'
        data.mkdir(mode=0o700)
        # 2.6's transaction journal intentionally uses module-global DATA;
        # override this *only* inside the fresh disposable fixture, as the
        # standalone runtime normally receives its DATA at import time.
        runtime.DATA = data
        options = data / 'options.json'
        options.write_text(json.dumps({'plugins': [plugin['slug']]}))
        assert runtime.run('plan', options, installed_lock, data=data)['desired'] == [plugin['slug']]
        assert not (data / 'jellyfin').exists(), 'Plan unexpectedly mutated persistent state'
        assert runtime.run('apply', options, installed_lock, data=data)['result'] == 'changed'
        assert runtime.run('verify', options, installed_lock, data=data)['verified'] == [plugin['slug']]
        target = data / ('jellyfin/plugins/media-stack-' + expected['slug'])
        assembly = target / expected['dlls'][0]
        from zipfile import ZipFile
        with ZipFile(archive) as plugin_zip:
            for dll in expected['dlls']:
                assert (target / dll).read_bytes() == plugin_zip.read(dll)
        meta = json.loads((target / 'meta.json').read_text())
        assert meta['autoUpdate'] is False and meta['targetAbi'] == ABI
        assert runtime.run('apply', options, installed_lock, data=data)['result'] == 'unchanged'
        # Jellyfin can alter its plugin status on restart without changing
        # the pinned binary. Full media-stack restart is separately tested.
        meta['status'] = 'Active'
        (target / 'meta.json').write_text(json.dumps(meta))
        assert runtime.run('verify', options, installed_lock, data=data)['verified'] == [plugin['slug']]
        # Tampered assemblies MUST never validate. Restore only after failure.
        original = assembly.read_bytes()
        assembly.write_bytes(original + b'bad')
        try:
            runtime.run('verify', options, installed_lock, data=data)
        except runtime.PluginError:
            pass
        else:
            raise AssertionError('Plugin-runtime trusted a modified server plugin assembly')
        assembly.write_bytes(original)
        # Both plugins have private persistent state. JE's XML can store a
        # powerful Seerr global key; both must survive disable/reinstall.
        config = data / 'jellyfin/plugins/configurations'
        config.mkdir(mode=0o700)
        xml = config / expected['config']
        xml.write_text('<PluginConfiguration><Sentinel>keep</Sentinel></PluginConfiguration>')
        xml.chmod(0o600)
        options.write_text(json.dumps({'plugins': []}))
        assert runtime.run('apply', options, installed_lock, data=data)['result'] == 'changed'
        assert xml.read_text().endswith('</PluginConfiguration>')
        assert not target.exists()
        options.write_text(json.dumps({'plugins': [plugin['slug']]}))
        assert runtime.run('apply', options, installed_lock, data=data)['result'] == 'changed'
        assert runtime.run('verify', options, installed_lock, data=data)['verified'] == [plugin['slug']]
        assert xml.is_file()
        print('Offline 2.6 ' + variant + ' install/verify/tamper/rollback/config preservation passed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--variant', choices=sorted(SPECS), default='je')
    args = parser.parse_args()
    run(args.runtime, args.bundle, variant=args.variant)


if __name__ == '__main__':
    main()
