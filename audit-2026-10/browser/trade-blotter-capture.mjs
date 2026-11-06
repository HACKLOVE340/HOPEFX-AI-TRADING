// audit-2026-10/browser/trade-blotter-capture.mjs
// ---------------------------------------------------------------------------
// F-41/F-143: read-only walkthrough of the live trade blotter. Sort/filter/search,
// review and CANCEL (never confirm), then follow an actual position-detail link.
// Every attempted trading mutation is blocked and reported. Authentication is the
// only intentional POST. No paper/live position is changed by this instrument.
// Usage: FORCE_THEME=light LD_LIBRARY_PATH=/tmp/al2023/lib node trade-blotter-capture.mjs out.json
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import path from "node:path";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const THEME = process.env.FORCE_THEME ?? "light";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 9000);
const outPath = process.argv[2] ?? `trade-blotter-${THEME}.json`;
const shotDir = process.env.SHOT_DIR ?? "";
if (shotDir) mkdirSync(shotDir, { recursive: true });

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}

// The same sandbox-free Chromium build the other instruments use: the packaged
// browser is a brotli tarball unpacked once into /tmp/al2023, and it is the only
// Chromium in this image whose shared libraries are present.
function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
unpackIfNeeded();
const { default: chromium } = await import("@sparticuz/chromium");

const browser = await puppeteer.launch({
  executablePath: await chromium.executablePath(),
  headless: "shell",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"],
});

const out = { theme: THEME, base: BASE, when: new Date().toISOString(), blocked_mutations: [], page_errors: [] };

