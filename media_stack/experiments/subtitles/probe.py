#!/usr/bin/env python3
"""Read-only Jellyfin integration probe for disposable test servers.

Never log an access token. Runs only against loopback to prevent credential leaks.
Server-side media segments do not guarantee a client-side Skip Intro control.
"""
import argparse
import json
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class ProbeError(RuntimeError):
    pass


def field(record, key, default=None):
    """Jellyfin 12 JSON property names can be PascalCase or camelCase."""
    return record.get(key, record.get(key[:1].lower() + key[1:], default))


def provider_outcome(status, retry_after=None):
    """Required error handling contract for a provider adapter, not an adapter."""
    if status in (200, 201, 204):
        return 'ok'
    if status == 404:
        return 'not-found'
    if status == 429:
        return 'retry-later' if retry_after else 'backoff'
    if status in (401, 403):
        return 'invalid-provider-credential'
    return 'backoff' if status >= 500 else 'no-change'


def request(base, path, token=None):
    address = urlsplit(base)
    if address.scheme != 'http' or address.hostname not in ('127.0.0.1', 'localhost') or address.username or address.password or address.query or address.fragment:
        raise ProbeError('URL must be loopback HTTP (avoid sending credentials to LAN/Internet)')
    headers = {'Accept': 'application/json'}
    if token:
        headers['Authorization'] = (
            'MediaBrowser Client="Subtitle Probe", Device="CI", '
            'DeviceId="subtitles-probe", Version="1.0", Token="' + token + '"'
        )
    try:
        with urlopen(Request(base.rstrip('/') + path, headers=headers), timeout=15) as resp:
            data = resp.read(2_000_000)
            return resp.status, json.loads(data) if data else None
    except HTTPError as exc:
        return exc.code, None
    except URLError as exc:
        raise ProbeError('Jellyfin not reachable') from exc


def validate_server(base, token, item_id=None, expected_plugins=()):
    status, public = request(base, '/System/Info/Public')
    if status != 200 or not isinstance(public, dict) or not field(public, 'Version', '').startswith('12.'):
        raise ProbeError('expected a running Jellyfin 12 server')
    for path in ('/Users', '/Plugins', '/MediaSegments/00000000000000000000000000000001'):
        code, _ = request(base, path)
        if code not in (401, 403):
            raise ProbeError(f'unauthorized endpoint allowed: {path} ({code})')
    status, plugins = request(base, '/Plugins', token)
    if status != 200 or not isinstance(plugins, list):
        raise ProbeError('plugin list inaccessible using supplied server-local token')
    for plugin in expected_plugins:
        match = [x for x in plugins if field(x, 'Name') == plugin]
        if not match:
            raise ProbeError(f'plugin not loaded: {plugin}')
        if field(match[0], 'Status', '').lower() not in ('active', 'installed'):
            raise ProbeError(f'plugin unhealthy: {plugin} ({field(match[0], 'Status')})')
    segment_count = None
    if item_id:
        if not re.fullmatch('[a-fA-F0-9-]{32,36}', item_id):
            raise ProbeError('invalid Jellyfin item ID')
        code, result = request(base, '/MediaSegments/' + item_id, token)
        if code != 200 or not isinstance(result, dict) or not isinstance(field(result, 'Items'), list):
            raise ProbeError(f'media segments endpoint failed: {code}')
        segment_count = len(field(result, 'Items'))
        for segment in field(result, 'Items'):
            if field(segment, 'EndTicks', 0) <= field(segment, 'StartTicks', -1):
                raise ProbeError('invalid MediaSegment duration')
    return {'version': field(public, 'Version'), 'verified_plugins': list(expected_plugins),
            'unauthorized_endpoints_denied': True, 'segment_count': segment_count,
            'client_skip_intro_display': 'not-tested'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url', required=True)
    p.add_argument('--token-file', required=True)
    p.add_argument('--item-id')
    p.add_argument('--expect-plugin', action='append', default=[])
    args = p.parse_args()
    try:
        token = Path(args.token_file).read_text().strip()
        if not 10 <= len(token) <= 200:
            raise ProbeError('invalid token file')
        print(json.dumps(validate_server(args.url, token, args.item_id, args.expect_plugin), sort_keys=True))
    except (ProbeError, OSError) as exc:
        p.exit(1, f'Jellyfin probe failed: {exc}\n')


if __name__ == '__main__':
    main()
