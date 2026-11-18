#!/usr/bin/env node
// Offline contract test for the unmodified, SHA-pinned upstream Jellyfin Tizen adapter.
// Emulates the Tizen JavaScript API only: this does NOT test playback or real TV firmware.
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const sourcePath = process.argv[2];
if (!sourcePath) {
    console.error('Usage: node verify-shell.cjs /path/to/jellyfin-tizen/tizen.js');
    process.exit(2);
}
const source = fs.readFileSync(sourcePath, 'utf8');

function startAdapter(store) {
    const listeners = new Map();
    const registered = [];
    const unregistered = [];
    let exited = false;
    const tizen = {
        application: { getCurrentApplication: () => ({
            appInfo: { version: '12.0-test' }, exit: () => { exited = true; }
        }) },
        systeminfo: { getPropertyValue: (name, success) => {
            assert.equal(name, 'DISPLAY');
            success({ resolutionWidth: 1920, resolutionHeight: 1080 });
        } },
        tvinputdevice: {
            registerKey: name => { registered.push(name); },
            unregisterKey: name => { unregistered.push(name); }
        }
    };
    const window = { addEventListener: (name, fn) => listeners.set(name, fn) };
    const context = {
        tizen, window,
        webapis: { productinfo: {
            is8KPanelSupported: () => false,
            isUdPanelSupported: () => true
        } },
        localStorage: {
            getItem: name => store.get(name) ?? null,
            setItem: (name, value) => store.set(name, value)
        },
        navigator: { userAgent: 'Synthetic Tizen test' },
        location: { hash: '#/home' },
        btoa: value => Buffer.from(value, 'latin1').toString('base64'),
        console: { log() {}, info() {}, warn() {}, error() {} },
        Date
    };
    vm.runInNewContext(source, context, { filename: sourcePath, timeout: 1000 });
    return { ...context, listeners, registered, unregistered, get exited() { return exited; } };
}

async function main() {
    const store = new Map();
    const fixture = startAdapter(store);
    const shell = fixture.window.NativeShell;
    assert.ok(shell && shell.AppHost, 'upstream adapter must expose the native shell');
    assert.equal(shell.AppHost.appName(), 'Jellyfin for Tizen');
    assert.equal(shell.AppHost.appVersion(), '12.0-test');
    assert.equal(shell.AppHost.getDefaultLayout(), 'tv');
    assert.equal(shell.AppHost.screen(), null);
    assert.equal(shell.AppHost.deviceName(), 'Samsung Smart TV');
    assert.equal(shell.AppHost.supports('MultiServer'), true);
    assert.equal(shell.AppHost.supports('subtitleappearancesettings'), true);
    assert.equal(shell.AppHost.supports('subtitleburnsettings'), true);
    assert.equal(shell.AppHost.supports('arbitrary-bespoke-feature'), false);
    assert.equal(shell.AppHost.getDeviceProfile(flags => flags).enableMkvProgressive, false);
    assert.equal(shell.AppHost.getDeviceProfile(flags => flags).enableSsaRender, true);
    assert.equal(shell.AppHost.getSyncProfile(flags => flags).enableMkvProgressive, false);
    // Server-injected web plugins are NOT registered by the packaged TV adapter.
    assert.deepEqual(Array.from(shell.getPlugins()), []);
    assert.ok(store.has('_deviceId2'));
    const identity = shell.AppHost.deviceId();
    assert.equal(startAdapter(store).window.NativeShell.AppHost.deviceId(), identity);

    const info = await shell.AppHost.init();
    assert.equal(info.deviceId, identity);
    assert.deepEqual(shell.AppHost.screen() && [shell.AppHost.screen().width, shell.AppHost.screen().height], [3840, 2160]);

    fixture.listeners.get('load')();
    assert.ok(fixture.registered.includes('MediaFastForward'));
    assert.ok(fixture.registered.includes('MediaPlay'));
    fixture.location.hash = '#/video/123';
    fixture.listeners.get('viewshow')();
    assert.ok(fixture.registered.includes('MediaPlayPause'));
    fixture.location.hash = '#/home';
    fixture.listeners.get('viewshow')();
    assert.ok(fixture.unregistered.includes('MediaPlayPause'));
    shell.AppHost.exit();
    assert.equal(fixture.exited, true);
    console.log('PASS: upstream Jellyfin Tizen adapter — offline shell, profiles, plugins, key handling and 4K display contract');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
