#!/usr/bin/env python3
"""Root-only, additive Jellyfin 12 subtitle / intro / collection onboarding.

Contract with 2.6: only the experimental HA SSO preview should invoke this
helper after Jellyfin administrator provisioning. Supervisor option names and
requirements are documented in README.md. No direct outbound provider requests:
Jellyfin's official OpenSubtitles plugin validates any supplied credentials.
"""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import stat
import sys

OPEN_SUBTITLES_GUID = '4b9ed42f-5185-48b5-9803-6ff2989014c4'
INTRODB_GUID = 'c9e41b95-63e4-45e2-9db6-b83df21ae5e7'
BOXSETS_GUID = 'bc4aad2e-d3d0-4725-a5e2-fd07949e5b42'
SUPPORTED_PLUGINS = {
    'open-subtitles': ('Open Subtitles', OPEN_SUBTITLES_GUID),
    'theintrodb': ('TheIntroDB', INTRODB_GUID),
    'tmdb-box-sets': ('TMDb Box Sets', BOXSETS_GUID),
}
MAX_JSON = 512_000
UUID = re.compile(r'^[0-9a-fA-F-]{32,36}$')
LANG = re.compile(r'^[a-z]{2,3}$')


class OnboardingError(RuntimeError):
    """Fail closed, with no secret values in the message."""


def value(obj, name, default=None):
    return obj.get(name, obj.get(name[0].lower() + name[1:], default))


def field(obj, name, new):
    """Update a copy of a Jellyfin object while retaining its casing."""
    c = name[0].lower() + name[1:]
    obj[name if name in obj or c not in obj else c] = new


def private_file(path, *, max_bytes=4096):
    """Never follow a link to another user's credential or config."""
    if path.is_symlink():
        raise OnboardingError('private file must not be a symlink')
    st = path.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077:
        raise OnboardingError('private file must be an owner-only regular file')
    if os.geteuid() == 0 and st.st_uid != 0:
        raise OnboardingError('private file must be root-owned')
    if st.st_size > max_bytes:
        raise OnboardingError('private file exceeds maximum size')
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_CLOEXEC', 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, 'r', encoding='utf-8') as f:
        if os.fstat(f.fileno()).st_ino != st.st_ino:
            raise OnboardingError('private file changed during read')
        return f.read(max_bytes + 1)


def names(options, key):
    raw = options.get(key, [])
    if not isinstance(raw, list) or len(raw) > 24 or any(
        not isinstance(x, str) or not x or x != x.strip() or len(x) > 90 or x in ('.', '..') or x.startswith(('../', './', '/')) or '/..' in x or '\\' in x or '\x00' in x
        for x in raw
    ) or len(set(raw)) != len(raw):
        raise OnboardingError(f'{key} must be a unique list of library names')
    return raw


def parse_options(raw):
    if not isinstance(raw, dict):
        raise OnboardingError('Supervisor options must be an object')
    # Other official Supervisor options are independently validated by 2.6.
    choices = raw.get('plugins', [])
    if not isinstance(choices, list) or any(not isinstance(x, str) for x in choices) or len(choices) != len(set(choices)):
        raise OnboardingError('plugins option must be a unique list')
    enabled = set(choices)
    subt = names(raw, 'subtitle_libraries')
    intro = names(raw, 'intro_libraries')
    boxes = names(raw, 'metadata_collections_libraries')
    langs = raw.get('subtitle_languages', ['eng'])
    if not isinstance(langs, list) or len(langs) > 8 or any(not isinstance(x, str) or not LANG.fullmatch(x) for x in langs) or len(langs) != len(set(langs)):
        raise OnboardingError('subtitle_languages must be unique ISO-639 language codes')
    if subt and not langs:
        raise OnboardingError('subtitle_languages required when opting in libraries')
    for key in ('subtitle_skip_if_audio_matches', 'subtitle_skip_embedded'):
        if type(raw.get(key, True)) is not bool:
            raise OnboardingError(f'{key} must be boolean')
    username = raw.get('opensubtitles_username') or ''
    password = raw.get('opensubtitles_password') or ''
    if not isinstance(username, str) or not isinstance(password, str):
        raise OnboardingError('OpenSubtitles credential fields must be strings')
    if bool(username) != bool(password):
        raise OnboardingError('OpenSubtitles username and password must both be provided')
    if len(username) > 128 or len(password) > 512 or any(c in username+password for c in ('\n','\r','\x00')):
        raise OnboardingError('OpenSubtitles credentials invalid format')
    if (subt or username) and 'open-subtitles' not in enabled:
        raise OnboardingError('select open-subtitles plugin before enabling subtitle onboarding')
    if intro and 'theintrodb' not in enabled:
        raise OnboardingError('select theintrodb plugin before enabling intro onboarding')
    if boxes and 'tmdb-box-sets' not in enabled:
        raise OnboardingError('select tmdb-box-sets plugin before enabling collections')
    # Explicit opt-in to plugin with no scoped libraries is unsafe: the
    # upstream TheIntroDB defaults to unrestricted on-demand requests.
    if 'theintrodb' in enabled and not intro:
        raise OnboardingError('theintrodb requires at least one intro_libraries allowlist entry')
    return {
        'plugins': enabled, 'subtitle_libraries': subt, 'subtitle_languages': langs,
        'subtitle_skip_if_audio_matches': raw.get('subtitle_skip_if_audio_matches', True),
        'subtitle_skip_embedded': raw.get('subtitle_skip_embedded', True),
        'intro_libraries': intro, 'metadata_collections_libraries': boxes,
        'username': username, 'password': password,
    }


