#!/usr/bin/env python3
"""Offline Jellyfin plugin installer: pinned archives, atomic state, no Web injection.

The archives are fetched and SHA256 checked by Nix *at image build*, not at
boot. Only explicitly enabled, known server-only plugins may be installed.
User-supplied plugin directories and Jellyfin's plugin configurations are left
untouched. Runs as root before runit starts Jellyfin; no HTTP listener.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get('MEDIA_STACK_DATA_DIR', '/data'))
BUNDLES = Path(os.environ.get('MEDIA_STACK_PLUGIN_BUNDLES', '/etc/media-stack/plugins.json'))
MAX_ARCHIVE = 30 * 1024 * 1024
MAX_EXPANDED = 75 * 1024 * 1024
MAX_FILES = 200
MANAGED = 'media-stack-'
MARKER = '.media-stack-managed.json'
SLUG = re.compile(r'^[a-z][a-z0-9-]{1,49}$')
SHA256 = re.compile(r'^[a-f0-9]{64}$')
GUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
VERSION = re.compile(r'^\d+\.\d+\.\d+\.\d+$')
# Jellyfin creates temporary PNGs beside some plugin assemblies.
# Jellyfin extracts the plugin's embedded icon into its directory, possibly
# by first creating a randomized temporary PNG. Those are data, not binaries.
ICON_TEMP = re.compile(r'^jellyfin-plugin-[a-z0-9_-]+\.png(?:\.[a-z0-9]{8}\.[a-z0-9]{3})?$')
PLUGIN_DIR_MODE = 0o1770  # root-owned, media-group writable, sticky
JELLYFIN_UID = 2105
MEDIA_GID = 2100
# Only the locally rebuilt source-reviewed TheIntroDB may ever be activated.
INTRO_SAFE_ZIP = 'b50fe4192ca63a25f3f062b4e5373cbedc3892d339c5966ff441403e5c2df369'
INTRO_SOURCE = '59b2e5aad727cb89ce95ca44e68827c5c246bd2b'
INTRO_GUID = 'c9e41b95-63e4-45e2-9db6-b83df21ae5e7'
INTRO_PATCH = '81add33dc1881113158bd26804bc0089a1a158546b384b4b5355aa97011e7710'


class PluginError(RuntimeError):
    pass


def safe_dir(path: Path, *, create=False, mode=0o750):
    for part in (path, *path.parents):
        if part.is_symlink():
            raise PluginError(f'Symlinked directory not permitted: {part}')
    if create:
        path.mkdir(parents=True, exist_ok=True)
        os.chmod(path, mode)
    elif not path.is_dir():
        raise PluginError(f'Directory missing: {path}')


def no_symlinks(root: Path):
    safe_dir(root)
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            p = Path(base) / name
            if p.is_symlink() or not (p.is_dir() or p.is_file()):
                raise PluginError(f'Unsafe plugin object: {p}')


def read_bundles(path=BUNDLES):
    data = json.loads(path.read_text(encoding='utf-8'))
    if not VERSION.fullmatch(data.get('server_abi', '')):
        raise PluginError('Missing pinned server ABI')
    # Prevent accidental use of a lock manifest built for a different server.
    if data['server_abi'] != '12.4.0.0':
        raise PluginError('Unsupported Jellyfin ABI: ' + data['server_abi'])
    result = {}
    seen_guids = set()
    for p in data.get('plugins', []):
        if not SLUG.fullmatch(p.get('slug', '')) or p['slug'] in result:
            raise PluginError('Duplicate or invalid plugin slug')
        if (not GUID.fullmatch(p.get('guid', '')) or p['guid'] in seen_guids or
                not VERSION.fullmatch(p.get('version', '')) or
                not VERSION.fullmatch(p.get('target_abi', '')) or
                not SHA256.fullmatch(p.get('sha256', ''))):
            raise PluginError('Invalid or duplicate pinned plugin metadata')
        if (tuple(map(int, p['target_abi'].split('.'))) >
                tuple(map(int, data['server_abi'].split('.')))):
            raise PluginError('Plugin requires newer Jellyfin: ' + p['slug'])
        if p.get('web_injection') is not False:
            raise PluginError('Web-injecting plugins prohibited on shared HA origin')
        # Manifest input is curated at build; the runtime must not reach the network.
        archive = p.get('archive', '')
        if not archive or not Path(archive).is_absolute():
            raise PluginError('Plugin archive must be local: ' + p['slug'])
        result[p['slug']] = p
        seen_guids.add(p['guid'])
    return result


def enabled(path: Path, known):
    if not path.exists():
        return []
    if path.is_symlink():
        raise PluginError('Symlinked Supervisor options prohibited')
    opts = json.loads(path.read_text(encoding='utf-8'))
    requested = opts.get('plugins', [])
    if not isinstance(requested, list) or any(type(v) is not str for v in requested):
        raise PluginError('Supervisor plugins option must be a list of names')
    if len(set(requested)) != len(requested) or not set(requested) <= set(known):
        raise PluginError('Unknown or duplicated Jellyfin plugin option')
    # Upstream 1.3.1.0 permits unscoped fetches and outbound telemetry on
    # the initial load. The reviewed source patch makes both paths fail closed
    # with a missing/invalid library GUID whitelist, before post-start setup.
    if 'theintrodb' in requested:
        intro = known['theintrodb']
        if (intro.get('variant') != 'reviewed-fail-closed' or
                intro.get('source_commit') != INTRO_SOURCE or
                intro.get('source_patch_sha256') != INTRO_PATCH or
                intro.get('sha256') != INTRO_SAFE_ZIP):
            raise PluginError('TheIntroDB requires the reviewed safe source build')
        libraries = opts.get('intro_libraries')
        if (type(libraries) is not list or not 1 <= len(libraries) <= 24 or
                any(type(n) is not str or n != n.strip() or
                    not 1 <= len(n) <= 90 or n in ('.', '..') or
                    '/' in n or '\\' in n or '\x00' in n for n in libraries) or
                len(set(libraries)) != len(libraries)):
            raise PluginError('TheIntroDB needs an explicit unique library allowlist')
    return sorted(requested)


def checksum(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def is_runtime_icon_temp(p: Path, root: Path) -> bool:
    # Only Jellyfin-owned, non-executable plugin icon PNGs may vary.
    if p.parent != root or not ICON_TEMP.fullmatch(p.name):
        return False
    st = p.stat(follow_symlinks=False)
    return (stat.S_ISREG(st.st_mode) and st.st_uid == JELLYFIN_UID and
            not st.st_mode & 0o111 and st.st_size <= 2 * 1024 * 1024)


def plugin_files(path):
    no_symlinks(path)
    return {str(p.relative_to(path)): checksum(p) for p in sorted(path.rglob('*'))
            if p.is_file() and p.name not in (MARKER, 'meta.json') and
            not is_runtime_icon_temp(p, path)}


def secure_runtime_directory(path: Path, *, apply=False) -> None:
    # Jellyfin's media group can create temporary files, but the sticky bit
    # prevents it unlinking root-owned locked assemblies/marker. Other media
    # services cannot traverse Jellyfin's private /data/jellyfin parent.
    st = path.stat(follow_symlinks=False)
    if (not stat.S_ISDIR(st.st_mode) or
            st.st_uid != (0 if os.geteuid() == 0 else os.geteuid()) or
            (os.geteuid() == 0 and st.st_gid not in (0, MEDIA_GID)) or
            stat.S_IMODE(st.st_mode) not in (0o755, PLUGIN_DIR_MODE)):
        raise PluginError('Unsafe managed plugin directory permissions')
    if apply:
        if os.geteuid() == 0:
            os.chown(path, 0, MEDIA_GID, follow_symlinks=False)
        path.chmod(PLUGIN_DIR_MODE)
    elif stat.S_IMODE(st.st_mode) != PLUGIN_DIR_MODE or (
            os.geteuid() == 0 and st.st_gid != MEDIA_GID):
        raise PluginError('Managed plugin directory missing sticky runtime permissions')


def verify_installed(path: Path):
    no_symlinks(path)
    marker_path = path / MARKER
    if marker_path.is_symlink() or not marker_path.is_file():
        raise PluginError(f'Unmanaged plugin directory collision: {path.name}')
    marker = json.loads(marker_path.read_text(encoding='utf-8'))
    if marker.get('files') != plugin_files(path):
        raise PluginError(f'Installed plugin modified outside manager: {path.name}')
    # Jellyfin is allowed to update status/change log in meta.json, but not
    # the plugin's pinned ABI/identity/assembly bytes.
    meta_path = path / 'meta.json'
    if meta_path.is_symlink() or not meta_path.is_file():
        raise PluginError('Missing installed plugin metadata')
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    if (str(meta.get('guid', '')).lower() != marker.get('guid') or
            meta.get('version') != marker.get('version') or
            meta.get('targetAbi') != marker.get('target_abi') or
            meta.get('autoUpdate') is not False):
        raise PluginError('Installed plugin identity/ABI was modified')
    return marker


def validate_zip(p, raw: bytes):
    if len(raw) > MAX_ARCHIVE or hashlib.sha256(raw).hexdigest() != p['sha256']:
        raise PluginError('Archive SHA256/size mismatch: ' + p['slug'])
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise PluginError('Invalid plugin ZIP: ' + p['slug']) from exc
    names = set()
    total = 0
    if len(z.infolist()) > MAX_FILES:
        raise PluginError('Plugin archive has too many files')
    for entry in z.infolist():
        posix = PurePosixPath(entry.filename)
        if (not entry.filename or '\\' in entry.filename or
                posix.is_absolute() or any(seg in ('..', '.', '') for seg in entry.filename.split('/')) or
                len(posix.parts) > 8):
            raise PluginError('Unsafe ZIP path')
        if entry.filename.endswith('/'):
            continue
        key = entry.filename.casefold()
        if key in names:
            raise PluginError('Duplicate plugin path')
        names.add(key)
        if not stat.S_ISREG((entry.external_attr >> 16) & 0o170000) and ((entry.external_attr >> 16) & 0o170000):
            raise PluginError('Non-regular plugin ZIP entry')
        total += entry.file_size
        if total > MAX_EXPANDED:
            raise PluginError('Plugin exceeds expanded size limit')
        if posix.suffix.lower() in ('.js', '.html', '.htm', '.wasm', '.sh', '.py'):
            raise PluginError('Executable/web asset prohibited in trusted server-only plugin')
    if 'meta.json' not in names or not any(x.endswith('.dll') for x in names):
        raise PluginError('Missing Jellyfin plugin metadata or assembly')
    meta = json.loads(z.read('meta.json').decode('utf-8'))
    if any(str(meta.get(k, '')).lower() != str(p[k]).lower()
           for k in ('guid', 'version')) or meta.get('targetAbi') != p['target_abi']:
        raise PluginError('Jellyfin plugin ABI/identity mismatch: ' + p['slug'])
    if meta.get('name') != p['name']:
        raise PluginError('Jellyfin plugin display name mismatch')
    return z


def prepare(p, dest: Path):
    source = Path(p['archive'])
    if source.is_symlink() or not source.is_file():
        raise PluginError('Pinned archive missing/unsafe: ' + p['slug'])
    if source.stat().st_size > MAX_ARCHIVE:
        raise PluginError('Pinned plugin archive too large')
    raw = source.read_bytes()
    z = validate_zip(p, raw)
    dest.mkdir(mode=0o755)
    # Docker launcher uses umask 0027; chmod explicitly so the jellyfin UID
    # can traverse root-owned plugin directories after an atomic rename.
    dest.chmod(0o755)
    for info in z.infolist():
        if info.is_dir():
            continue
        child = dest.joinpath(*PurePosixPath(info.filename).parts)
        child.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        ancestor = child.parent
        while ancestor != dest:
            ancestor.chmod(0o755)
            ancestor = ancestor.parent
        if info.filename == 'meta.json':
            # Jellyfin 12's PluginManifest.AutoUpdate defaults to TRUE when
            # absent from the ZIP. Explicitly disable updates for Nix pins;
            # otherwise a catalog refresh can replace our vetted assemblies.
            meta = json.loads(z.read(info).decode('utf-8'))
            meta['autoUpdate'] = False
            with child.open('x', encoding='utf-8') as output:
                json.dump(meta, output, sort_keys=True)
                output.write('\n')
        else:
            with z.open(info) as input_file, child.open('xb') as output:
                shutil.copyfileobj(input_file, output)
        child.chmod(0o644)
    record = {'slug': p['slug'], 'guid': p['guid'], 'version': p['version'],
              'archive_sha256': p['sha256'], 'target_abi': p['target_abi'],
              'files': plugin_files(dest)}
    # Jellyfin 12 writes plugin state (Active/Disabled/Malfunctioned) into
    # meta.json. Give only that file to the Jellyfin UID; assemblies and the
    # integrity marker stay root-owned and remain immutable to the server.
    if os.geteuid() == 0:
        os.chown(dest / 'meta.json', 2105, 2100)
    (dest / MARKER).write_text(json.dumps(record, sort_keys=True) + '\n', encoding='utf-8')
    (dest / MARKER).chmod(0o644)
    secure_runtime_directory(dest, apply=True)
    return record


def managed_folders(plugins: Path):
    for p in plugins.iterdir():
        if p.name.startswith(MANAGED):
            if p.is_symlink() or not p.is_dir():
                raise PluginError('Unsafe managed plugin directory')
            yield p


def detect_collisions(plugins: Path, known, requested):
    guids = {known[slug]['guid'] for slug in requested}
    for folder in plugins.iterdir():
        if folder.is_symlink():
            raise PluginError('Unsafe plugin directory symlink: ' + folder.name)
        if not folder.is_dir() or folder.name.startswith(MANAGED):
            continue
        meta = folder / 'meta.json'
        if meta.is_symlink():
            raise PluginError('Unsafe existing plugin metadata')
        if meta.is_file():
            found = json.loads(meta.read_text(encoding='utf-8'))
            # Jellyfin auto-loads user-installed plugins independently of
            # Supervisor options: an old TheIntroDB would bypass our gate.
            if str(found.get('guid', '')).lower() == INTRO_GUID:
                raise PluginError('Unmanaged TheIntroDB could load unsafe upstream defaults')
            if str(found.get('guid', '')).lower() in guids:
                raise PluginError('Existing user-managed copy of requested plugin: ' + folder.name)
        if any(p.name.lower() == 'theintrodb.dll' for p in folder.rglob('*.dll')):
            raise PluginError('Unmanaged TheIntroDB assembly may load outside managed scope')


def commit(plugins: Path, prepared: dict, selected: list[str]):
    # All ZIPs and pre-existing managed folders are verified before any mutation.
    existing = {p.name[len(MANAGED):]: p for p in managed_folders(plugins)}
    for path in existing.values():
        verify_installed(path)
    changes = {slug for slug in set(existing) | set(selected) if
               slug not in existing or slug not in selected or
               verify_installed(existing[slug]) != prepared[slug][1]}
    if not changes:
        return 'unchanged'
    # Journal is under root-only /data/internal, not Jellyfin-writable state.
    state = DATA / 'internal' / 'media-plugin-transaction'
    if state.exists():
        raise PluginError('Unfinished transaction; restore before proceeding')
    state.mkdir(mode=0o700)
    moved = []
    try:
        # Each unit is reversible on exception; journal supports boot recovery.
        (state / 'journal.json').write_text(json.dumps({'changed': sorted(changes), 'had_old': sorted(existing)}))
        for slug in sorted(changes):
            target = plugins / (MANAGED + slug)
            backup = state / ('old-' + slug)
            if target.exists():
                target.rename(backup)
            moved.append(slug)
            if slug in selected:
                prepared[slug][0].rename(target)
        (state / 'committed').touch()
    except Exception:
        for slug in reversed(moved):
            target = plugins / (MANAGED + slug)
            if target.exists():
                shutil.rmtree(target)
            old = state / ('old-' + slug)
            if old.exists():
                old.rename(target)
        raise
    # Cleanup is crash-resumable and must not attempt to undo a fully
    # committed transaction after moving its previous version to rollback.
    finalize(state, changes)
    return 'changed'


def finalize(state: Path, changed):
    # With committed present, a crash must complete instead of undoing a
    # successful installation. The previous version remains in root state.
    rollback_dir = DATA / 'internal' / 'media-plugin-rollback'
    safe_dir(rollback_dir, create=True, mode=0o700)
    for slug in sorted(changed):
        old = state / ('old-' + slug)
        if old.exists():
            verify_installed(old)
            retained = rollback_dir / slug
            if retained.exists():
                verify_installed(retained)
                shutil.rmtree(retained)
            old.rename(retained)
    (state / 'committed').unlink(missing_ok=True)
    (state / 'journal.json').unlink()
    state.rmdir()


def recover(plugins: Path):
    state = DATA / 'internal' / 'media-plugin-transaction'
    if not state.exists():
        return
    safe_dir(state)
    journal = state / 'journal.json'
    if not journal.is_file() or journal.is_symlink():
        raise PluginError('Invalid incomplete plugin journal')
    record = json.loads(journal.read_text())
    names, originally = record.get('changed'), record.get('had_old')
    if (not isinstance(names, list) or not isinstance(originally, list) or
            len(set(names)) != len(names) or
            any(not SLUG.fullmatch(s) for s in names + originally)):
        raise PluginError('Invalid plugin transaction list')
    if (state / 'committed').exists():
        finalize(state, names)
        return
    for slug in names:
        target = plugins / (MANAGED + slug)
        old = state / ('old-' + slug)
        # If an old version existed but is not in the journal yet, it has
        # not been moved, so leave the original target untouched.
        if old.exists():
            verify_installed(old)
            if target.exists():
                verify_installed(target)
                shutil.rmtree(target)
            old.rename(target)
        elif slug not in originally and target.exists():
            verify_installed(target)
            shutil.rmtree(target)
    journal.unlink()
    state.rmdir()


def run(command, options, bundle_file, *, data=DATA):
    known = read_bundles(bundle_file)
    selection = enabled(options, known)
    plugins = data / 'jellyfin' / 'plugins'
    if command == 'plan':
        return {'desired': selection, 'available': sorted(known), 'note': 'No changes or network calls'}
    safe_dir(data / 'jellyfin', create=True, mode=0o700)
    safe_dir(data / 'internal', create=True, mode=0o700)
    is_new_plugins = not plugins.exists()
    safe_dir(plugins, create=True, mode=0o700)
    if is_new_plugins and os.geteuid() == 0:
        os.chown(plugins, 2105, 2100)
    recover(plugins)
    detect_collisions(plugins, known, selection)
    if command == 'apply':
        # Migrate 0755 locked folders from earlier preview images after
        # checking their pinned hashes, before starting Jellyfin.
        for path in managed_folders(plugins):
            verify_installed(path)
            secure_runtime_directory(path, apply=True)
    if command == 'verify':
        for path in managed_folders(plugins):
            secure_runtime_directory(path)
        seen = {p.name[len(MANAGED):]: verify_installed(p) for p in managed_folders(plugins)}
        if set(seen) != set(selection):
            raise PluginError('Installed plugins differ from requested set')
        for slug in selection:
            p = known[slug]
            if seen[slug]['version'] != p['version'] or seen[slug]['archive_sha256'] != p['sha256']:
                raise PluginError('Installed plugin differs from pinned version')
        return {'verified': selection}
    with tempfile.TemporaryDirectory(prefix='.media-plugin-stage-', dir=data / 'internal') as staging:
        prepared = {}
        for slug in selection:
            target = Path(staging) / slug
            prepared[slug] = (target, prepare(known[slug], target))
        result = commit(plugins, prepared, selection)
    return {'result': result, 'enabled': selection}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('plan', 'apply', 'verify'))
    parser.add_argument('--options', type=Path, default=DATA / 'options.json')
    parser.add_argument('--bundles', type=Path, default=BUNDLES)
    args = parser.parse_args()
    try:
        # No archive sources, secret material or paths in stdout.
        print(json.dumps(run(args.command, args.options, args.bundles), sort_keys=True))
    except (PluginError, OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        print(f'Plugin {args.command} rejected: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