try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1600, height: 1000, deviceScaleFactor: 1 });
  page.on('pageerror', (error) => out.page_errors.push(String(error)));
  await page.setRequestInterception(true);
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.pathname.startsWith('/api/trading/') && !['GET', 'HEAD', 'OPTIONS'].includes(request.method())) {
      out.blocked_mutations.push({ method: request.method(), path: url.pathname });
      void request.abort();
    } else void request.continue();
  });
  await page.evaluateOnNewDocument((t) => {
    try { localStorage.setItem("hopefx-theme", t); } catch { /* ignore */ }
  }, THEME);

  // ── sign in ────────────────────────────────────────────────────────────────
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 60000 });
  const password = envValue("BOOTSTRAP_SUPERADMIN_PASSWORD");
  await page.evaluate((t) => localStorage.setItem("hopefx-theme", t), THEME);
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 60000 });
  await page.waitForSelector("#identifier", { timeout: 30000 });
  await page.type("#identifier", "superadmin@hopefx.io", { delay: 6 });
  await page.type("#password", password, { delay: 6 });
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 30000 });
  await new Promise((r) => setTimeout(r, 2500));

  await page.goto(`${BASE}/trade`, { waitUntil: 'networkidle2', timeout: 60000 });
  await new Promise((r) => setTimeout(r, SETTLE_MS));
  const root = '[data-testid="positions-blotter"][data-scope="all"]';
  await page.waitForSelector(root);
  const read = () => page.$eval(root, (el) => ({
    state: el.getAttribute('data-state'),
    rows: [...el.querySelectorAll('tbody tr')].map((r) => ({
      symbol: r.querySelector('td')?.textContent.trim(),
      text: r.textContent.replace(/\s+/g, ' ').trim(),
      href: r.querySelector('a[href^="/positions/"]')?.getAttribute('href'),
    })),
    status: el.querySelector('[role="status"]')?.textContent.replace(/\s+/g, ' ').trim(),
    sorts: [...el.querySelectorAll('th[aria-sort]')].map((th) => ({ name: th.getAttribute('aria-label'), direction: th.getAttribute('aria-sort') })),
    text: el.textContent.replace(/\s+/g, ' ').trim().slice(0, 900),
  }));
  out.initial = await read();
  out.control_ids_unique = await page.evaluate(() => {
    const ids = [...document.querySelectorAll('[data-testid="positions-blotter"] input, [data-testid="positions-blotter"] select')].map((el) => el.id);
    return ids.length > 0 && ids.every(Boolean) && ids.length === new Set(ids).size;
  });
  await page.$eval(root, (el) => [...el.querySelectorAll('th button')].find((b) => b.textContent.trim() === 'P&L')?.click());
  await page.waitForFunction((selector) => document.querySelector(`${selector} th[aria-label="P&L"]`)?.getAttribute('aria-sort') === 'descending', {}, root);
  out.sorted = await read();
  const selects = await page.$$(`${root} select`);
  if (selects.length !== 2) throw new Error(`expected state and side controls, received ${selects.length}`);
  await selects[1].select('short');
  out.short_only = await read();
  await selects[1].select('all');
  await page.type(`${root} input[type="search"]`, 'ZZZ-NO-MATCH');
  await page.waitForFunction((selector) => document.querySelector(selector)?.getAttribute('data-state') === 'no-matches', {}, root);
  out.no_matches = await read();
  await page.$eval(root, (el) => [...el.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Clear filters')?.click());
  await page.waitForFunction((selector, count) => document.querySelectorAll(`${selector} tbody tr`).length === count, {}, root, out.initial.rows.length);
  out.recovered = await read();
  if (out.recovered.rows.length !== out.initial.rows.length) throw new Error('clearing filters did not restore the received book');

  // Review, focus and Escape are exercised; Confirm is deliberately never pressed.
  const enabled = await page.$eval(root, (el) => {
    const b = [...el.querySelectorAll('button')].find((b) => /^Close displayed/.test(b.textContent));
    return !!b && !b.disabled;
  });
  if (enabled) {
    await page.$eval(root, (el) => [...el.querySelectorAll('button')].find((b) => /^Close displayed/.test(b.textContent))?.click());
    await page.waitForFunction(() => document.activeElement?.textContent === 'Cancel');
    out.review = await page.$eval(root, (el) => ({
      message: el.querySelector('[role="group"]')?.textContent.replace(/\s+/g, ' ').trim(),
      focus: document.activeElement?.textContent,
    }));
    await page.keyboard.press('Escape');
    await page.waitForFunction((selector) => !document.querySelector(`${selector} [role="group"]`), {}, root);
    out.review.cancelled_with_focus_restored = await page.$eval(root, (el) =>
      !el.querySelector('[role="group"]') && /^Close displayed/.test(document.activeElement?.textContent ?? ''));
  } else out.review = { unverified: 'current feed did not permit a batch review' };

  out.anatomy = await page.evaluate(() => {
    const el = document.querySelector('main') ?? document.body;
    const count = (s) => el.querySelectorAll(s).length;
    return {
      route: '/trade', path: '/trade', chars_innerText: el.innerText.length,
      counts_content: { buttons: count('button'), links: count('a[href]'), inputs: count('input,select,textarea'), forms: count('form'), tables: count('table'), table_rows: count('table tr'), canvases: count('canvas'), charts: count('[class*=chart],[class*=Chart]') },
      headings: [...el.querySelectorAll('h1,h2,h3')].map((h) => h.textContent.trim()),
      markers: { empty_state: false, loading: false, error_state: false, access_denied: false },
      all_links: [...el.querySelectorAll('a[href]')].map((a) => ({ href: a.getAttribute('href'), text: a.textContent.trim() })),
    };
  });
  // The additional F5 evidence is a real in-place empty-state + recovery probe,
  // not a claim made from the happy-path page's lack of error text.
  out.empty_state_probe_passed = /No matching positions/.test(out.no_matches.text) && out.no_matches.rows.length === 0 && out.recovered.rows.length === out.initial.rows.length;
  out.flow_anatomy = { ...out.anatomy, markers: { ...out.anatomy.markers, empty_state: out.empty_state_probe_passed },
    observation_method: 'in-place empty-state and recovery probe, not a static happy-path capture',
    state_probe: 'No-match filter reached and recovered in this read-only run' };
  if (shotDir) await page.screenshot({ path: path.join(shotDir, `trade-blotter-${THEME}.png`), fullPage: true });
  out.viewports = [];
  for (const width of [1600, 1280, 768, 390]) {
    await page.setViewport({ width, height: 1000, deviceScaleFactor: 1 });
    await new Promise((r) => setTimeout(r, 200));
    out.viewports.push(await page.evaluate((viewport) => ({ viewport,
      document_width: document.documentElement.scrollWidth,
      viewport_width: document.documentElement.clientWidth,
      no_page_overflow: document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1,
      minimum_filter_height: Math.min(...[...document.querySelectorAll('[data-testid="positions-blotter"] select, [data-testid="positions-blotter"] input')].map((el) => el.getBoundingClientRect().height)),
    }), width));
  }
  await page.setViewport({ width: 1600, height: 1000, deviceScaleFactor: 1 });
  const detail = out.recovered.rows[0]?.href;
  if (detail) {
    await page.goto(`${BASE}${detail}`, { waitUntil: 'networkidle2', timeout: 60000 });
    await page.waitForFunction(() => !!document.querySelector('main h1')?.textContent?.trim(), { timeout: 30000 });
    out.detail = { expected_symbol: out.recovered.rows[0]?.symbol, href: detail, resolved_path: new URL(page.url()).pathname,
      heading: await page.$eval('main', (el) => el.querySelector('h1')?.textContent.trim()) };
  } else out.detail = { unverified: 'no received position to inspect' };
} finally {
  await browser.close();
}
writeFileSync(outPath, JSON.stringify(out, null, 2) + '\n');
const passed = out.initial?.rows?.length > 0 && out.empty_state_probe_passed && out.control_ids_unique &&
  out.blocked_mutations.length === 0 && out.page_errors.length === 0 && out.detail?.resolved_path === out.detail?.href && !!out.detail?.expected_symbol &&
  out.detail.heading?.includes(out.detail.expected_symbol);
console.log(JSON.stringify({ theme: THEME, rows: out.initial?.rows?.length, empty_recovery: out.empty_state_probe_passed,
  detail: out.detail, blocked_mutations: out.blocked_mutations.length, page_errors: out.page_errors, passed }, null, 2));
if (!passed) process.exitCode = 1;
