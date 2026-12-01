/* Owner page staged as the AI Core presence page: runtime proof (2026-12-01).
 *
 * Runs against the real API on :8000 serving the built app. Logs in through the
 * UI (superadmin with TOTP; then admin), with unpkg.com resolved to 0.0.0.0, so
 * the page can only boot if three@0.186.1 is answered locally. Records CSP
 * violations and service-worker control inside the frame, the page's sha256 as
 * served, and screenshots of: AI Core (framed), the page opened directly, and
 * the admin's denied state. Credentials are read from .env and never printed.
 *
 *   BASE=http://localhost:8000 OUT=<dir> TOTP_FILE=<file> node frontend/scripts/owner_page_staged_capture.cjs
 */
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { chromium } = require('playwright');

const BASE = process.env.BASE || 'http://localhost:8000';
const OUT = process.env.OUT;
const ROOT = path.resolve(__dirname, '..', '..');
const env = Object.fromEntries(fs.readFileSync(path.join(ROOT, '.env'), 'utf8').split('\n')
  .filter((l) => /^[A-Z0-9_]+=/.test(l)).map((l) => [l.slice(0, l.indexOf('=')), l.slice(l.indexOf('=') + 1)]));

function totp(secretB32) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';  // pragma: allowlist secret (base32 alphabet)
  let bits = '';
  for (const c of secretB32.replace(/=+$/, '').toUpperCase()) bits += alphabet.indexOf(c).toString(2).padStart(5, '0');
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const h = crypto.createHmac('sha1', key).update(counter).digest();
  const o = h[h.length - 1] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, '0');
}

async function login(page, email, password, secret) {
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' });
  await page.fill('input[placeholder="trader@hopefx.io or username"]', email);
  await page.fill('input[type="password"]', password);
  if (secret) {
    const code = page.locator('input[placeholder="000000"]');
    if (await code.count()) await code.fill(totp(secret));
  }
  await page.click('button[type="submit"]');
  await page.waitForTimeout(3000);
  if (secret && (await page.locator('input[placeholder="000000"]').count())) {
    await page.fill('input[placeholder="000000"]', totp(secret));
    await page.click('button[type="submit"]');
    await page.waitForTimeout(3000);
  }
}

const watch = `
  window.__cspv = [];
  document.addEventListener('securitypolicyviolation', (e) => window.__cspv.push(e.blockedURI + ' ' + e.violatedDirective));
`;

