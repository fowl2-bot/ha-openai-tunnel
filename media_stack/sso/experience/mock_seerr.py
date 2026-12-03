#!/usr/bin/env python3
"""Synthetic Seerr API for *disposable* JE contract testing, never production."""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

STATE = json.loads(Path('/tmp/media-experience-ci/fixture.json').read_text(encoding='utf-8'))
assert STATE['key'].startswith('synthetic-ci-')
requests = []


class Handler(BaseHTTPRequestHandler):
    def send_json(self, code, payload):
        encoded = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def check_key(self):
        if self.headers.get('X-Api-Key') != STATE['key']:
            self.send_json(401, {'message': 'Unauthorized'})
            return False
        return True

    def do_GET(self):
        if not self.check_key():
            return
        url = urlsplit(self.path)
        path = url.path
        if path == '/api/v1/user':
            return self.send_json(200, {'pageInfo': {'pages': 1}, 'results': [
                {'id': 27, 'jellyfinUserId': STATE['allowed'].replace('-', ''), 'permissions': 32},
                {'id': 38, 'jellyfinUserId': STATE['denied'].replace('-', ''), 'permissions': 0},
            ]})
        if path == '/api/v1/status':
            return self.send_json(200, {'version': 'synthetic-ci', 'updateAvailable': False})
        if path == '/api/v1/search':
            return self.send_json(200, {'page': 1, 'totalPages': 1, 'totalResults': 1,
                                        'results': [{'id': 12345678, 'mediaType': 'movie',
                                                     'title': 'Media Stack Synthetic Film'}]})
        if path == '/api/v1/discover/trending':
            return self.send_json(200, {'page': 1, 'totalPages': 1, 'totalResults': 1,
                                        'results': [{'id': 12345678, 'mediaType': 'movie',
                                                     'title': 'Media Stack Synthetic Film'}]})
        if path == '/api/v1/movie/12345678':
            return self.send_json(200, {'id': 12345678, 'mediaType': 'movie',
                                        'mediaInfo': {'id': 300, 'status': 2, 'requests': requests} if requests else None})
        if path == '/api/v1/request':
            return self.send_json(200, {'pageInfo': {'results': len(requests)}, 'results': requests})
        return self.send_json(404, {'message': 'Not found'})

    def do_POST(self):
        if not self.check_key():
            return
        if self.path != '/api/v1/request':
            return self.send_json(404, {})
        try:
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        except (ValueError, KeyError):
            return self.send_json(400, {})
        if self.headers.get('X-Api-User') != '27':
            return self.send_json(403, {'message': 'Unauthorized user'})
        if body.get('mediaId') != 12345678 or body.get('mediaType') != 'movie':
            return self.send_json(400, {'message': 'Invalid synthetic movie'})
        requests.append({'id': 91, 'type': 'movie', 'status': 2, 'requestedBy': {'id': 27}})
        return self.send_json(201, requests[-1])

    def log_message(self, *_):
        pass


if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', 5056), Handler).serve_forever()
