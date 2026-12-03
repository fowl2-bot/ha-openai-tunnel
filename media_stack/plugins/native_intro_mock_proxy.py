#!/usr/bin/env python3
"""Sealed, loopback-only HTTPS CONNECT mock for TheIntroDB native acceptance.

No connections are ever forwarded. Certificates exist solely in a fresh
private disposable Jellyfin fixture; production code and ZIP stay unchanged.
"""

import json
import pathlib
import socketserver
import ssl
import subprocess
import threading


class _LoopbackProxy(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _read_headers(sock):
    result = bytearray()
    while not result.endswith(b'\r\n\r\n'):
        chunk = sock.recv(1)
        if not chunk or len(result) > 16384:
            raise ValueError('missing/oversized HTTP headers')
        result.extend(chunk)
    return bytes(result).decode('ascii', 'replace')


class MockTheIntroDbProxy:
    def __init__(self, root, phase):
        if phase not in ('valid-mock', 'valid-private-mock', 'empty-mock', 'invalid-mock', 'partial-mock', 'valid-rate-mock', 'valid-error-mock'):
            raise ValueError('mock mode requires recognized phase')
        self.phase = phase
        self.directory = pathlib.Path(root) / ('mock-api-tls-' + phase)
        self.server = None
        self.thread = None
        self.events = []

    def start(self):
        self.directory.mkdir(mode=0o700, exist_ok=False)
        ca, key = self.directory / 'ca.pem', self.directory / 'ca.key'
        crt, leaf = self.directory / 'server.pem', self.directory / 'server.key'
        csr = self.directory / 'server.csr'
        config = self.directory / 'extensions.cnf'
        config.write_text('basicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\n'
                          'extendedKeyUsage=serverAuth\nsubjectAltName=DNS:api.theintrodb.org\n')
        commands = [
            ['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
             '-subj', '/CN=Media Stack Disposable Native Test CA',
             '-addext', 'basicConstraints=critical,CA:TRUE',
             '-keyout', str(key), '-out', str(ca)],
            ['openssl', 'req', '-new', '-newkey', 'rsa:2048', '-nodes',
             '-subj', '/CN=api.theintrodb.org', '-keyout', str(leaf), '-out', str(csr)],
            ['openssl', 'x509', '-req', '-days', '1', '-in', str(csr),
             '-CA', str(ca), '-CAkey', str(key), '-CAcreateserial',
             '-extfile', str(config), '-out', str(crt)],
        ]
        for command in commands:
            subprocess.run(command, check=True, timeout=20,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile=str(crt), keyfile=str(leaf))
        events = self.events
        phase = self.phase

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                try:
                    line = _read_headers(self.request).split('\r\n', 1)[0]
                    events.append('connect:' + line)
                    if line != 'CONNECT api.theintrodb.org:443 HTTP/1.1':
                        self.request.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n')
                        return
                    self.request.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
                    with context.wrap_socket(self.request, server_side=True) as secured:
                        line = _read_headers(secured).split('\r\n', 1)[0]
                        events.append('tls:' + line)
                        if not line.startswith('GET /v4/media?') or 'tmdb_id=99887766' not in line:
                            secured.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
                            return
                        if phase == 'valid-rate-mock':
                            status, body, extra = '429 Too Many Requests', b'{"error":"rate limited"}', b'Retry-After: 60\r\n'
                        elif phase == 'valid-error-mock':
                            status, body, extra = '503 Service Unavailable', b'{"error":"temporary failure"}', b''
                        else:
                            status, extra = '200 OK', b''
                            body = json.dumps({
                                'type': 'movie', 'tvdb_id': None,
                                'intro': [{'start_ms': 0, 'end_ms': 2000}],
                                'recap': [], 'credits': [], 'preview': [],
                            }).encode()
                        secured.sendall(f'HTTP/1.1 {status}\r\nContent-Type: application/json\r\n'.encode()
                                        + extra + f'Content-Length: {len(body)}\r\n'.encode()
                                        + b'Connection: close\r\n\r\n' + body)
                        events.append('response:' + status.split(' ', 1)[0])
                except (OSError, ValueError, ssl.SSLError) as exc:
                    events.append('error:' + type(exc).__name__ + ':' + str(exc)[:160])

        self.server = _LoopbackProxy(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def inject_env(self, env):
        if self.server is None:
            raise AssertionError('mock proxy not started')
        address = 'http://127.0.0.1:' + str(self.server.server_address[1])
        for name in ('HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy',
                     'ALL_PROXY', 'all_proxy'):
            env[name] = address
        for name in ('NO_PROXY', 'no_proxy'):
            env[name] = '127.0.0.1,localhost'
        env['SSL_CERT_FILE'] = str(self.directory / 'ca.pem')
        return address

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=5)
            self.server = None
        (self.directory / 'observed.json').write_text(json.dumps(self.events, indent=2))

    def assert_safe_success(self, allow_analytics=True):
        if self.events.count('response:200') != 1:
            raise AssertionError('mock API did not return exactly one fixture response: ' + repr(self.events))
        if self.events.count('connect:CONNECT api.theintrodb.org:443 HTTP/1.1') != 1:
            raise AssertionError('unexpected outbound CONNECT(s): ' + repr(self.events))
        if len([e for e in self.events if e.startswith('tls:GET /v4/media?')]) != 1:
            raise AssertionError('unexpected HTTPS metadata request count: ' + repr(self.events))
        if any(e.startswith('error:') for e in self.events):
            raise AssertionError('TLS/mock protocol errors: ' + repr(self.events))
        if not allow_analytics and any('analytics.theintrodb.org:443' in e for e in self.events):
            raise AssertionError('telemetry OFF leaked analytics connection attempt: ' + repr(self.events))

    def assert_no_theintrodb_attempts(self):
        attempted = [e for e in self.events if e.startswith('connect:CONNECT ')
                     and ('api.theintrodb.org:443' in e or 'analytics.theintrodb.org:443' in e)]
        if attempted:
            raise AssertionError('invalid whitelist attempted TheIntroDB egress: ' + repr(attempted))
        if any(e.startswith('tls:') or e == 'response:200' for e in self.events):
            raise AssertionError('invalid whitelist reached mock media response: ' + repr(self.events))
        print('MOCK_INVALID_SCOPE_NO_THEINTRODB_CONNECT', len(self.events), flush=True)

    def assert_failure_response(self, expected_code):
        if expected_code not in (429, 503):
            raise AssertionError('unknown test status')
        if self.events.count('response:' + str(expected_code)) != 1:
            raise AssertionError('mock did not respond with exactly expected status: ' + repr(self.events))
        if self.events.count('connect:CONNECT api.theintrodb.org:443 HTTP/1.1') != 1:
            raise AssertionError('expected one scoped metadata CONNECT: ' + repr(self.events))
        if len([e for e in self.events if e.startswith('tls:GET /v4/media?')]) != 1:
            raise AssertionError('expected one scoped metadata GET: ' + repr(self.events))
        if any('analytics.theintrodb.org:443' in e or e.startswith('error:') for e in self.events):
            raise AssertionError('failure-path leaked analytics or proxy error: ' + repr(self.events))
        print('MOCK_EXPECTED_FAILURE', expected_code, flush=True)
