#!/usr/bin/env python3
"""Quiet exact Supervisor plugin-selection predicate for preview hooks."""
import json
from pathlib import Path
import sys


def selected(name, path=Path('/data/options.json')):
    if path.is_symlink():
        raise ValueError('Unsafe Supervisor plugin options')
    if not path.exists():
        return False
    requested = json.loads(path.read_text()).get('plugins', [])
    if (not isinstance(requested, list) or any(type(item) is not str for item in requested)
            or len(set(requested)) != len(requested)):
        raise ValueError('Invalid Supervisor plugin selection')
    return name in requested


if __name__ == '__main__':
    try:
        if len(sys.argv) != 2 or sys.argv[1] != 'jellyfin-enhanced':
            raise ValueError('Only known JE preview hook may be queried')
        sys.exit(0 if selected(sys.argv[1]) else 1)
    except (ValueError, OSError, json.JSONDecodeError):
        # The plugin manager rejects invalid options before invoking this hook.
        sys.exit(2)
