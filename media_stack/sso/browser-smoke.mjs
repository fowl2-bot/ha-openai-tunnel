/**
 * WebKit (Safari engine) end-to-end check of real six-app HA ingress UI paths.
 * An isolated CI nginx stands in for HA's authenticated Core->Supervisor proxy.
 * Test credentials live only inside the disposable media container.
 */
import assert from 'node:assert/strict';
import { webkit, devices } from 'playwright';
import { mkdir } from 'node:fs/promises';

const origin = process.env.MOCK_HA_ORIGIN || 'http://127.0.0.1:18123';
const ingress = `${origin}/api/hassio_ingress/mocktoken/`;
const panel = `${origin}/app/media-stack-sso`;
const apps = [
  ['sonarr', 'Sonarr'], ['radarr', 'Radarr'], ['prowlarr', 'Prowlarr'],
  ['qbittorrent', 'qBittorrent'], ['seerr', 'Seerr'], ['jellyfin', 'Jellyfin'],
];
const browser = await webkit.launch({ headless: true });
const context = await browser.newContext({ ...devices['iPhone 13'] });
context.setDefaultTimeout(15000);
const page = await context.newPage();
const failures = [];
const escaped = [];
const blockedTelemetry = [];
const apiResponses = [];
const appFailures = [];
function safeUrl(raw) {
  try {
    const url = new URL(raw);
    for (const key of url.searchParams.keys()) {
      if (/api.?key|token|auth|password|session|secret|ticket|sid/i.test(key)) {
        url.searchParams.set(key, '[redacted]');
      }
    }
    return url.toString().slice(0, 200);
  } catch (_) { return '[invalid URL]'; }
}
// Sonarr reports UI errors to Sentry. Do not leak test environment details
// to a third party; preserve all other external request escapes as failures.
// Sonarr uses sentry.sonarr.tv; Radarr and Prowlarr use sentry.servarr.com.
// These are client-error telemetry endpoints, not UI assets. Never send
// generated test details outside the disposable HA mock environment.
await context.route(/^https:\/\/sentry\.(?:sonarr\.tv|servarr\.com)\//, async route => {
  blockedTelemetry.push(route.request().url().split('?')[0]);
  await route.fulfill({ status: 204, body: '' });
});
// Seerr legitimately loads posters from TMDB. Stub that *known image CDN*
// with a small opaque, deterministic image so the CI browser neither leaks
// its test activity nor mistakes product images for an authentication bypass.
const imageStub = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLytQAAAABJRU5ErkJggg==', 'base64');
await context.route('https://image.tmdb.org/**', async route => {
  await route.fulfill({ status: 200, contentType: 'image/png', body: imageStub });
});
page.on('pageerror', error => failures.push(`JS: ${(error.stack || error.message).slice(0, 450)}`));
page.on('requestfailed', request => failures.push(`network: ${safeUrl(request.url())} (${request.failure()?.errorText})`));
page.on('response', response => {
  const url = response.url();
  if (url.includes('/api/v3/') || url.includes('/api/v1/')) {
    apiResponses.push(`${response.status()} ${safeUrl(url)}`);
  }
  if (response.status() >= 400 && !url.includes('/favicon')) {
    failures.push(`HTTP ${response.status()}: ${safeUrl(url)}`);
  }
});
page.on('request', request => {
  if (/^https:\/\/sentry\.(?:sonarr\.tv|servarr\.com)\//.test(request.url())) return;
  if (request.url().startsWith('https://image.tmdb.org/')) return;
  if (request.url() === panel) return;
  if (!request.url().startsWith(origin + '/api/hassio_ingress/mocktoken/')) {
    escaped.push(safeUrl(request.url()));
  }
});
// The qBittorrent diagnostics UI intentionally opens in a separate tab:
// upstream scripts rely on parent === self and cannot run in a nested iframe.
// Capture errors and URL escapes there, just as we do for embedded apps.
context.on('page', other => {
  if (other === page) return;
  other.on('pageerror', error => failures.push(`popup JS: ${(error.stack || error.message).slice(0, 450)}`));
  other.on('requestfailed', req => failures.push(`popup network: ${safeUrl(req.url())} (${req.failure()?.errorText})`));
  other.on('response', res => {
    if (res.status() >= 400 && !res.url().includes('/favicon'))
      failures.push(`popup HTTP ${res.status()}: ${safeUrl(res.url())}`);
  });
  other.on('request', req => {
    if (!req.url().startsWith(ingress + 'qbittorrent/'))
      escaped.push(safeUrl(req.url()));
  });
});

try {
  const response = await page.goto(panel, { waitUntil: 'domcontentloaded' });
  assert.equal(response?.status(), 200, 'HA sidebar panel shell must load');
  const dashboard = page.frameLocator('#ha-app-iframe');
  const native = dashboard.frameLocator('#media-app-frame');
  await dashboard.getByRole('heading', { name: 'Media Stack' }).waitFor();
  const onboarding = dashboard.getByRole('link', { name: 'Pair a phone or TV' });
  assert.equal(await onboarding.count(), 1, 'Device onboarding link absent');
  await onboarding.click();
  await native.getByRole('heading', { name: 'Connect a phone or TV' }).waitFor();
  await native.getByRole('textbox', { name: 'Six-digit Quick Connect code' }).waitFor();
  const managedNotice = await native.locator('body').innerText();
  assert(managedNotice.includes('Media Stack Viewer') && managedNotice.includes('non-admin'),
    'Device pairing must identify non-admin playback account');
  await page.getByRole('button', { name: 'Media Stack SSO' }).click();
  await dashboard.getByRole('heading', { name: 'Media Stack' }).waitFor();
  assert(await dashboard.locator('#media-app-view').isHidden(),
    'HA sidebar reselect did not close device pairing');
  console.log('Onboarding: server address, non-admin pairing and sidebar return verified');
  // Simulate the vulnerable preview's old administrator credential. The new
  // HA-ingress bootstrap must purge it before creating any per-user session.
  await page.evaluate(() => localStorage.setItem('jellyfin_credentials', JSON.stringify({
    Servers: [{ Id: 'legacy-server', ManualAddress: 'legacy-admin-origin',
                AccessToken: 'LEGACY_ADMIN_TOKEN_MUST_BE_PURGED', UserId: 'admin' }]
  })));
  for (const [slug, title] of apps) {
    failures.length = 0;
    escaped.length = 0;
    blockedTelemetry.length = 0;
    apiResponses.length = 0;
    try {
      if (slug === 'qbittorrent') {
        const launch = dashboard.getByRole('link', { name: 'Open qBittorrent in a new tab' });
        assert.equal(await launch.count(), 1, 'qBittorrent diagnostic launch missing');
        const opened = context.waitForEvent('page');
        await launch.click();
        const popup = await opened;
        try {
          await popup.waitForLoadState('domcontentloaded');
          await popup.waitForTimeout(2500);
          assert(popup.url().startsWith(ingress + 'qbittorrent/'),
            'qBittorrent new tab escaped HA ingress');
          const content = await popup.locator('body').innerText();
          assert(/qbittorrent|add torrent|transfers/i.test(content),
            'qBittorrent did not load a functional native UI');
          assert(!/log in|username.*password/i.test(content),
            'qBittorrent should not require a second login');
          assert.equal(failures.length, 0, `qBittorrent JS/network errors: ${failures.join(' | ')}`);
          assert.equal(escaped.length, 0, `qBittorrent escaped HA ingress: ${escaped.join(' | ')}`);
          assert.equal(page.url(), panel, 'qBittorrent took over the HA dashboard');
          console.log('qBittorrent: new-tab HA ingress native UI passed');
        } finally { await popup.close(); }
        continue;
      }
      const launchName = slug === 'jellyfin'
        ? 'Watch in Jellyfin' : `Open ${title} through Home Assistant`;
      const launch = dashboard.getByRole('link', { name: launchName });
      assert.equal(await launch.count(), 1, `Dashboard must link to ${title}`);
      await launch.click();
      await native.locator('body').waitFor({ state: 'visible' });
      await page.waitForTimeout(2500);
      const serviceFrame = page.frames().find(f => f.url().startsWith(ingress + slug + '/'));
      assert(serviceFrame, `${title} did not open inside persistent HA dashboard shell`);
      assert.equal(page.url(), panel, `${title} changed parent HA sidebar route`);
      const body = (await native.locator('body').innerText()).slice(0, 300);
      const header = await serviceFrame.title();
      console.log(`${slug}: url=${serviceFrame.url()} title=${JSON.stringify(header)} body=${JSON.stringify(body)}`);
    if (apiResponses.length) console.log(`${slug}: browser API responses: ${JSON.stringify(apiResponses.slice(0, 20))}`);
    if (failures.length) console.log(`${slug}: resource and JS errors: ${JSON.stringify(failures.slice(0, 18))}`);
    if (escaped.length) console.log(`${slug}: unexpected outgoing URLs: ${JSON.stringify(escaped.slice(0, 18))}`);
    if (blockedTelemetry.length) console.log(`${slug}: blocked ${blockedTelemetry.length} external telemetry request(s)`);
    if (escaped.length) {
      throw new Error(`${slug} loaded resources outside ingress: ${escaped.slice(0, 6).join(' | ')}`);
    }
    if (failures.length) {
      throw new Error(`${slug} browser resource/JS failures: ${failures.slice(0, 9).join(' | ')}`);
    }
    assert(!/sign in to (sonarr|radarr|prowlarr|qbittorrent)/i.test(body),
      `${slug} shows a second login prompt`);
    assert(!/404\s+not found|FailedToLoadTranslationsFromApi|VersionNumber/i.test(body),
      `${slug} renders an untranslated or error page`);
    // An already-selected HA sidebar entry is a same-route navigation, not
    // an iframe reload. The dashboard's parent listener must reset the UI.
    await page.getByRole('button', { name: 'Media Stack SSO' }).click();
    await dashboard.getByRole('heading', { name: 'Media Stack' }).waitFor();
    assert(await dashboard.locator('#media-app-view').isHidden(),
      `${slug}: sidebar reselect did not restore the dashboard`);
    assert.equal(await dashboard.locator('#media-app-frame').getAttribute('src'), null,
      `${slug}: reselect left the old native UI running`);
    } catch (error) {
      appFailures.push(`${slug}: ${error.message.slice(0, 700)}`);
      console.error(`WEBKIT FAILURE [${slug}]: ${error.message.slice(0, 700)}`);
      // Finish the other five apps instead of spending one complete Nix rebuild
      // per frontend failure. Capture a screenshot without any credentials.
      try {
        const folder = 'media_stack/sso/browser-artifacts';
        await mkdir(folder, { recursive: true });
        await page.screenshot({ path: `${folder}/${slug}.png`, fullPage: true });
      } catch (_) { /* page may have been destroyed; preserve primary error */ }
    } finally {
      if (apiResponses.length) console.log(`${slug}: API response summary: ${JSON.stringify(apiResponses.slice(0, 24))}`);
      if (failures.length) console.log(`${slug}: resource/JS summary: ${JSON.stringify(failures.slice(0, 24))}`);
      if (escaped.length) console.log(`${slug}: outgoing URL summary: ${JSON.stringify(escaped.slice(0, 24))}`);
    }
  }
  try {
    const stored = await page.evaluate(() => localStorage.getItem('jellyfin_credentials') || '');
    const jf = JSON.parse(stored);
    assert.equal(jf.Servers?.length, 1,
      'Stale Jellyfin Web credentials should be purged, not preserved');
    assert.equal(jf.Servers[0].AccessToken, 'ha-managed-jellyfin-session-v1',
      'A real Jellyfin bearer token reached Home Assistant browser storage');
    assert(!stored.includes('LEGACY_ADMIN_TOKEN_MUST_BE_PURGED'),
      'Previous administrator bearer token survived SSO migration');
    const user = await page.evaluate(async target => {
      const response = await fetch(`${target}/jellyfin/Users/Me`, { credentials: 'same-origin' });
      if (!response.ok) throw new Error(`Authenticated Web user failed: ${response.status}`);
      return response.json();
    }, ingress.slice(0, -1));
    assert.equal(user.Id.replaceAll('-', '').toLowerCase(),
      jf.Servers[0].UserId.replaceAll('-', '').toLowerCase(),
      'Jellyfin Web API did not match HA-bound browser user');
    assert.equal(user.Policy.IsAdministrator, false,
      'Jellyfin Web issued a privileged session to HA origin');
    assert.equal(user.Policy.IsDisabled, false,
      'Jellyfin Web signed into a disabled playback user');
    console.log('Jellyfin Web: non-admin, HA-user-bound, no native bearer in localStorage');
  } catch (error) {
    appFailures.push(`Jellyfin browser session: ${error.message}`);
  }
  assert.equal(appFailures.length, 0,
    `WebKit found ${appFailures.length} app issue(s): ${appFailures.join(' | ')}`);
  console.log('Safari/WebKit native UIs: all six launched through authenticated HA ingress');
} finally {
  await browser.close();
}
