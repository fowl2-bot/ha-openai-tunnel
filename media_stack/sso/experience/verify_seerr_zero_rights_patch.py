#!/usr/bin/env python3
"""Offline attestation of an UNDEPLOYED Seerr v3.5.2 source-only patch.

Explicitly source-only: not a compiled Seerr image, integration acceptance,
permission to deploy, or substitute for a real per-user auth/session review.
Usage: python3 verify_seerr_zero_rights_patch.py /path/to/v3.5.2.tar.gz
"""
import difflib
import hashlib
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

from je_seerr import ExperienceError

SOURCE_SHA256 = 'd4340a2eb2c11e30dc7fbb600eb576e5694226580a3405e2879b768a3b53bb12'
SOURCE_PREFIX = 'seerr-3.5.2/'
PATHS = ('server/routes/auth.ts', 'server/routes/user/index.ts')
DEFAULT = 'permissions: settings.main.defaultPermissions,'
ZERO = 'permissions: 0,'
PATCH_FILE = Path(__file__).resolve().parent / 'patches/seerr-3.5.2-zero-rights-new-users.patch'


def expected_edit(path, original):
    if path not in PATHS or not isinstance(original, str):
        raise ExperienceError('Unexpected Seerr source file')
    if original.count(DEFAULT) != 3:
        raise ExperienceError('Pinned Seerr creation routes changed')
    admin_count = 2 if path == 'server/routes/auth.ts' else 0
    if original.count('permissions: Permission.ADMIN,') != admin_count:
        raise ExperienceError('Pinned Seerr bootstrap owner semantics changed')
    return original.replace(DEFAULT, ZERO)


def assert_exact_patch_edits(path, original, modified):
    expected = expected_edit(path, original)
    if modified != expected:
        diff = list(difflib.unified_diff(original.splitlines(), modified.splitlines()))
        raise ExperienceError(f'Unreviewed Seerr patch changes ({path}; {len(diff)} diff lines)')
    if modified.count(DEFAULT) or modified.count(ZERO) - original.count(ZERO) != 3:
        raise ExperienceError('New-user rights are not uniformly zero')
    return True


def source_attestation(archive):
    archive = Path(archive)
    if not archive.is_file() or archive.is_symlink():
        raise ExperienceError('Pinned source archive must be a real file')
    h = hashlib.sha256()
    with archive.open('rb') as source:
        for chunk in iter(lambda: source.read(1 << 20), b''):
            h.update(chunk)
    if h.hexdigest() != SOURCE_SHA256:
        raise ExperienceError('Seerr archive digest is NOT pinned v3.5.2')
    originals = {}
    with tarfile.open(archive, 'r:gz') as tar:
        matches = 0
        for member in tar:
            if not member.isfile() or not member.name.startswith(SOURCE_PREFIX):
                continue
            if member.name == SOURCE_PREFIX + PATHS[0] or member.name == SOURCE_PREFIX + PATHS[1]:
                if member.size > 262144:
                    raise ExperienceError('Unexpected Seerr source file size')
                originals[member.name[len(SOURCE_PREFIX):]] = tar.extractfile(member).read().decode('utf-8')
            # Fail if newly added server code relies on mutable defaults
            # outside the six explicitly patched creation sites.
            if (member.name.endswith(('.ts', '.tsx')) and
                    '/server/' in member.name and member.size < 1048576):
                body = tar.extractfile(member).read()
                matches += body.count(DEFAULT.encode())
        if matches != 6 or set(originals) != set(PATHS):
            raise ExperienceError('Pinned Seerr source creation surface is different')
    if not PATCH_FILE.is_file() or PATCH_FILE.is_symlink():
        raise ExperienceError('Missing reviewed Seerr patch')
    with tempfile.TemporaryDirectory(prefix='seerr-source-attest-') as temp:
        root = Path(temp)
        for path, original in originals.items():
            dest = root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(original)
        for options in (['--check'], []):
            run = subprocess.run(['git', 'apply', *options, '--whitespace=error',
                                  str(PATCH_FILE)], cwd=root, capture_output=True, text=True)
            if run.returncode:
                raise ExperienceError('Seerr patch failed clean application')
        written = {str(path.relative_to(root)) for path in root.rglob('*') if path.is_file()}
        if written != set(PATHS):
            raise ExperienceError('Seerr patch created extra source files')
        for path, original in originals.items():
            assert_exact_patch_edits(path, original, (root / path).read_text())
    return {'archive_sha256': SOURCE_SHA256, 'source_files': list(PATHS),
            'new_user_creation_sites_set_to_none': 6, 'owner_admin_bootstraps_unchanged': 2,
            'status': 'SOURCE_ONLY_NOT_DEPLOYED'}


def main(argv):
    if len(argv) != 2:
        print('Expected exactly one local Seerr 3.5.2 source tar archive path', file=sys.stderr)
        return 2
    try:
        result = source_attestation(argv[1])
    except (ExperienceError, OSError, UnicodeDecodeError, tarfile.TarError) as e:
        print(f'Seerr source patch attestation refused: {e}', file=sys.stderr)
        return 1
    for key, value in result.items():
        print(f'{key}: {value}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