class Jellyfin:
    def __init__(self, port=8096, password=None):
        if type(port) is not int or not 1 <= port <= 65535:
            raise OnboardingError('invalid Jellyfin port')
        self.port, self.password, self.token = port, password, None

    def request(self, method, path, data=None, expected=(200,)):
        if not path.startswith('/') or any(c in path for c in '\r\n#'):
            raise OnboardingError('invalid API path')
        body = None if data is None else json.dumps(data, separators=(',', ':')).encode('utf-8')
        headers = {'Accept': 'application/json'}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        auth = 'MediaBrowser Client="Media Stack Onboarding", Device="Local Provisioner", DeviceId="media-stack-subtitles", Version="1.0"'
        if self.token:
            auth += f', Token="{self.token}"'
        headers['Authorization'] = auth
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            content = response.read(MAX_JSON + 1)
            status = response.status
            if status not in expected or len(content) > MAX_JSON:
                # Never echo private provider bodies or credentials.
                raise OnboardingError(f'Jellyfin {method} {path.split("?",1)[0]} returned HTTP {status}')
            if not content:
                return None
            return json.loads(content)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise OnboardingError('Jellyfin loopback API not available') from exc
        finally:
            connection.close()

    def authenticate(self):
        result = self.request('POST', '/Users/AuthenticateByName',
                              {'Username': 'admin', 'Pw': self.password})
        if not isinstance(result, dict):
            raise OnboardingError('Jellyfin admin authentication malformed')
        token = value(result, 'AccessToken')
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{20,256}', token):
            raise OnboardingError('Jellyfin did not issue a safe admin token')
        self.token = token
        self.password = None
        # Validate the account is actually an administrator, not just a user
        # who happens to have the expected username.
        user = value(result, 'User')
        if not isinstance(user, dict) or not isinstance(value(user, 'Policy'), dict) or value(value(user, 'Policy'), 'IsAdministrator') is not True:
            raise OnboardingError('Jellyfin provisioning account lacks administrator permissions')

    def logout(self):
        """Revoke the temporary admin token, including after failed preflights.

        Jellyfin 12 implements POST /Sessions/Logout using the session
        manager's Logout(token); merely discarding the token leaves a live
        administrator session on the server.
        """
        if self.token is not None:
            try:
                self.request('POST', '/Sessions/Logout', expected=(204,))
            finally:
                self.token = None


def library_map(client):
    records = client.request('GET', '/Library/VirtualFolders')
    if not isinstance(records, list):
        raise OnboardingError('Jellyfin library listing malformed')
    mapping = {}
    for record in records:
        name, ident, options = (value(record, 'Name'), value(record, 'ItemId'), value(record, 'LibraryOptions'))
        if not isinstance(name, str) or not isinstance(ident, str) or not UUID.fullmatch(ident) or not isinstance(options, dict):
            raise OnboardingError('Jellyfin library entry malformed')
        if name in mapping:
            raise OnboardingError('ambiguous duplicate Jellyfin library name')
        mapping[name] = (ident, record)
    return mapping


def plugin_map(client):
    records = client.request('GET', '/Plugins')
    if not isinstance(records, list):
        raise OnboardingError('Jellyfin plugin listing malformed')
    result = {}
    for record in records:
        guid, status = value(record, 'Id'), value(record, 'Status')
        if isinstance(guid, str):
            result[guid.replace('-', '').lower()] = (str(status).lower(), value(record, 'Name'))
    return result


