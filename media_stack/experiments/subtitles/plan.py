#!/usr/bin/env python3
"""Read-only, secret-free integration contract for the plugin-runtime stream.

This tool NEVER installs plugins, modifies media, contacts providers or reads
credentials. It specifies the approved artifacts, secrets and runtime constraints.
"""
import argparse
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
CATALOG = json.loads((BASE / 'catalog.json').read_text())
FIELDS = {'subtitle_source', 'subtitle_languages', 'subtitle_variants',
          'intro_source', 'allow_cpu_intensive_intro_scan',
          'metadata_plugins', 'refresh_existing_metadata'}
SOURCES = ('none', 'opensubtitles', 'bazarr')
INTRO = ('none', 'introdb', 'intro-skipper')
METADATA = ('tmdb-boxsets', 'fanart', 'tvdb')
VARIANTS = ('normal', 'forced', 'sdh')
LANGUAGE = re.compile(r'^[a-z]{2,3}(?:-[A-Za-z]{2,4})?$')


class PlanError(ValueError):
    pass


def unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise PlanError(f'duplicate field: {key}')
        obj[key] = value
    return obj


def load_config(path):
    return json.loads(Path(path).read_text(), object_pairs_hook=unique_pairs)


def version(text):
    if not re.fullmatch(r'\d+(\.\d+){1,3}', text):
        raise PlanError('invalid Jellyfin version')
    return tuple(int(x) for x in text.split('.'))


def plan(cfg, jellyfin_version='12.4.0'):
    if not isinstance(cfg, dict):
        raise PlanError('configuration must be an object')
    extra = set(cfg) - FIELDS
    if extra:
        raise PlanError(f'unknown options: {", ".join(sorted(extra))}')
    if version(jellyfin_version) < version('12.0.0'):
        raise PlanError('Jellyfin 12+ required')
    sub = cfg.get('subtitle_source', 'none')
    intro = cfg.get('intro_source', 'none')
    if sub not in SOURCES or intro not in INTRO:
        raise PlanError('unsupported subtitle or intro provider')
    langs = cfg.get('subtitle_languages', ['en'])
    variants = cfg.get('subtitle_variants', ['normal', 'forced'])
    metadata = cfg.get('metadata_plugins', [])
    for label, values, allowed in (
        ('subtitle_languages', langs, None),
        ('subtitle_variants', variants, VARIANTS),
        ('metadata_plugins', metadata, METADATA),
    ):
        if not isinstance(values, list) or not values or any(not isinstance(x, str) for x in values):
            if label != 'metadata_plugins' or values != []:
                raise PlanError(f'{label} must be an array of strings')
        if len(values) != len(set(values)):
            raise PlanError(f'duplicate {label}')
        if allowed and any(x not in allowed for x in values):
            raise PlanError(f'unsupported {label}')
    if len(langs) > 8 or any(not LANGUAGE.fullmatch(x) for x in langs):
        raise PlanError('invalid subtitle language tag')
    if sub != 'none' and not variants:
        raise PlanError('select at least one subtitle variant')
    for field in ('allow_cpu_intensive_intro_scan', 'refresh_existing_metadata'):
        if type(cfg.get(field, False)) is not bool:
            raise PlanError(f'{field} must be boolean')
    if cfg.get('refresh_existing_metadata', False):
        raise PlanError('bulk metadata refresh forbidden; require separate explicit reviewed migration')
    if intro == 'intro-skipper' and not cfg.get('allow_cpu_intensive_intro_scan', False):
        raise PlanError('Intro Skipper requires explicit CPU-scan acknowledgment')
    ids = ([sub] if sub == 'opensubtitles' else []) + ([intro] if intro != 'none' else []) + metadata
    plugins = []
    for ident in ids:
        p = CATALOG['plugins'][ident]
        if version(jellyfin_version) < version(p['minimum_jellyfin']):
            raise PlanError(f'{p["name"]} is incompatible with Jellyfin {jellyfin_version}')
        plugins.append({'id': ident, **p})
    out = {
        'schema': 1,
        'mode': 'read-only-integration-plan',
        'jellyfin_version': jellyfin_version,
        'plugins': plugins,
        'subtitle_policy': {
            'source': sub,
            'languages': langs,
            'variants': variants,
            'on_missing': 'leave-media-untouched',
            'file_strategy': 'missing-only-sidecars',
            'provider_429': 'respect-retry-after-no-destructive-fallback',
            'media_root': '/media/media-stack',
            'subtitle_language_preferences': 'per-library-opt-in',
        },
        'intro_policy': {
            'source': intro,
            'segment_api': '/MediaSegments/{itemId}',
            'automatic_client_skip': False,
            'initial_library_scan': 'disabled',
            'max_concurrent_scans': 1 if intro == 'intro-skipper' else 0,
            'ffmpeg_chromaprint_preflight': intro == 'intro-skipper',
        },
        'metadata_policy': {
            'plugins': metadata,
            'preserve_existing_nfo_and_artwork': True,
            'refresh_existing': False,
            'provider_priority_change': 'manual',
        },
        'bazarr': None,
    }
    if sub == 'bazarr':
        out['bazarr'] = {
            'optional_seventh_service': True,
            'disabled_until_plugin_runtime_integrates': True,
            'listen': '127.0.0.1:6767',
            'persistent_config': '/data/bazarr',
            'shared_media': '/media/media-stack',
            'sonarr': {'url': 'http://127.0.0.1:8989', 'api_key_file': '/data/internal/sonarr.key'},
            'radarr': {'url': 'http://127.0.0.1:7878', 'api_key_file': '/data/internal/radarr.key'},
            'path_mapping': 'none: all services see the same /media/media-stack path',
            'auto_upload_subtitles': False,
            'overwrite_existing': False,
            'expose_web_ui_to_lan': False,
        }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=str(BASE / 'config.example.json'))
    parser.add_argument('--jellyfin-version', default='12.4.0')
    opts = parser.parse_args()
    try:
        print(json.dumps(plan(load_config(opts.config), opts.jellyfin_version), indent=2, sort_keys=True))
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Invalid subtitle configuration: {exc}\n')


if __name__ == '__main__':
    main()
