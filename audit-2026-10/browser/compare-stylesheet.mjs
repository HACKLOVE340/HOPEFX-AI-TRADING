// Read-only, in-browser stylesheet differential. The served app is never changed.
// node compare-stylesheet.mjs <candidate.css> <out.json>
// The current stylesheet is replaced only in this isolated browser page.
import { readFileSync, writeFileSync } from 'node:fs';
import puppeteer from 'puppeteer-core';
import chromium from '@sparticuz/chromium';

const CSS = readFileSync(process.argv[2], 'utf8');
const OUT = process.argv[3];
const BASE = process.env.BASE_URL ?? 'http://127.0.0.1:8000';
const routes = (process.env.ROUTES ?? '/dashboard,/trade,/terminal,/portfolio').split(',');
const widths = (process.env.WIDTHS ?? '1440,768,390').split(',').map(Number);
const themes = (process.env.THEMES ?? 'light,dark').split(',');
const env = readFileSync(new URL('../../.env', import.meta.url), 'utf8');
const password = env.match(/^BOOTSTRAP_SUPERADMIN_PASSWORD=(.*)$/m)?.[1].trim();
if (!password || !OUT) throw new Error('password or output path unavailable');
const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: 'shell',
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'] });
const properties = ['display', 'position', 'top', 'left', 'right', 'bottom', 'overflow-x', 'overflow-y',
  'flex-direction', 'flex-wrap', 'align-items', 'justify-content', 'gap', 'grid-template-columns',
  'padding-top', 'padding-right', 'padding-bottom', 'padding-left', 'margin-top', 'margin-right', 'margin-bottom', 'margin-left',
  'font-size', 'font-weight', 'font-family', 'line-height', 'letter-spacing', 'white-space', 'text-transform',
  'color', 'background-color', 'border-top-color', 'border-top-width', 'border-top-style', 'border-radius',
  'box-shadow', 'outline-style', 'outline-color', 'outline-width', 'outline-offset', 'opacity', 'filter', 'transform', 'z-index'];
const report = { measured_at: new Date().toISOString(), candidate: process.argv[2], blocked_mutations: [], cases: [] };
try {
  const login = await browser.newPage();
  await login.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' });
  await login.waitForSelector('#identifier');
  await login.type('#identifier', 'superadmin@hopefx.io');
  await login.type('#password', password);
  await login.keyboard.press('Enter');
  await login.waitForFunction(() => !location.pathname.startsWith('/login'));
  await login.close();
  for (const theme of themes) for (const width of widths) for (const route of routes) {
    const page = await browser.newPage();
    await page.setViewport({ width, height: 1000, deviceScaleFactor: 1 });
    await page.evaluateOnNewDocument((t) => localStorage.setItem('hopefx-theme', t), theme);
    await page.setRequestInterception(true);
    page.on('request', (r) => {
      const u = new URL(r.url());
      if (u.pathname.startsWith('/api/') && u.pathname !== '/api/auth/refresh' && !['GET', 'HEAD', 'OPTIONS'].includes(r.method())) {
        report.blocked_mutations.push({ path: u.pathname, method: r.method() }); void r.abort();
      } else void r.continue();
    });
    await page.goto(`${BASE}${route}`, { waitUntil: 'networkidle2', timeout: 60000 });
    await page.waitForSelector('main h1', { timeout: 30000 });
    if (new URL(page.url()).pathname !== route) throw new Error(`capture left ${route} for ${new URL(page.url()).pathname}`);
    await new Promise((r) => setTimeout(r, 1500));
    await page.addStyleTag({ content: '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}' });
    const before = await page.evaluate((props) => {
      const root = document.querySelector('main') ?? document.body;
      return [...root.querySelectorAll('*')].filter((el) => {
        const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
      }).map((el, i) => {
        el.setAttribute('data-f144-compare', String(i));
        const s = getComputedStyle(el), r = el.getBoundingClientRect();
        return { id: i, tag: el.tagName, class: el.getAttribute('class'), text: el.textContent?.trim().slice(0, 40),
          style: Object.fromEntries(props.map((p) => [p, s.getPropertyValue(p)])), rect: [r.x, r.y, r.width, r.height].map((n) => Math.round(n * 10) / 10) };
      });
    }, properties);
    await page.evaluate((css) => {
      const link = document.querySelector('link[rel="stylesheet"][href*="/assets/index-"]');
      if (!link) throw new Error('served stylesheet not found');
      const style = document.createElement('style'); style.textContent = css; link.replaceWith(style);
    }, CSS);
    const after = await page.evaluate((props) => [...document.querySelectorAll('[data-f144-compare]')].map((el) => {
      const s = getComputedStyle(el), r = el.getBoundingClientRect();
      return { id: Number(el.getAttribute('data-f144-compare')), style: Object.fromEntries(props.map((p) => [p, s.getPropertyValue(p)])),
        rect: [r.x, r.y, r.width, r.height].map((n) => Math.round(n * 10) / 10) };
    }), properties);
    const byId = new Map(after.map((e) => [e.id, e]));
    const differences = [], counts = {};
    for (const b of before) {
      const a = byId.get(b.id);
      if (!a) { counts.missing_node = (counts.missing_node ?? 0) + 1; continue; }
      const changes = {};
      for (const p of properties) if (b.style[p] !== a.style[p]) {
        changes[p] = { before: b.style[p], after: a.style[p] }; counts[p] = (counts[p] ?? 0) + 1;
      }
      if (JSON.stringify(b.rect) !== JSON.stringify(a.rect)) { changes.rect = { before: b.rect, after: a.rect }; counts.rect = (counts.rect ?? 0) + 1; }
      if (Object.keys(changes).length) differences.push({ tag: b.tag, class: b.class, text: b.text, changes });
    }
    report.cases.push({ route, width, theme, elements: before.length, changed: differences.length, counts, examples: differences.slice(0, 35) });
    writeFileSync(OUT, JSON.stringify({ ...report, complete: false }, null, 2) + '\n');
    console.log(theme, width, route, `${differences.length}/${before.length}`, JSON.stringify(counts));
    await page.close();
  }
} catch (error) { report.error = String(error); process.exitCode = 1; } finally { await browser.close(); }
report.complete = !report.error && report.cases.length === routes.length * widths.length * themes.length;
writeFileSync(OUT, JSON.stringify(report, null, 2) + '\n');
if (report.cases.some((c) => c.changed > 0 || c.counts.missing_node)) process.exitCode = 1;