def plan(options, client):
    """Preflight every target before applying ANY mutations."""
    libs = library_map(client)
    missing = (set(options['subtitle_libraries']) | set(options['intro_libraries']) |
               set(options['metadata_collections_libraries'])) - set(libs)
    if missing:
        raise OnboardingError(f'unknown Jellyfin library names ({len(missing)}); nothing changed')
    chosen = {p for p in SUPPORTED_PLUGINS if p in options['plugins']}
    plugins = plugin_map(client)
    for slug in chosen:
        expected_name, guid = SUPPORTED_PLUGINS[slug]
        state, name = plugins.get(guid.replace('-', '').lower(), ('missing', ''))
        if state != 'active' or name != expected_name:
            raise OnboardingError(f'{slug} plugin not loaded and active')
    for name in options['subtitle_libraries'] + options['intro_libraries']:
        category = str(value(libs[name][1], 'CollectionType', '')).lower()
        if category not in ('movies', 'tvshows'):
            raise OnboardingError('subtitle and intro libraries must be Movies or TV Shows')
    for name in options['metadata_collections_libraries']:
        if str(value(libs[name][1], 'CollectionType', '')).lower() != 'movies':
            raise OnboardingError('movie collections require a Movies library')
    # Don't mutate user-assigned subtitle/segment provider precedence.
    # Only choose previously-disabled entries for explicitly named libraries.
    edits = {}
    for name in options['subtitle_libraries'] + options['intro_libraries'] + options['metadata_collections_libraries']:
        ident, lib = libs[name]
        opts = dict(value(lib, 'LibraryOptions'))
        if name in options['subtitle_libraries']:
            disabled = value(opts, 'DisabledSubtitleFetchers', [])
            if 'Open Subtitles' in disabled:
                field(opts, 'DisabledSubtitleFetchers', [x for x in disabled if x != 'Open Subtitles'])
            field(opts, 'SubtitleDownloadLanguages', options['subtitle_languages'])
            field(opts, 'RequirePerfectSubtitleMatch', True)
            field(opts, 'SkipSubtitlesIfAudioTrackMatches', options['subtitle_skip_if_audio_matches'])
            field(opts, 'SkipSubtitlesIfEmbeddedSubtitlesPresent', options['subtitle_skip_embedded'])
            field(opts, 'SaveSubtitlesWithMedia', True)
        if name in options['intro_libraries']:
            disabled = value(opts, 'DisabledMediaSegmentProviders', [])
            if 'TheIntroDB' in disabled:
                field(opts, 'DisabledMediaSegmentProviders', [x for x in disabled if x != 'TheIntroDB'])
        if name in options['metadata_collections_libraries']:
            field(opts, 'AutomaticallyAddToCollection', True)
        if opts != value(lib, 'LibraryOptions'):
            edits[name] = (ident, opts)
    return libs, edits, chosen


