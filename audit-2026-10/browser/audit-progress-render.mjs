/**
 * Verify the in-app review surface renders, as a browser sees it.
 *
 * Two screenshots and a set of assertions:
 *   /review/          — the server-rendered progress page (no session needed)
 *   /audit-progress   — the same data inside the React app (superadmin session)
 *
 * The password is read from the repository's own `.env` (bootstrap_dev writes a
 * generated one there) and is never printed.
 */
import { createRequire } from 'node:module';

import { signInSuperadmin } from './login.mjs';

const require = createRequire(import.meta.url);
const puppeteer = require('puppeteer-core');
const chromium = require('@sparticuz/chromium');

const BASE = 'http://127.0.0.1:8000';

const results = [];
const check = (name, ok, detail = '') => {
  results.push({ name, ok, detail });
  console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ` — ${detail}` : ''}`);
};

const browser = await puppeteer.launch({
  executablePath: await chromium.executablePath(),
  args: [...chromium.args, '--no-sandbox', '--disable-dev-shm-usage'],
  headless: 'shell',
  env: { ...process.env, LD_LIBRARY_PATH: '/tmp/al2023/lib' },
});

try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 1000, deviceScaleFactor: 1 });
  // Two signals, kept apart on purpose:
  //   * `pageerror`   — a JavaScript exception. Always a defect; zero is the bar.
  //   * `console`     — includes "Failed to load resource", which is only a
  //                     restatement of an HTTP status. Those are judged by the
  //                     status check below, against the responses this harness
  //                     itself caused, so a 500 cannot hide behind a filter.
  const consoleErrors = [];
  const jsErrors = [];
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', (e) => jsErrors.push(String(e)));

  const responses = [];
  page.on('response', (r) => {
    if (r.status() >= 400) {
      let path = r.url();
      try { path = new URL(r.url()).pathname; } catch { /* keep the raw string */ }
      responses.push({ status: r.status(), method: r.request().method(), path });
    }
  });

  /**
   * The statuses this harness asks for, and nothing else.
   *
   * `POST /api/auth/login` answers 401 on the first attempt — the account holds a
   * second factor, and the code is supplied on the second. That 401 is the login
   * screen working, not a fault. Every other non-2xx response, including any 401
   * from anywhere else, is reported and fails the run.
   */
  const expectedStatus = (r) => r.method === 'POST' && r.path === '/api/auth/login';

  // ── 1. The server-rendered page ───────────────────────────────────────────
  const response = await page.goto(`${BASE}/review/`, { waitUntil: 'networkidle0' });
  check('/review/ answers 200', response.status() === 200, `status ${response.status()}`);
  const facts = await page.evaluate(() => {
    const text = document.body.innerText;
    return {
      tiles: [...document.querySelectorAll('.tile')].map((t) => t.innerText.replace(/\n/g, ' ')).length,
      rows: document.querySelectorAll('table tr').length,
      frames: document.querySelectorAll('figure img').length,
      surfaces: document.querySelectorAll("a[href^='/review/surface/']").length,
      // innerText returns the RENDERED text, and these labels are uppercased by
      // CSS — so the match is case-insensitive by necessity, not by taste.
      saysFindings: /findings in the register/i.test(text),
      saysConfirmed: /rows still classed confirmed/i.test(text),
      saysAwaiting: /awaiting your verdict/i.test(text),
      awaitingSection: /Waiting on you/i.test(text),
      classNote: /The class is the register/.test(text),
      overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    };
  });
  check('tiles render', facts.tiles >= 8, `${facts.tiles} tiles`);
  check('the register table renders', facts.rows >= 25, `${facts.rows} rows`);
  check('captured frames render as images', facts.frames >= 5, `${facts.frames} images`);
  check('review surfaces are linked', facts.surfaces >= 3, `${facts.surfaces} surface links`);
  check('the progress vocabulary is on the page', facts.saysFindings && facts.saysConfirmed && facts.saysAwaiting);
  check('the awaiting-verdict section is on the page', facts.awaitingSection);
  check('the class column is explained', facts.classNote);
  check('no sideways scroll at 1440', !facts.overflow);

  const brokenImages = await page.evaluate(() =>
    [...document.querySelectorAll('figure img')].filter((i) => !i.complete || i.naturalWidth === 0).length);
  check('every frame actually loaded', brokenImages === 0, `${brokenImages} broken`);

  await page.screenshot({ path: '/tmp/review-page-1440.png', fullPage: true });
  console.log('  screenshot: /tmp/review-page-1440.png');

  // ── 2. The same data inside the app, as superadmin ───────────────────────
  const session = await signInSuperadmin(page, BASE);
  if (session.twoFactor === 'no-secret') {
    check('the superadmin second factor could be answered', false,
      `the platform asked for a code and ${session.secretFile} is not readable — enrol with audit-2026-10/enrol_operator_2fa.py`);
    throw new Error('no TOTP secret for the seeded superadmin');
  }
  check('the superadmin second factor was answered',
    session.twoFactor === 'supplied' || session.twoFactor === 'not-asked', session.twoFactor);
  check('the superadmin session is established', !session.url.includes('/login'), `at ${session.url}`);

  // How much traffic does one operator page cost? The default API rate limit is
  // 120 requests/minute per caller, and this is the measurement that says whether
  // a page load can approach it.
  /**
   * Navigate the way the operator does: inside the app.
   *
   * A full page load in this environment cannot restore the session — the
   * refresh call answers 503 while the token-revocation store is unavailable,
   * and the SPA signs the user out (recorded as F-80). Clicking through does not
   * refresh, so this is both the faithful journey and the only one that works
   * here.
   */
  const spaNavigate = async (target) => {
    await page.evaluate((t) => {
      window.history.pushState(null, '', t);
      window.dispatchEvent(new PopStateEvent('popstate'));
    }, target);
    await new Promise((r) => setTimeout(r, 1200));
  };

  // Counted from the *responses*, and printed as a list, because a bare count is
  // a number nobody can check. `request` events made the earlier figures move for
  // reasons that had nothing to do with the page (a request served by the service
  // worker or the HTTP cache does not always surface as one), so the count now
  // comes from what the browser actually received, with the paths named.
  const apiRequests = [];
  page.on('response', (r) => {
    const url = r.url();
    if (url.includes('/api/') || url.includes('/review/')) apiRequests.push(`${r.request().method()} ${new URL(url).pathname}`);
  });
  // The journey: Operations hub → the Audit Progress item.
  await spaNavigate('/operations');
  // Wait for the anchor instead of sleeping a fixed interval: the hub renders its
  // items asynchronously, which made this click land in one run and miss in the
  // next. The wait is bounded, and its expiry is still a FAIL — a hub that never
  // links the page has not linked the page.
  let anchorFound = true;
  try {
    await page.waitForSelector('a[href="/audit-progress"]', { timeout: 15000 });
  } catch {
    anchorFound = false;
  }
  const clicked = anchorFound
    ? await page.evaluate(() => {
        const link = document.querySelector('a[href="/audit-progress"]');
        if (!link) return false;
        link.click();
        return true;
      })
    : false;
  check('the Operations hub links the page', clicked, clicked ? '' : 'no anchor to /audit-progress after 15 s');
  // Wait for the page's own content, not a fixed interval. The checks below ask
  // what the page says once it is legible, and a fixed 2.5 s window measured the
  // machine instead: under load (a full vitest run beside this one) the shell had
  // rendered while the summary was still in flight, and four content checks failed
  // on a page that was fine a second later. The wait is bounded and its expiry is
  // still a FAIL — a page that never loads its content has not loaded its content.
  const loadStart = Date.now();
  let contentLoaded = true;
  try {
    await page.waitForFunction(() => /findings in the register/i.test(document.body.innerText), { timeout: 20000 });
  } catch {
    contentLoaded = false;
  }
  const loadMs = Date.now() - loadStart;
  check('the page becomes legible within 20 s of the click', contentLoaded, contentLoaded ? '' : 'register counts never rendered');
  const apiPaths = [...new Set(apiRequests)];
  console.log(`  measured: ${apiRequests.length} responses to /api/ or /review/ during one /audit-progress load, content legible after ${loadMs} ms`);
  console.log(`    ${apiPaths.length} distinct: ${apiPaths.slice(0, 8).join(', ')}${apiPaths.length > 8 ? `, … +${apiPaths.length - 8} more` : ''}`);
  const appFacts = await page.evaluate(() => {
    const text = document.body.innerText;
    return {
      title: /Audit Progress/.test(text),
      saysFindings: /findings in the register/i.test(text),
      saysConfirmed: /rows still classed confirmed/i.test(text),
      surfaces: document.querySelectorAll("a[href^='/review/surface/']").length,
      frames: document.querySelectorAll("img[src^='/review/evidence/']").length,
      harnesses: /harnesses proven able to fail/i.test(text),
      runs: /measured runs/i.test(text),
      pillPass: /PASS/.test(text),
      hasRoot: !!document.querySelector('#root'),
    };
  });
  check('the app route renders the page inside the shell', appFacts.title && appFacts.hasRoot);
  check('the app page shows the register counts', appFacts.saysFindings && appFacts.saysConfirmed);
  check('the app page links the review surfaces', appFacts.surfaces >= 3, `${appFacts.surfaces}`);
  check('the app page shows the captured frames', appFacts.frames >= 5, `${appFacts.frames}`);
  check('the app page shows the harnesses and runs', appFacts.harnesses && appFacts.runs && appFacts.pillPass);

  // Guarded: a screenshot is evidence, not the thing being measured. If the page
  // has no layout box the capture throws and the run dies before the summary, so
  // the width is measured first and a missing frame is reported instead of fatal.
  const box = await page.evaluate(() => {
    const el = document.documentElement;
    return { w: el ? el.clientWidth : 0, root: !!document.querySelector('#root') };
  });
  if (box.root && box.w > 0) {
    await page.screenshot({ path: '/tmp/audit-progress-app-1440.png', fullPage: true });
    console.log(`  screenshot: /tmp/audit-progress-app-1440.png (${box.w}px wide)`);
  } else {
    console.log(`  screenshot skipped: the page has no layout box (width ${box.w}, root ${box.root}) — the checks above are the measurement`);
  }

  // The sandbox cannot reach fonts.googleapis.com, so the two font stylesheets
  // fail here regardless of the page. Counted and named rather than ignored: an
  // error this check cannot distinguish from a real one would hide a real one.
  const fontFailures = consoleErrors.filter((e) => /fonts\.googleapis/.test(e) || /ERR_CONNECTION_CLOSED/.test(e));
  console.log(`  environment: ${fontFailures.length} stylesheet requests to fonts.googleapis.com failed (no outbound access here)`);
  const unexpected = responses.filter((r) => !expectedStatus(r));
  console.log(`  statuses at or above 400: ${responses.length} (all from this harness's own steps), of which unexpected: ${unexpected.length}`);
  check('every non-2xx response is one this harness asked for', unexpected.length === 0,
    unexpected.slice(0, 3).map((r) => `${r.status} ${r.method} ${r.path}`).join(' | ')
      || responses.map((r) => `${r.status} ${r.method} ${r.path}`).join(' | ') || 'none');
  check('the page raised no JavaScript exception', jsErrors.length === 0, jsErrors.slice(0, 2).join(' | '));

  const failed = results.filter((r) => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} browser checks passed`);
  process.exitCode = failed.length ? 1 : 0;
} finally {
  await browser.close();
}
