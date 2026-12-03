'use strict';
// Synthetic observing broker for the EXACT Jellyfin HA nginx menu location.
// Absolutely no HA/Jellyfin credentials, accounts, network egress or media.
const http = require('node:http');
const fs = require('node:fs');
const assert = require('node:assert/strict');

const socket = '/run/media-stack-jellyfin-login.sock';
const port = 18089;

if (process.argv[2] === 'serve') {
    try { fs.unlinkSync(socket); } catch (e) {
        if (e.code !== 'ENOENT') throw e;
    }
    const server = http.createServer((req, res) => {
        const result = {path: req.url, method: req.method, headers: req.headers};
        const body = JSON.stringify(result);
        res.writeHead(200, {
            'Content-Type': 'application/json',
            'Cache-Control': 'no-store',
            'Content-Length': Buffer.byteLength(body)
        });
        res.end(body);
    });
    server.listen(socket, () => {
        fs.chmodSync(socket, 0o777); // private disposable rootless pod volume only
        console.log('READY: observing broker bound to disposable UNIX socket');
    });
} else if (process.argv[2] === 'probe') {
    function fetch(path, method = 'GET', headers = {}) {
        return new Promise((resolve, reject) => {
            const req = http.request({
                host: '127.0.0.1', port, method, path, headers, timeout: 5000
            }, (res) => {
                const chunks = [];
                res.on('data', c => chunks.push(c));
                res.on('end', () => resolve({
                    status: res.statusCode,
                    headers: res.headers,
                    body: Buffer.concat(chunks).toString()
                }));
            });
            req.on('error', reject);
            req.on('timeout', () => req.destroy(new Error('observer probe timeout')));
            req.end();
        });
    }

    async function main() {
        const path = '/jellyfin/web/config.json';
        const valid = {
            'X-Remote-User-Groups': 'system-admin',
            'X-Remote-User-Id': 'synthetic-ha-admin',
            'X-Ingress-Path': '/api/hassio_ingress/mocktoken'
        };
        let count = 0;
        async function test(expected, target, headers = valid, method = 'GET', observe) {
            const result = await fetch(target, method, headers);
            assert.equal(result.status, expected,
                method + ' ' + target + ' expected ' + expected + ' got ' +
                result.status + ': ' + result.body.slice(0, 180));
            if (observe) observe(result);
            console.log('PASS HTTP ' + expected + ' ' + method + ' ' + target);
            count++;
        }
        await test(200, path, {
            ...valid,
            Cookie: 'synthetic-cookie-secret',
            Authorization: 'Bearer synthetic-browser-native-token',
            'X-Emby-Token': 'synthetic-native-token',
            'X-Forwarded-User': 'forged-user',
            'X-Api-Key': 'synthetic-browser-api-key'
        }, 'GET', (res) => {
            const backend = JSON.parse(res.body);
            assert.equal(backend.path, '/web-config');
            assert.equal(backend.method, 'GET');
            assert.equal(backend.headers['x-ingress-path'], valid['X-Ingress-Path']);
            assert.equal(backend.headers['x-media-ha-user-id'],
                         valid['X-Remote-User-Id']);
            for (const secret of ['cookie', 'authorization', 'x-emby-token',
                                  'x-forwarded-user', 'x-api-key',
                                  'x-remote-user-id', 'x-remote-user-groups']) {
                assert.equal(backend.headers[secret], undefined,
                    'Unexpected browser header forwarded: ' + secret);
            }
            assert.equal(res.headers['cache-control'], 'no-store');
        });
        await test(403, path, {...valid, 'X-Remote-User-Groups':'system-users'});
        await test(403, path, {...valid, 'X-Remote-User-Groups':'not-system-admin'});
        await test(403, path, {...valid, 'X-Remote-User-Groups':''});
        await test(403, path, {...valid, 'X-Remote-User-Id':''});
        await test(403, path, {...valid, 'X-Ingress-Path':'/api/hassio_ingress/../../evil'});
        await test(403, path, {...valid, 'X-Ingress-Path':'/api/hassio_ingress/mocktoken/extra'});
        await test(400, path + '?ApiKey=synthetic-token');
        await test(400, path + '?other=value');
        await test(405, path, valid, 'POST');
        await test(405, path, valid, 'HEAD');
        await test(404, '/jellyfin/web/no-config.json');
        await test(404, '/jellyfin/_profile_route/g1/web/config.json', valid);
        await test(404, '/web/config.json', valid);
        console.log('PASS ' + count + ' real nginx -> UNIX observer HTTP assertions. No host ports or accounts.');
        console.log('LIMIT source exact location in adapted test-only server (no HA Supervisor peer-IP rule or Jellyfin Web UI)');
    }
    main().catch(err => {
        console.error('FAIL: ' + err.stack);
        process.exitCode = 1;
    });
} else {
    console.error('Usage: node native-web-menu-nginx-observer.js serve|probe');
    process.exitCode = 2;
}