(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM || undefined,
    args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist',
      '--host-resolver-rules=MAP unpkg.com 0.0.0.0'],
  });
  const report = { base: BASE, at: new Date().toISOString(), viewport: [1390, 2000], unpkg_mapped_to: '0.0.0.0' };

  // ── superadmin ──
  const ctx = await browser.newContext({ viewport: { width: 1390, height: 2000 } });
  await ctx.addInitScript(watch);
  // SCENARIO=slow: the page's own hook delays its model load past its 15 s watchdog.
  if (process.env.SCENARIO === 'slow') await ctx.addInitScript('window.__DELAY_GLB = 20000;');
  const unpkg = [];
  ctx.on('response', (r) => { if (r.url().startsWith('https://unpkg.com/')) unpkg.push({ url: r.url(), status: r.status(), fromServiceWorker: r.fromServiceWorker() }); });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  await login(page, 'superadmin@hopefx.io', env.BOOTSTRAP_SUPERADMIN_PASSWORD, fs.readFileSync(process.env.TOTP_FILE, 'utf8').trim());
  await page.goto(`${BASE}/ai-core`, { waitUntil: 'domcontentloaded' });
  if (process.env.SCENARIO === 'refused') {
    // The API was started with PRESENCE_WORLD_PAGE_DIR pointing at an empty folder.
    await page.waitForTimeout(15000);
    report.refused = {
      frame_present: await page.locator('iframe[title="Owner presence world page"]').count(),
      status: await page.locator('[role="status"]').allInnerTexts(),
      fallback_layout_group: await page.locator('[role="group"][aria-label="Presence layout"]').count(),
      page_route_status: (await ctx.request.get(`${BASE}/api/presence/world/page`)).status(),
    };
    await page.screenshot({ path: path.join(OUT, 'ai-core-presence-refused-fallback-1390x2000.png') });
    fs.writeFileSync(path.join(OUT, 'capture-refused.json'), JSON.stringify(report, null, 2) + '\n');
    console.log(JSON.stringify(report.refused, null, 2));
    await browser.close();
    return;
  }
  const frameEl = await page.waitForSelector('iframe[title="Owner presence world page"]', { timeout: 60000 });
  const frame = await frameEl.contentFrame();
  await frame.waitForFunction(() => window.__protoBooted === true, null, { timeout: 180000 });
  for (let i = 0; i < 8; i++) {
    await page.waitForTimeout(1000);
    if (process.env.DEBUG_EXIT) console.log('t', i, await page.locator('iframe[title="Owner presence world page"]').count(), JSON.stringify(await page.locator('[role="status"]').allInnerTexts()), await page.locator('[role="tab"][aria-selected="true"]').allInnerTexts());
  }
  const box = await frameEl.boundingBox();


  report.framed = {
    booted: true,
    frame_box: box,
    controlled_by_worker: await frame.evaluate(() => !!navigator.serviceWorker && !!navigator.serviceWorker.controller),
    csp_violations_in_frame: await frame.evaluate(() => window.__cspv),
    csp_violations_in_app: await page.evaluate(() => window.__cspv),
    page_errors: errors.slice(),
    sandbox: await frameEl.getAttribute('sandbox'),
    layout_switch_present: await page.locator('[role="group"][aria-label="Presence layout"]').count(),
  };
  await page.screenshot({ path: path.join(OUT, 'ai-core-presence-framed-1390x2000.png') });
  const served = await ctx.request.get(`${BASE}/api/presence/world/page`, { timeout: 120000 });
  const body = await served.body();
  report.served_page = { status: served.status(), bytes: body.length, sha256: crypto.createHash('sha256').update(body).digest('hex'), header_sha256: served.headers()['x-page-sha256'] };

  // the page opened directly, same viewport as the frame
  const direct = await ctx.newPage();
  await direct.goto(`${BASE}/api/presence/world/page`, { waitUntil: 'domcontentloaded' });
  await direct.waitForFunction(() => window.__protoBooted === true, null, { timeout: 180000 });
  await direct.waitForTimeout(8000);
  report.direct = {
    controlled_by_worker: await direct.evaluate(() => !!navigator.serviceWorker.controller),
    csp_violations: await direct.evaluate(() => window.__cspv),
  };
  await direct.screenshot({ path: path.join(OUT, 'owner-page-direct-1390x2000.png') });
  if (process.env.SCENARIO === 'slow') {
    report.slow = { frame_after_boot: await page.locator('iframe[title="Owner presence world page"]').count(),
      reload_button_shown: await frame.evaluate(() => { const r = document.getElementById('plReload'); return !!r && !r.hidden; }) };
    fs.writeFileSync(path.join(OUT, 'capture-slow.json'), JSON.stringify(report, null, 2) + '\n');
    console.log(JSON.stringify(report.slow)); await browser.close(); return;
  }
  // Esc inside the page belongs to the page: open its palette, Esc closes it, the frame stays.
  if (process.env.DEBUG_ESC) await page.evaluate(() => { window.__keys = []; addEventListener('keydown', (e) => window.__keys.push([e.key, String(e.target && e.target.tagName), document.activeElement && document.activeElement.tagName]), true); });
  await frameEl.focus(); // keys must land in the page, not the app (which has its own Ctrl+K palette)
  await page.keyboard.press('Control+k');
  await page.waitForTimeout(800);
  report.page_escape = { focus_in_frame: await frame.evaluate(() => document.hasFocus()), palette_open: await frame.evaluate(() => !document.getElementById('palette').hidden) };
  await page.keyboard.press('Escape');
  await page.waitForTimeout(800);
  if (process.env.DEBUG_ESC) console.log('APPKEYS', JSON.stringify(await page.evaluate(() => window.__keys)), 'frames', await page.locator('iframe[title="Owner presence world page"]').count());
  report.page_escape.palette_open_after_escape = await frame.evaluate(() => !document.getElementById('palette').hidden);
  report.page_escape.frame_after_escape = await page.locator('iframe[title="Owner presence world page"]').count();
  // Exit (owner decision 2026-12-01): Esc on the app document, then the button.
  report.exit = { button_visible: await page.getByRole('button', { name: 'Back to AI Core' }).isVisible() };
  // App-level Esc applies when focus is in the app document, not in the page.
  await page.evaluate(() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); window.focus(); });
  await page.keyboard.press('Escape');
  await page.waitForTimeout(1500);
  report.exit.after_escape_frame = await page.locator('iframe[title="Owner presence world page"]').count();
  report.exit.after_escape_tab = await page.locator('[role="tab"][aria-selected="true"]').innerText();
  await page.locator('[role="tab"]', { hasText: 'Presence' }).click();
  await page.waitForSelector('iframe[title="Owner presence world page"]', { timeout: 60000 });
  await page.getByRole('button', { name: 'Back to AI Core' }).click();
  await page.waitForTimeout(1500);
  report.exit.after_click_frame = await page.locator('iframe[title="Owner presence world page"]').count();
  report.exit.after_click_tab = await page.locator('[role="tab"][aria-selected="true"]').innerText();
  report.unpkg_requests = unpkg;
  await ctx.close();

  // ── admin: denied ──
  const actx = await browser.newContext({ viewport: { width: 1390, height: 2000 } });
  const apage = await actx.newPage();
  await login(apage, 'admin@hopefx.io', env.BOOTSTRAP_ADMIN_PASSWORD, null);
  await apage.goto(`${BASE}/ai-core`, { waitUntil: 'domcontentloaded' });
  await apage.waitForTimeout(6000);
  const route = await actx.request.get(`${BASE}/api/presence/world/page`);
  const sw = await actx.request.get(`${BASE}/api/presence/world/sw.js`);
  report.admin = {
    page_route_status: route.status(),
    worker_route_status: sw.status(),
    presence_tab_present: await apage.locator('[role="tab"]', { hasText: 'Presence' }).count(),
    frame_present: await apage.locator('iframe[title="Owner presence world page"]').count(),
    url: apage.url(),
  };
  await apage.screenshot({ path: path.join(OUT, 'admin-ai-core-denied-1390x2000.png') });
  await actx.close();

  await browser.close();
  fs.writeFileSync(path.join(OUT, 'capture.json'), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report, null, 2));
})().catch((e) => { console.error(e); process.exit(1); });
