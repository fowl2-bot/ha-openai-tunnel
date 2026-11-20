#!/usr/bin/env python3
"""Offline pre-release source-attestation gate; independent of unit-test success.

This checks consistency of provenance/manifest/source, NOT DLL reproducibility,
a successful Nix build, real browser injection denial or a signed upstream.
"""
import hashlib
import json
from pathlib import Path
import sys
import zipfile
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'sso/experience'))
from clr_assets import audit_server_only, ManagedAssemblyError


class ReleaseBlocked(ValueError):
    pass


def digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def check_je_attestation(manifest: Path, patch: Path, bundle: Path) -> dict:
    catalog = json.loads(manifest.read_text(encoding='utf-8'))
    je = [p for p in catalog['plugins'] if p.get('slug') == 'jellyfin-enhanced']
    if len(je) != 1:
        raise ReleaseBlocked('Missing or duplicate JE manifest entry')
    entry = je[0]
    if entry.get('web_injection') is not False or entry.get('variant') != 'reviewed-server-only':
        raise ReleaseBlocked('JE must be server-only, never browser injection')
    if digest(bundle.read_bytes()) != entry.get('sha256'):
        raise ReleaseBlocked('Bundled JE archive differs from pinned manifest SHA256')
    with zipfile.ZipFile(bundle) as archive:
        if set(archive.namelist()) != {'Jellyfin.Plugin.JellyfinEnhanced.dll',
                                     'meta.json', 'source-provenance.json'}:
            raise ReleaseBlocked('Unexpected JE ZIP entries')
        provenance = json.loads(archive.read('source-provenance.json'))
        dll = archive.read('Jellyfin.Plugin.JellyfinEnhanced.dll')
    if provenance.get('assembly_sha256') != digest(dll):
        raise ReleaseBlocked('JE assembly does not match provenance')
    if provenance.get('upstream_commit') != entry.get('source_commit'):
        raise ReleaseBlocked('JE source commit differs from pinned manifest')
    if provenance.get('source_patch_sha256') != digest(patch.read_bytes()):
        raise ReleaseBlocked('JE artifact predates current hardened source patch; rebuild and reattest')
    try:
        audit_server_only(dll, require_json=True)
    except ManagedAssemblyError as exc:
        raise ReleaseBlocked('JE browser resources are still embedded') from exc
    return {'je_patch_sha256': provenance['source_patch_sha256'], 'je_bundle_sha256': entry['sha256']}


def check_reco_candidate(manifest: Path, candidate_dir: Path, patch: Path) -> dict:
    """Audit review-only Reco+ without permitting it in the image manifest."""
    catalog = json.loads(manifest.read_text(encoding='utf-8'))
    if any('reco' in p.get('slug', '').lower() for p in catalog['plugins']):
        raise ReleaseBlocked('Reco+ requires real Jellyfin load/restart before runtime selection')
    lock = json.loads((candidate_dir / 'recoplus-server-only-plugin.lock.json').read_text())
    entries = lock.get('plugins')
    if not isinstance(entries, list) or len(entries) != 1:
        raise ReleaseBlocked('Missing Reco+ review lock')
    spec = entries[0]
    if (lock.get('server_abi') != '12.4.0.0' or
            spec.get('slug') != 'recoplus-server-only' or
            spec.get('version') != '1.0.42.0' or
            spec.get('guid') != '6b1f3c52-8d0e-4f7a-9c41-2e5d7a90c3b8' or
            spec.get('web_injection') is not False or
            spec.get('archive') != 'REBASE_REQUIRED_AFTER_SHA256_VERIFICATION'):
        raise ReleaseBlocked('Unsafe or executable Reco+ candidate lock')
    archive_path = candidate_dir / 'recoplus-server-only-1.0.42.0.zip'
    if archive_path.is_symlink() or digest(archive_path.read_bytes()) != spec.get('sha256'):
        raise ReleaseBlocked('Reco+ review archive checksum mismatch')
    proof = json.loads((candidate_dir / 'recoplus-server-only.provenance.json').read_text())
    if (proof.get('upstream_commit') != '88570cfa9a2184be4328b2417e4056803849cb1b' or
            proof.get('upstream_version') != '1.0.42.0' or
            proof.get('jellyfin_abi') != '12.4' or
            proof.get('variant') != 'media-stack-recoplus-server-only-ci-not-production' or
            proof.get('source_patch_sha256') !=
            '440423dc339a2e627884e0407f009562a5beac609284e1cfd2e429dac5e7910f' or
            proof['source_patch_sha256'] != digest(patch.read_bytes())):
        raise ReleaseBlocked('Reco+ upstream/source-patch provenance mismatch')
    with zipfile.ZipFile(archive_path) as archive:
        expected = {'meta.json', 'Jellyfin.Plugin.RecoPlus.dll', 'RecoPlus.Engine.dll'}
        if set(archive.namelist()) != expected or len(archive.namelist()) != len(expected):
            raise ReleaseBlocked('Reco+ review archive has unexpected entries')
        metadata = json.loads(archive.read('meta.json'))
        if (metadata.get('guid') != spec['guid'] or
                metadata.get('version') != spec['version'] or
                metadata.get('targetAbi') != '12.4.0.0' or
                metadata.get('autoUpdate') is not False):
            raise ReleaseBlocked('Unsafe Reco+ plugin metadata')
        for dll, name in (('Jellyfin.Plugin.RecoPlus.dll', 'plugin_sha256'),
                          ('RecoPlus.Engine.dll', 'engine_sha256')):
            raw = archive.read(dll)
            if digest(raw) != proof.get(name):
                raise ReleaseBlocked('Reco+ compiled assembly changed after review')
            try:
                audit_server_only(raw)
            except ManagedAssemblyError as exc:
                raise ReleaseBlocked('Reco+ browser resources embedded') from exc
    return {'reco_candidate_sha256': spec['sha256'], 'installable': False}


def main() -> int:
    stack = Path(__file__).resolve().parent.parent
    try:
        result = check_je_attestation(stack / 'plugins/manifest.json',
                                      stack / 'sso/experience/patch_je_server_only.py',
                                      stack / 'plugins/vendor/je-server-only-12.16.0.0.zip')
        reco = check_reco_candidate(stack / 'plugins/manifest.json',
                                    stack / 'plugins/candidates',
                                    stack / 'sso/experience/patch_recoplus_server_only.py')
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f'RELEASE BLOCKED (offline JE attestation): {exc}', file=sys.stderr)
        return 1
    print('JE source/CLR provenance consistency: PASS', result)
    print('Reco+ source/CLR review candidate: PASS', reco)
    print('Nix/Docker/WebKit and real Jellyfin/Seerr startup/restart remain UNVERIFIED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
