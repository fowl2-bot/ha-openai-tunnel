'use strict';
// TEST ONLY: synthetic non-authenticated observing backend for nginx.
// The two modes share no HAOS credentials or real Jellyfin user sessions.
const http = require('node:http');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');

const upstreamPort = 8096;
const proxyPort = 18085;
const observerHost = '127.0.0.1';
const prefix = '/jellyfin/_profile_route/';

function serve() {
    const server = http.createServer((request, response) => {
        if (request.url.startsWith('/redirect')) {
            response.writeHead(302, { Location: '/Users/Me?Limit=5' });
            response.end();
            return;
        }
        if (request.url.startsWith('/Videos/test/master.m3u8')) {
            response.writeHead(200, {'Content-Type': 'application/vnd.apple.mpegurl'});
            response.end('#EXTM3U\n#EXT-X-VERSION:3\n#EXTINF:2.0,\nsegment0.ts\n');
            return;
        }
        if (request.url.startsWith('/Videos/test/segment0.ts')) {
            const range = request.headers.range;
            response.writeHead(range === 'bytes=0-3' ? 206 : 200, {
                'Content-Type': 'video/mp2t',
                ...(range ? { 'Content-Range': 'bytes 0-3/4' } : {})
            });
            response.end('ABCD');
            return;
        }
        response.setHeader('Content-Type', 'application/json');
        response.end(JSON.stringify({url: request.url, headers: request.headers}));
    });
    server.on('upgrade', (request, socket) => {
        const key = request.headers['sec-websocket-key'];
        if (!key) {
            socket.end('HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n');
            return;
        }
        const accept = crypto.createHash('sha1')
            .update(key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11')
            .digest('base64');
        socket.end('HTTP/1.1 101 Switching Protocols\r\n' +
            'Upgrade: websocket\r\nConnection: Upgrade\r\n' +
            'Sec-WebSocket-Accept: ' + accept + '\r\n\r\n');
    });
    server.listen(upstreamPort, observerHost, () => {
        console.log('Observer listening on pod-local loopback only');
    });
}

function request(path, headers = {}) {
    return new Promise((resolve, reject) => {
        const req = http.request({
            host: observerHost, port: proxyPort, path, method: 'GET',
            timeout: 5000, headers
        });
        req.on('response', res => {
            let body = '';
            res.setEncoding('utf8');
            res.on('data', chunk => { body += chunk; });
            res.on('end', () => resolve({code: res.statusCode, body, headers: res.headers}));
        });
        req.on('upgrade', (res, socket) => {
            socket.destroy();
            resolve({code: res.statusCode, body: '', headers: res.headers});
        });
        req.on('error', reject);
        req.on('timeout', () => req.destroy(new Error('request timeout')));
        req.end();
    });
}

async function probe() {
    let cases = 0;
    async function expect(code, path, headers = {}, inspect = null) {
        const result = await request(path, headers);
        assert.equal(result.code, code,
            path + ': expected HTTP ' + code + ', got ' + result.code + ': ' + result.body.slice(0, 250));
        if (inspect) inspect(result);
        cases++;
        console.log('PASS', result.code, path);
    }
    const nonceA = 'a'.repeat(32);
    const nonceB = 'b'.repeat(32);
    const g1 = prefix + nonceA + '/1/';
    const g2 = prefix + nonceA + '/2/';
    const reopened = prefix + nonceB + '/1/';
    const cookie = {Cookie: 'media171=fixture-a1'};
    const suspiciousHeaders = {
        ...cookie, Authorization: 'Bearer synthetic-browser-secret',
        'X-Emby-Token': 'synthetic-legacy-secret',
        'X-MediaBrowser-Token': 'synthetic-legacy-two',
        'X-Emby-Authorization': 'MediaBrowser Token="synthetic-legacy-three"',
        'X-Api-Key': 'synthetic-api-secret',
        'Proxy-Authorization': 'Basic synthetic-proxy-secret',
        'X-Auth-Token': 'synthetic-alt-secret',
        'X-Forwarded-User': 'forged-user',
        Range: 'bytes=0-3',
        Accept: 'application/json',
    };
    await expect(200, g1 + 'Users/Me?Limit=10', suspiciousHeaders, result => {
        const forwarded = JSON.parse(result.body);
        assert.equal(forwarded.url, '/Users/Me?Limit=10');
        assert.equal(forwarded.headers.host, '127.0.0.1');
        assert.equal(forwarded.headers.range, 'bytes=0-3');
        assert.equal(forwarded.headers.accept, 'application/json');
        for (const name of [
            'cookie', 'authorization', 'x-emby-token',
            'x-mediabrowser-token', 'x-emby-authorization',
            'x-api-key', 'proxy-authorization', 'x-auth-token',
            'x-forwarded-user'
        ]) {
            assert.equal(forwarded.headers[name], undefined, 'Credential leaked: ' + name);
        }
    });
    await expect(200, g1 + 'Users/Me?SearchTerm=Hello%20World', cookie,
        result => assert.equal(JSON.parse(result.body).url,
            '/Users/Me?SearchTerm=Hello%20World'));
    await expect(403, g1 + 'Users/Me', {Cookie: 'media171=fixture-a2'});
    await expect(403, g1 + 'Users/Me');
    await expect(200, g2 + 'Users/Me', {Cookie: 'media171=fixture-a2'});
    await expect(200, reopened + 'Users/Me', {Cookie: 'media171=fixture-b1'});
    for (const resource of ['Users/Me', 'Items', 'Videos/test/master.m3u8', 'socket']) {
        await expect(403, g1 + resource, {Cookie: 'media171=fixture-b1'});
        await expect(403, reopened + resource, cookie);
    }
    for (const bad of [
        'media171=fixture-a1; media171=fixture-a2',
        'media171=fixture-a2; media171=fixture-a1',
        'media171=fixture-a1; media171=fixture-a1',
    ]) await expect(403, g1 + 'Users/Me', {Cookie: bad});
    await expect(403, g1 + 'Users/Me', {Cookie: ['media171=fixture-a1', 'media171=fixture-a2']});
    await expect(404, prefix + nonceA + '/01/Users/Me', cookie);
    await expect(404, prefix + nonceA.toUpperCase() + '/1/Users/Me', cookie);
    await expect(400, g1 + '../2/Users/Me', cookie);
    await expect(400, g1 + '/Users/Me', cookie);
    await expect(400, prefix + '%61' + nonceA.slice(1) + '/1/Users/Me', cookie);
    await expect(404, '/jellyfin/Users/Me', cookie);
    await expect(400, prefix + nonceA + '/%31/Users/Me', cookie);
    await expect(400, g1 + '%55sers/Me', cookie);
    await expect(400, g1 + '..%2FUsers/Me', cookie);
    const keys = [
        'ApiKey', 'api_key', 'APIKEY', 'access_token', 'Token',
        'Authorization', 'X-Emby-Token', 'x-mediabrowser-token',
        'api%5Fkey', 't%6Fken', 'random%5Fname'
    ];
    for (const key of keys) {
        await expect(400, g1 + 'Users/Me?' + key + '=synthetic-token', cookie);
    }
    await expect(302, g1 + 'redirect', cookie,
        r => assert.equal(r.headers.location, g1 + 'Users/Me?Limit=5'));
    await expect(200, g1 + 'Videos/test/master.m3u8', cookie, r => {
        assert.match(r.body, /^#EXTM3U/);
        assert.match(r.body, /segment0\.ts/);
    });
    await expect(206, g1 + 'Videos/test/segment0.ts',
        {...cookie, Range: 'bytes=0-3'}, r => {
            assert.equal(r.body, 'ABCD');
            assert.equal(r.headers['content-range'], 'bytes 0-3/4');
        });
    await expect(101, g1 + 'socket', {
        ...cookie, Connection: 'Upgrade', Upgrade: 'websocket',
        'Sec-WebSocket-Version': '13',
        'Sec-WebSocket-Key': 'dGhlIHNhbXBsZSBub25jZQ==',
        Authorization: 'Bearer synthetic-should-not-forward'
    }, r => assert.ok(r.headers['sec-websocket-accept']));
    await expect(403, g1 + 'socket', {
        Cookie: 'media171=fixture-a2', Connection: 'Upgrade', Upgrade: 'websocket',
        'Sec-WebSocket-Version': '13',
        'Sec-WebSocket-Key': 'dGhlIHNhbXBsZSBub25jZQ=='
    });
    console.log('PASS: ' + cases +
        ' actual nginx->Node observer assertions. No user credentials, host ports or egress.');
    console.log('LIMIT: synthetic HLS and WS only, not Jellyfin authentication or in-flight session cutoff.');
}

if (process.argv[2] === 'serve') serve();
else if (process.argv[2] === 'probe') {
    probe().catch(error => {
        console.error('FAIL observer assertion:', error.message);
        process.exitCode = 1;
    });
} else {
    console.error('Expected serve or probe');
    process.exitCode = 2;
}
