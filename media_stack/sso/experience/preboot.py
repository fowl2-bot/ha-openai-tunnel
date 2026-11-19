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
    if path.is_symlink() or not path.is_dir():
        raise ExperienceError('Plugin configuration directory missing or unsafe')


def preboot(config_dir: Path, *, apply=False):
    """Fail closed on corrupt files, duplicates, symlinks, or unexpected XML."""
    ensure_private_directory(config_dir)
    if apply and os.environ.get('MEDIA_EXPERIENCE_DISPOSABLE') != '1':
        raise ExperienceError('Refusing preboot mutation outside disposable CI')
    target = config_dir / FILENAME
    if target.is_symlink():
        raise ExperienceError('Symlinked Jellyfin Enhanced configuration refused')
    if target.exists():
        info = target.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 2 * 1024 * 1024:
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

    changed = ['file_permissions'] if insecure_mode else []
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


def verify(config_dir: Path):
    ensure_private_directory(config_dir)
    target = config_dir / FILENAME
    if target.is_symlink() or not target.is_file():
        raise ExperienceError('JE injection-disabled config missing before boot')
    try:
        root = ET.parse(target).getroot()
    except ET.ParseError:
        raise ExperienceError('JE injection-disabled config corrupted') from None
    if root.tag != 'PluginConfiguration':
        raise ExperienceError('Unexpected JE configuration root')
    if stat.S_IMODE(target.stat().st_mode) & 0o077:
        raise ExperienceError('JE configuration readable by other services')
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
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    try:
        result = preboot(args.config_dir, apply=args.apply_disposable)
        if args.verify:
            verify(args.config_dir)
        print('JE preboot sealed:' + ','.join(result['changed_fields']) if result['changed_fields']
              else 'JE preboot already sealed')
    except (ExperienceError, OSError, ValueError) as exc:
        print(f'JE preboot refused: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
