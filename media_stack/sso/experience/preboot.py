#!/usr/bin/env python3
"""Pre-start JE *server-only* configuration seal for a disposable Jellyfin.

Jellyfin 12 BasePlugin<T>.LoadConfiguration replaces malformed XML with its
plugin defaults. JE 12.16 defaults to web script injection ON. The only safe
way to use its server API without the browser scripts is to seed the exact
plugin config before Jellyfin loads it, then verify first-response behavior.

This prototype MUST NOT be used to enable JE on live HAOS. plugin-runtime owns
production installation and is required to adopt an offline/pre-service gate.
"""
import argparse
import os
from pathlib import Path
import stat
import sys
import tempfile
import xml.etree.ElementTree as ET

from je_seerr import ExperienceError

FILENAME = 'Jellyfin.Plugin.JellyfinEnhanced.xml'
# This must be checked against JE 12.16 with real startup tests after every pin.
SEAL = {
    'DisableScriptInjectionMiddleware': 'true',
    'DisableBrandingMiddleware': 'true',
    'JellyseerrAutoImportUsers': 'false',
    'JellyseerrShowSearchResults': 'false',
    'RecommendationsPageEnabled': 'false',
}
# Disabled until the trusted server-side Seerr integration is configured. Do
# not reset this back to false on restart: it would destroy a working setup.
FIRST_BOOT = {'JellyseerrEnabled': 'false'}


def ensure_private_directory(path: Path):
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_dir():
        raise ExperienceError('Plugin configuration directory missing or unsafe')


def requested_owner(uid, gid):
    if uid is None and gid is None:
        return None
    if (type(uid) is not int or type(gid) is not int or
            not 0 <= uid <= 2**31 - 1 or not 0 <= gid <= 2**31 - 1):
        raise ExperienceError('Jellyfin owner requires both valid UID and GID')
    return (uid, gid)