def configure(client, opts, *, apply=False):
    libraries, edits, plugins = plan(opts, client)
    changes = []
    # Preflight plugin configs before any mutation. Unsupported custom settings
    # fail rather than erase user tweaks or expose passwords.
    os_config = intro_config = None
    if opts['subtitle_libraries'] or opts['username']:
        os_config = client.request('GET', f'/Plugins/{OPEN_SUBTITLES_GUID}/Configuration')
        if not isinstance(os_config, dict):
            raise OnboardingError('OpenSubtitles configuration malformed')
        if opts['username']:
            current_user = value(os_config, 'Username', '')
            current_pass = value(os_config, 'Password', '')
            if (current_user or current_pass) and (current_user, current_pass) != (opts['username'], opts['password']):
                raise OnboardingError('existing OpenSubtitles credentials preserved; modify via Jellyfin admin UI')
        elif not (value(os_config, 'Username') and value(os_config, 'Password')):
            raise OnboardingError('configure OpenSubtitles credentials before enabling library downloads')
    if opts['intro_libraries']:
        intro_config = client.request('GET', f'/Plugins/{INTRODB_GUID}/Configuration')
        if not isinstance(intro_config, dict):
            raise OnboardingError('TheIntroDB configuration malformed')
        if value(intro_config, 'SelectedShowId') or value(intro_config, 'SelectedShowIds'):
            raise OnboardingError('existing TheIntroDB show filters require manual review')
        selected = ','.join(libraries[name][0] for name in opts['intro_libraries'])
        if value(intro_config, 'SelectedLibraryIds', '') != selected or value(intro_config, 'EnableOnDemandFetch', True) is not False or value(intro_config, 'EnableAnonymousUsageReporting', True) is not False:
            field(intro_config, 'SelectedLibraryIds', selected)
            field(intro_config, 'EnableOnDemandFetch', False)
            field(intro_config, 'EnableAnonymousUsageReporting', False)
            changes.append(('intro', selected))
    if opts['username'] and (not value(os_config, 'Username') or not value(os_config, 'Password')):
        changes.append(('opensubtitles', 'credentials'))
    for name in edits:
        changes.append(('library', name))
    if apply:
        # Explicit validation can contact OpenSubtitles through the installed
        # official backend plugin. Never emit credential values/error bodies.
        if ('opensubtitles', 'credentials') in changes:
            client.request('POST', '/Jellyfin.Plugin.OpenSubtitles/ValidateLoginInfo',
                           {'Username': opts['username'], 'Password': opts['password']})
            field(os_config, 'Username', opts['username'])
            field(os_config, 'Password', opts['password'])
            field(os_config, 'CredentialsInvalid', False)
            client.request('POST', f'/Plugins/{OPEN_SUBTITLES_GUID}/Configuration', os_config, expected=(204,))
        if any(kind == 'intro' for kind, _ in changes):
            client.request('POST', f'/Plugins/{INTRODB_GUID}/Configuration', intro_config, expected=(204,))
        for name, (ident, new) in edits.items():
            client.request('POST', '/Library/VirtualFolders/LibraryOptions',
                           {'Id': ident, 'LibraryOptions': new}, expected=(204,))
    # Never expose provider credentials, account name, admin token, or library
    # identifiers in non-root status or CLI output.
    return {'state': 'applied' if apply else 'plan',
            'libraries_changed': len(edits),
            'credentials_changed': ('opensubtitles', 'credentials') in changes,
            'intro_policy_changed': any(x[0] == 'intro' for x in changes),
            'plugins_selected': sorted(plugins)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply', action='store_true', help='explicit opt-in mutation; default read-only')
    p.add_argument('--validate-options', action='store_true', help='validate private options before startup; never contact Jellyfin')
    p.add_argument('--data-dir', default=os.environ.get('MEDIA_STACK_DATA_DIR', '/data'))
    p.add_argument('--port', type=int, default=8096)
    args = p.parse_args()
    try:
        root = Path(args.data_dir)
        options_path = root / 'options.json'
        options = json.loads(private_file(options_path, max_bytes=32768)) if options_path.exists() or options_path.is_symlink() else {}
        if not isinstance(options, dict):
            raise OnboardingError('Supervisor options must be a JSON object')
        if not args.validate_options and options.get('auto_configure') is not True:
            raise OnboardingError('auto_configure must be enabled')
        choices = parse_options(options)
        if args.validate_options:
            if args.apply:
                raise OnboardingError('validation mode must not mutate Jellyfin')
            if options.get('auto_configure') is not True and any((
                    choices['subtitle_libraries'], choices['intro_libraries'],
                    choices['metadata_collections_libraries'], choices['username'],
                    'theintrodb' in choices['plugins'])):
                raise OnboardingError('opt-in library policies require auto_configure')
            print(json.dumps({'state': 'validated', 'provider_credentials': bool(choices['username']),
                              'intro_scoped': bool(choices['intro_libraries'])}))
            return 0
        if not any((choices['subtitle_libraries'], choices['intro_libraries'],
                    choices['metadata_collections_libraries'], choices['username'])):
            print(json.dumps({'state': 'nothing-selected'}))
            return 0
        secret = private_file(root / 'internal/jellyfin.admin-password').rstrip('\n')
        if not 16 <= len(secret) <= 512:
            raise OnboardingError('invalid local Jellyfin admin credentials')
        client = Jellyfin(args.port, secret)
        try:
            client.authenticate()
            result = configure(client, choices, apply=args.apply)
        finally:
            # The admin token is never persisted. Revoke it server-side even
            # if validation, plugin setup or library changes fail. A logout
            # failure is an error: the server might still hold a valid token.
            client.logout()
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OnboardingError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        # Secret values can only arrive from a user-provided file. Never echo
        # exception repr() for JSON decoding or HTTP errors.
        if isinstance(exc, OnboardingError):
            print(f'Onboarding declined: {exc}', file=sys.stderr)
        else:
            print('Onboarding declined: invalid or unreadable private configuration', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
