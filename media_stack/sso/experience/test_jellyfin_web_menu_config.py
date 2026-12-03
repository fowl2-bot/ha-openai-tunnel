"""Offline Jellyfin 12.4 stock menuLinks -> trusted HA broker entrypoint.

Tests the exact browser-facing broker GET in a loopback HTTP server with
a fully mocked stock native Web config, never creates a Jellyfin account.
"""
import copy
import http.client
from http.server import ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urljoin


BROKER_SOURCE = Path(__file__).parents[1] / 'jellyfin-login.py'
INGRESS_SOURCE = Path(__file__).parents[1] / 'jellyfin-ingress.conf'
SPEC = importlib.util.spec_from_file_location('jellyfin_menu_broker', BROKER_SOURCE)
BROKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BROKER)

STOCK = {
    'multiserver': False, 'includeCorsCredentials': False,
    'themes': [{'name': 'Dark', 'id': 'dark', 'default': True}],
    'plugins': ['playAccessValidation/plugin', 'htmlVideoPlayer/plugin'],
    'servers': [],
    'menuLinks': [
        {'name': 'Native Documentation', 'url': 'https://example.invalid/docs',
         'icon': 'help'}
    ],
}


class JellyfinWebMenuTests(unittest.TestCase):
    def test_preserves_every_native_config_key_and_link_without_mutation(self):
        stock = copy.deepcopy(STOCK)
        result = BROKER.jellyfin_web_menu_config('/api/hassio_ingress/mocktoken', stock)
        self.assertEqual(stock, STOCK)
        self.assertEqual(set(result), set(STOCK))
        for key in STOCK:
            if key != 'menuLinks':
                self.assertEqual(result[key], STOCK[key])
        self.assertEqual(result['menuLinks'][:1], STOCK['menuLinks'])
        self.assertEqual(result['menuLinks'][1], {
            'name': 'Profiles & devices',
            'url': '/api/hassio_ingress/mocktoken/jellyfin/pair',
            'icon': 'people'
        })
        self.assertNotIn('AccessToken', json.dumps(result))
        self.assertNotIn('ha-alice', json.dumps(result))

    def test_canonical_link_works_from_normal_and_generation_scoped_web_path(self):
        link = BROKER.jellyfin_web_menu_config(
            '/api/hassio_ingress/tok-01_A', STOCK)['menuLinks'][-1]['url']
        self.assertTrue(link.startswith('/api/hassio_ingress/tok-01_A/'))
        self.assertEqual(link, '/api/hassio_ingress/tok-01_A/jellyfin/pair')
        for browser in (
            'https://home.example/api/hassio_ingress/tok-01_A/jellyfin/web/index.html#/home',
            'https://home.example/api/hassio_ingress/tok-01_A/jellyfin/_profile_route/g1/web/index.html#/home',
        ):
            with self.subTest(browser=browser):
                self.assertEqual(
                    urljoin(browser, link),
                    'https://home.example/api/hassio_ingress/tok-01_A/jellyfin/pair')
        self.assertNotEqual(
            urljoin('https://home.example/api/hassio_ingress/tok-01_A/jellyfin/_profile_route/g1/web/index.html',
                    '../pair'), 'https://home.example'+link)

    def test_existing_link_is_idempotent_and_direct_config_not_overwritten(self):
        link = '/api/hassio_ingress/mocktoken/jellyfin/pair'
        source = copy.deepcopy(STOCK)
        source['menuLinks'].append({'name': 'Custom', 'url': link, 'icon': 'people'})
        result = BROKER.jellyfin_web_menu_config(
            '/api/hassio_ingress/mocktoken', source)
        self.assertEqual(len(result['menuLinks']), 2)
        self.assertEqual(result['menuLinks'][1], source['menuLinks'][1])
        self.assertEqual(source['menuLinks'], STOCK['menuLinks'] + [
            {'name': 'Custom', 'url': link, 'icon': 'people'}])

    def test_bad_ingress_and_unexpected_native_config_fail_closed(self):
        for bad in ('', '/api/hassio_ingress/ok/../evil',
                    '/api/hassio_ingress/ok//', '//attacker.example',
                    '/api/hassio_ingress/a%2Fb', '/api/hassio_ingress/a?x=y'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                BROKER.jellyfin_web_menu_config(bad, STOCK)
        for bad in (None, [], 'not json', {}, {'menuLinks': None},
                    {'menuLinks': [1]}, {'menuLinks': [{}] * 33}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                BROKER.jellyfin_web_menu_config(
                    '/api/hassio_ingress/mocktoken', bad)

    def test_ingress_nginx_exact_match_gate_and_broker_header_allowlist(self):
        source = INGRESS_SOURCE.read_text()
        marker = 'location = /jellyfin/web/config.json {'
        self.assertEqual(source.count(marker), 1)
        location = source.split(marker, 1)[1].split('\n}', 1)[0]
        for required in (
            'if ($is_ha_admin = 0) { return 403; }',
            'if ($http_x_remote_user_id = "") { return 403; }',
            'if ($valid_ingress_path = 0) { return 403; }',
            'if ($request_method != GET) { return 405; }',
            'proxy_pass_request_headers off;',
            'proxy_pass http://unix:/run/media-stack-jellyfin-login.sock:/web-config;',
            'proxy_set_header X-Ingress-Path $http_x_ingress_path;',
            'proxy_set_header X-Media-Ha-User-Id $http_x_remote_user_id;',
            'proxy_set_header Cookie "";',
            'proxy_set_header Authorization "";'
        ):
            self.assertIn(required, location)
        self.assertNotIn('auth_request off;', location)
        self.assertIn('location ^~ /jellyfin/ {', source)

    def test_actual_broker_http_json_no_store_auth_gate_and_fetch_failure(self):
        requested = []
        def fake_native(method, path, token=None, **kwargs):
            requested.append((method, path, token))
            self.assertEqual((method, path), ('GET', '/web/config.json'))
            self.assertIsNone(token)
            return copy.deepcopy(STOCK)

        with patch.object(BROKER, '_jellyfin_request', side_effect=fake_native):
            with ThreadingHTTPServer(('127.0.0.1', 0), BROKER.Handler) as server:
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                self.addCleanup(worker.join, 1)
                self.addCleanup(server.server_close)
                self.addCleanup(server.shutdown)

                def get(path, *, ingress='/api/hassio_ingress/mocktoken',
                        user='trusted-ha-admin'):
                    conn = http.client.HTTPConnection(*server.server_address, timeout=5)
                    headers = {'X-Ingress-Path': ingress,
                               'X-Media-Ha-User-Id': user,
                               'Authorization': 'Bearer synthetic-browser-fake',
                               'Cookie': 'session=synthetic-user-cookie'}
                    conn.request('GET', path, headers=headers)
                    response = conn.getresponse()
                    code, headers, body = response.status, dict(response.headers), response.read()
                    conn.close()
                    return code, headers, body

                code, headers, body = get('/web-config')
                self.assertEqual(code, 200)
                self.assertEqual(headers['Cache-Control'], 'no-store')
                self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
                self.assertEqual(headers['Content-Type'], 'application/json; charset=utf-8')
                self.assertEqual(int(headers['Content-Length']), len(body))
                parsed = json.loads(body)
                self.assertEqual(parsed['menuLinks'][-1]['url'],
                                 '/api/hassio_ingress/mocktoken/jellyfin/pair')
                self.assertEqual(parsed['plugins'], STOCK['plugins'])
                for forbidden in (b'synthetic-browser-fake', b'synthetic-user-cookie',
                                  b'trusted-ha-admin'):
                    self.assertNotIn(forbidden, body)
                for path, ingress, user in (
                    ('/web-config', '/api/hassio_ingress/%2f', 'trusted-ha-admin'),
                    ('/web-config', '/api/hassio_ingress/mocktoken', ''),
                    ('/web-config', '/api/hassio_ingress/mocktoken', 'x\nbad'),
                    ('/web-config?x=1', '/api/hassio_ingress/mocktoken', 'trusted-ha-admin'),
                ):
                    with self.subTest(path=path, ingress=ingress, user=user):
                        # Python's HTTP client rejects raw newline headers;
                        # broker's direct parser is also protected.
                        if '\n' in user:
                            continue
                        code, _, _ = get(path, ingress=ingress, user=user)
                        self.assertEqual(code, 403)
                self.assertEqual(requested, [('GET', '/web/config.json', None)])
        with patch.object(BROKER, '_jellyfin_request',
                          side_effect=ValueError('native unavailable')):
            with ThreadingHTTPServer(('127.0.0.1', 0), BROKER.Handler) as server:
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                self.addCleanup(worker.join, 1)
                self.addCleanup(server.server_close)
                self.addCleanup(server.shutdown)
                conn = http.client.HTTPConnection(*server.server_address, timeout=5)
                conn.request('GET', '/web-config', headers={
                    'X-Ingress-Path': '/api/hassio_ingress/mocktoken',
                    'X-Media-Ha-User-Id': 'trusted-ha-admin'})
                resp = conn.getresponse()
                self.assertEqual(resp.status, 503)
                self.assertEqual(resp.headers['Cache-Control'], 'no-store')
                conn.close()


if __name__ == '__main__':
    unittest.main()