def preboot(config_dir: Path, *, apply=False, preview=False, owner_uid=None, owner_gid=None):
    """Fail closed on corrupt files, duplicates, symlinks, or unexpected XML."""
    ensure_private_directory(config_dir)
    owner_spec = requested_owner(owner_uid, owner_gid)
    if apply and not (os.environ.get('MEDIA_EXPERIENCE_DISPOSABLE') == '1' or
                      (preview and os.environ.get('MEDIA_STACK_SSO_PROTOTYPE') == 'true'
                       and os.geteuid() == 0)):
        raise ExperienceError('Refusing preboot mutation outside approved preview/CI')
    if (apply and owner_spec is not None and os.geteuid() != 0 and
            owner_spec != (os.geteuid(), os.getegid())):
        raise ExperienceError('Only root may provision a different Jellyfin service UID')
    dir_info = config_dir.stat()
    repair_dir = (owner_spec is not None and
                  ((dir_info.st_uid, dir_info.st_gid) != owner_spec or
                   stat.S_IMODE(dir_info.st_mode) != 0o700))
    target = config_dir / FILENAME
    if target.is_symlink():
        raise ExperienceError('Symlinked Jellyfin Enhanced configuration refused')
    if target.exists():
        info = target.stat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                info.st_size > 2 * 1024 * 1024):
            raise ExperienceError('Unexpected Jellyfin Enhanced configuration file')
        try:
            root = ET.parse(target).getroot()
        except ET.ParseError:
            raise ExperienceError('Corrupt Jellyfin Enhanced XML: refusing default injection') from None
        if root.tag != 'PluginConfiguration':
            raise ExperienceError('Unexpected Jellyfin Enhanced XML root')
        for key in (*SEAL, *FIRST_BOOT):
            if len(root.findall(key)) > 1:
                raise ExperienceError('Duplicate Jellyfin Enhanced safety setting')
        owner = (info.st_uid, info.st_gid)
        insecure_mode = bool(stat.S_IMODE(info.st_mode) & 0o077)
    else:
        root = ET.Element('PluginConfiguration')
        owner = None
        insecure_mode = False

    if owner_spec is not None:
        if owner != owner_spec and target.exists():
            changed = ['file_owner']
        else:
            changed = []
        owner = owner_spec
    else:
        changed = []
    if repair_dir:
        changed.append('directory_permissions')
    if insecure_mode:
        changed.append('file_permissions')
    mode = 0o600  # protect future Seerr key stored in plugin configuration XML
    for key, expected in SEAL.items():
        item = root.find(key)
        if item is None:
            item = ET.SubElement(root, key)
        if item.text != expected:
            item.text = expected
            changed.append(key)
    for key, default in FIRST_BOOT.items():
        item = root.find(key)
        if item is None:
            ET.SubElement(root, key).text = default
            changed.append(key)
        elif item.text not in ('true', 'false'):
            raise ExperienceError('Invalid existing Seerr integration state')
    data = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    # The safety file must exist before the first HTTP request; a read-only
    # dry-run must never mutate the filesystem.
    if apply and (changed or not target.exists()):
        # Required for a real Jellyfin UID to both read its plugin XML and keep
        # its powerful copied Seerr global API key away from other media UIDs.
        if repair_dir:
            if os.geteuid() == 0:
                os.chown(config_dir, *owner_spec)
            os.chmod(config_dir, 0o700)
        fd, temporary = tempfile.mkstemp(prefix='.je-seal-', dir=config_dir)
        try:
            os.fchmod(fd, mode)
            if owner is not None and os.geteuid() == 0:
                os.fchown(fd, *owner)
            with os.fdopen(fd, 'wb') as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, target)
            directory_fd = os.open(config_dir, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return {'changed_fields': sorted(changed), 'safe': True,
            'applied': apply and bool(changed)}


def verify(config_dir: Path, *, owner_uid=None, owner_gid=None):
    ensure_private_directory(config_dir)
    owner_spec = requested_owner(owner_uid, owner_gid)
    if owner_spec is not None:
        directory = config_dir.stat()
        if ((directory.st_uid, directory.st_gid) != owner_spec or
                stat.S_IMODE(directory.st_mode) != 0o700):
            raise ExperienceError('JE configuration directory unsafe for Jellyfin service owner')
    target = config_dir / FILENAME
    if target.is_symlink() or not target.is_file():
        raise ExperienceError('JE injection-disabled config missing before boot')
    try:
        root = ET.parse(target).getroot()
    except ET.ParseError:
        raise ExperienceError('JE injection-disabled config corrupted') from None
    if root.tag != 'PluginConfiguration':
        raise ExperienceError('Unexpected JE configuration root')
    info = target.stat()
    if stat.S_IMODE(info.st_mode) & 0o077:
        raise ExperienceError('JE configuration readable by other services')
    if info.st_nlink != 1:
        raise ExperienceError('JE configuration has unexpected hardlinks')
    if owner_spec is not None and (info.st_uid, info.st_gid) != owner_spec:
        raise ExperienceError('JE configuration not owned by Jellyfin service user')
    for key, expected in SEAL.items():
        values = root.findall(key)
        if len(values) != 1 or values[0].text != expected:
            raise ExperienceError('JE first-boot safety flag missing: ' + key)
    for key in FIRST_BOOT:
        values = root.findall(key)
        if len(values) != 1 or values[0].text not in ('true', 'false'):
            raise ExperienceError('JE Seerr integration state invalid: ' + key)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config_dir', type=Path)
    parser.add_argument('--apply-disposable', action='store_true')
    parser.add_argument('--apply-preview', action='store_true')
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--owner-uid', type=int)
    parser.add_argument('--owner-gid', type=int)
    args = parser.parse_args()
    try:
        if args.apply_preview and args.apply_disposable:
            raise ExperienceError('Select only one JE preboot apply mode')
        result = preboot(args.config_dir, apply=args.apply_disposable or args.apply_preview,
                         preview=args.apply_preview,
                         owner_uid=args.owner_uid, owner_gid=args.owner_gid)
        if args.verify:
            verify(args.config_dir, owner_uid=args.owner_uid, owner_gid=args.owner_gid)
        print('JE preboot sealed:' + ','.join(result['changed_fields']) if result['changed_fields']
              else 'JE preboot already sealed')
    except (ExperienceError, OSError, ValueError) as exc:
        print(f'JE preboot refused: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
