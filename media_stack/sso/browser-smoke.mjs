/**
 * WebKit (Safari engine) end-to-end check of real six-app HA ingress UI paths.
 * An isolated CI nginx stands in for HA's authenticated Core->Supervisor proxy.
 * Test credentials live only inside the disposable media container.
 */
import assert from 'node:assert/strict';
import { webkit, devices } from 'playwright';

const origin = process.env.MOCK_HA_ORIGIN || 'http://127.0.0.1:18123';
const ingress = `${origin}/api/hassio_ingress/mocktoken/`;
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
// Sonarr reports UI errors to Sentry. Do not leak test environment details
// to a third party; preserve all other external request escapes as failures.
await context.route('https://sentry.sonarr.tv/**', async route => {
  blockedTelemetry.push(route.request().url().split('?')[0]);
  await route.fulfill({ status: 204, body: '' });
});
page.on('pageerror', error => failures.push(`JS: ${error.message.slice(0, 180)}`));
page.on('requestfailed', request => failures.push(`network: ${request.url().slice(0, 180)} (${request.failure()?.errorText})`));
page.on('response', response => {
  const url = response.url();
  if (url.includes('/api/v3/') || url.includes('/api/v1/')) {
    apiResponses.push(`${response.status()} ${url.slice(0, 185)}`);
  }
  if (response.status() >= 400 && !url.includes('/favicon')) {
    failures.push(`HTTP ${response.status()}: ${url.slice(0, 180)}`);
  }
});
page.on('request', request => {
  if (request.url().startsWith('https://sentry.sonarr.tv/')) return;
  if (!request.url().startsWith(origin + '/api/hassio_ingress/mocktoken/')) {
    escaped.push(request.url().slice(0, 190));
  }
});

try {
  const response = await page.goto(ingress, { waitUntil: 'domcontentloaded' });
  assert.equal(response?.status(), 200, 'HA ingress dashboard must load');
  for (const [slug, title] of apps) {
    failures.length = 0;
    escaped.length = 0;
    blockedTelemetry.length = 0;
    apiResponses.length = 0;
    await page.goto(ingress, { waitUntil: 'domcontentloaded' });
    const launch = page.getByRole('link', { name: `Open ${title}` });
    assert.equal(await launch.count(), 1, `Dashboard must link to ${title}`);
    await launch.click();
    await page.waitForTimeout(2500);
    assert(page.url().startsWith(ingress + slug + '/'), `${title}: escaped HA ingress origin: ${page.url()}`);
    const body = (await page.locator('body').innerText()).slice(0, 300);
    const header = await page.title();
    console.log(`${slug}: url=${page.url()} title=${JSON.stringify(header)} body=${JSON.stringify(body)}`);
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
  }
  const jf = await page.evaluate(() => JSON.parse(localStorage.getItem('jellyfin_credentials') || '{}'));
  assert(jf.Servers?.some(x => x.AccessToken && x.UserId),
    'Jellyfin Web did not receive normal native credentials from HA sign-in');
  console.log('Safari/WebKit native UIs: all six launched through authenticated HA ingress');
} finally {
  await browser.close();
}
