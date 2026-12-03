#!/usr/bin/env python3
"""Retired 3.0 Seerr native acceptance entrypoint: fail closed.

The historical runner used global defaultPermissions=0 and automatic imports.
It is obsolete under the user-approved dedicated household Seerr 3.5.2 role
176. The specialist 3.1 unactivated implementation owns a replacement, but
its Seerr/HA/nginx native acceptance and deployment are NOT approved. The
old implementation remains available from historical Git, not executable.
"""
import sys

from je_seerr import ExperienceError


def main(_root):
    # No fixture reads, HTTP requests, external process or Seerr mutations.
    raise ExperienceError(
        'Legacy Seerr zero-rights auto-import runner RETIRED; '
        'independently review and integrate 3.1 household role-176 acceptance')


if __name__ == '__main__':
    try:
        main(sys.argv[1] if len(sys.argv) == 2 else None)
    except ExperienceError as error:
        print(f'Retired Seerr acceptance refused: {error}', file=sys.stderr)
        raise SystemExit(1)
