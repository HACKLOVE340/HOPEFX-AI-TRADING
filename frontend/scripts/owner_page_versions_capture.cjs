/* Owner page versions, side by side (owner decision 2026-12-01).
 *
 * Signs in as the dev superadmin (TOTP) against the real API serving the built app, with unpkg.com mapped to
 * 0.0.0.0, and for each pinned version opens the page directly at 1390x2000 and at phone width (390x844):
 * booted, CSP violations, page errors, the requests the page made (must be same-origin GETs on the allowlist),
 * and v2's real readings. Then AI Core (the new version by default, ?page=original for the owner's) and the
 * admin's denied state. Writes PNGs and versions.json to OUT. Credentials come from .env and are never printed.
 *
 *   BASE=http://localhost:8000 OUT=<dir> TOTP_FILE=<file> CHROMIUM=<path> node frontend/scripts/owner_page_versions_capture.cjs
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
const VERSIONS = { original: '', v2: '2026-12-01-real-data', v3: '2026-12-01-globe-land' };
const VIEWPORTS = { desktop: { width: 1390, height: 2000 }, phone: { width: 390, height: 844 } };
const ALLOWED = [/^\/api\/presence\/world\//, /^\/api\/ai\/presence\/signals$/, /^\/api\/chat\/status$/, /^\/api\/ai-core\/presence$/, /^\/api\/ai-core\/agents$/, /^\/api\/news\/geopolitical\/events$/];

function totp(secretB32) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'; // pragma: allowlist secret
  let bits = '';
  for (const c of secretB32.replace(/=+$/, '').toUpperCase()) bits += alphabet.indexOf(c).toString(2).padStart(5, '0');
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8); counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const h = crypto.createHmac('sha1', key).update(counter).digest(); const o = h[h.length - 1] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, '0');
}
async function uiLogin(page, email, password, secret) {
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded', timeout: 120000 });
  await page.fill('input[placeholder="trader@hopefx.io or username"]', email);
  await page.fill('input[type="password"]', password);
  const code = page.locator('input[placeholder="000000"]'); if (secret && (await code.count())) await code.fill(totp(secret));
  await page.click('button[type="submit"]'); await page.waitForTimeout(3000);
  if (secret && (await page.locator('input[placeholder="000000"]').count())) { await page.fill('input[placeholder="000000"]', totp(secret)); await page.click('button[type="submit"]'); await page.waitForTimeout(3000); }
}
const watch = `window.__cspv = []; document.addEventListener('securitypolicyviolation', (e) => window.__cspv.push(e.blockedURI + ' ' + e.violatedDirective));`;

async function signedIn(browser, viewport, email, password, secret) {
  const ctx = await browser.newContext({ viewport });
  await ctx.addInitScript(watch);
  const body = { email, password }; if (secret) body.totp_code = totp(secret);
  const r = await ctx.request.post(`${BASE}/api/auth/login`, { data: body });
  if (r.status() !== 200) throw new Error('login ' + r.status());
  return ctx;
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined,
    args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--host-resolver-rules=MAP unpkg.com 0.0.0.0'] });
  const secret = fs.readFileSync(process.env.TOTP_FILE, 'utf8').trim();
  const report = { base: BASE, at: new Date().toISOString(), unpkg_mapped_to: '0.0.0.0', direct: {}, ai_core: {} };

  for (const [vk, vv] of Object.entries(VIEWPORTS)) {
    for (const [name, v] of Object.entries(VERSIONS)) {
      const ctx = await signedIn(browser, vv, 'superadmin@hopefx.io', env.BOOTSTRAP_SUPERADMIN_PASSWORD, secret);
      const page = await ctx.newPage(); const errors = []; page.on('pageerror', (e) => errors.push(String(e)));
      // the worker must control the page before it loads, as the AI Core loader guarantees
      await page.goto(`${BASE}/api/presence/world/sw.js`, { timeout: 120000 });
      await page.evaluate(async () => { const r = await navigator.serviceWorker.register('/api/presence/world/sw.js', { scope: '/api/presence/world/' }); const w = r.installing || r.waiting || r.active; if (w.state !== 'activated') await new Promise((res) => w.addEventListener('statechange', () => w.state === 'activated' && res())); });
      // every request the page makes: same-origin GETs on the allowlist; blob:/data: are in-page; unpkg must be answered by the worker
      const reqs = []; const unpkg = []; const local = [];
      ctx.on('request', (rq) => { const raw = rq.url(); if (/^(blob|data):/.test(raw)) { local.push(raw.slice(0, 5)); return; } if (raw.startsWith('https://unpkg.com/')) return; const u = new URL(raw); reqs.push(rq.method() + ' ' + (u.origin === BASE ? u.pathname : raw)); });
      ctx.on('response', (rs) => { if (rs.url().startsWith('https://unpkg.com/')) unpkg.push({ url: rs.url(), fromServiceWorker: rs.fromServiceWorker() }); });
      const url = `${BASE}/api/presence/world/page${v ? '?v=' + v : ''}`;
      const resp = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 120000 });
      const bytes = await resp.body();
      await page.waitForFunction(() => window.__protoBooted === true, null, { timeout: 180000 });
      await page.waitForTimeout(9000);
      const out = {
        sha256: crypto.createHash('sha256').update(bytes).digest('hex'), bytes: bytes.length,
        controlled_by_worker: await page.evaluate(() => !!navigator.serviceWorker.controller),
        csp_violations: await page.evaluate(() => window.__cspv), page_errors: errors,
        requests: [...new Set(reqs)],
        real: await page.evaluate(() => (window.__real ? { polls: window.__real.polls, panels: Object.fromEntries(Object.entries(window.__real.panels).map(([k, x]) => [k, x.state + ' | ' + x.text])), geo: window.__real.geo.state + ' | ' + window.__real.geo.reason, banner: (document.getElementById('bannerText') || {}).textContent, roster: document.getElementById('rosterHead').textContent, reviewer_asides: [...document.querySelectorAll('.layout>aside')].map((a) => getComputedStyle(a).display) } : null)),
      };
      out.requests_outside_allowlist = out.requests.filter((r) => !(r.startsWith('GET /') && ALLOWED.some((re) => re.test(r.slice(4)))));
      out.unpkg_requests = unpkg.length; out.unpkg_not_from_worker = unpkg.filter((x) => !x.fromServiceWorker).map((x) => x.url);
      out.in_page_blob_or_data_requests = local.length;
      report.direct[`${name}_${vk}`] = out;
      await page.screenshot({ path: path.join(OUT, `${name}-direct-${vk}.png`) });
      await ctx.close();
    }
  }

  // AI Core: default (new version) and ?page=original
  for (const [label, q] of [['default', ''], ['original', '?page=original']]) {
    const ctx = await browser.newContext({ viewport: VIEWPORTS.desktop }); await ctx.addInitScript(watch);
    const page = await ctx.newPage(); await uiLogin(page, 'superadmin@hopefx.io', env.BOOTSTRAP_SUPERADMIN_PASSWORD, secret); await page.goto(`${BASE}/ai-core${q}`, { waitUntil: 'domcontentloaded', timeout: 120000 });
    const frameEl = await page.waitForSelector('iframe[title="Owner presence world page"]', { timeout: 60000 });
    const frame = await frameEl.contentFrame(); await frame.waitForFunction(() => window.__protoBooted === true, null, { timeout: 180000 });
    await page.waitForTimeout(6000);
    report.ai_core[label] = { src: await frameEl.getAttribute('src'), box: await frameEl.boundingBox(), exit_button: await page.getByRole('button', { name: 'Back to AI Core' }).count(), csp_violations: await frame.evaluate(() => window.__cspv) };
    await page.screenshot({ path: path.join(OUT, `ai-core-${label}-1390x2000.png`) });
    await ctx.close();
  }

  // admin: denied
  const actx = await browser.newContext({ viewport: VIEWPORTS.desktop });
  const apage = await actx.newPage(); await uiLogin(apage, 'admin@hopefx.io', env.BOOTSTRAP_ADMIN_PASSWORD, null); await apage.goto(`${BASE}/ai-core`, { waitUntil: 'domcontentloaded', timeout: 120000 }); await apage.waitForTimeout(5000);
  report.admin = { v2_route: (await actx.request.get(`${BASE}/api/presence/world/page?v=${VERSIONS.v2}`)).status(), original_route: (await actx.request.get(`${BASE}/api/presence/world/page`)).status(), frame_present: await apage.locator('iframe[title="Owner presence world page"]').count() };
  await apage.screenshot({ path: path.join(OUT, 'admin-ai-core-denied-1390x2000.png') });
  await actx.close();

  await browser.close();
  fs.writeFileSync(path.join(OUT, 'versions.json'), JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify({ direct: Object.fromEntries(Object.entries(report.direct).map(([k, x]) => [k, { sha: x.sha256.slice(0, 12), csp: x.csp_violations.length, errors: x.page_errors.length, outside: x.requests_outside_allowlist, unpkg_not_from_worker: x.unpkg_not_from_worker, real: x.real && x.real.panels }])), ai_core: report.ai_core, admin: report.admin }, null, 1));
})().catch((e) => { console.error(String(e).split('\n')[0]); process.exit(1); });
