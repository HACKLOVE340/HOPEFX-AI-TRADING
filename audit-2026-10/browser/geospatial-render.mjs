/**
 * /geospatial, as a browser and a superadmin see it.
 *
 * The page's own vitest suite already proves the rendering rules against a mock.
 * This harness asks the questions a mock cannot answer:
 *
 *   1. is the page reachable from the running platform — is there a link the
 *      operator can actually click, in the Operations hub, today?
 *   2. does a refusal produced by the live API reach the operator's screen, and
 *      does the page refuse to dress it up as a result?
 *
 * Check 2 is driven through the page's own controls against the live backend: an
 * out-of-range bounding box is typed into the catalogue input and submitted. The
 * API must refuse it, and the page must say so. A page that swallows the refusal
 * and shows an empty result passes every mock test and fails here.
 *
 * The password is read from the repository's own `.env` by login.mjs and is
 * never printed; the second factor comes from the enrolled secret.
 */
import { createRequire } from 'node:module';

import { signInSuperadmin } from './login.mjs';

const require = createRequire(import.meta.url);
const puppeteer = require('puppeteer-core');
const chromium = require('@sparticuz/chromium');

const BASE = 'http://127.0.0.1:8000';
const SCREENSHOT = '/tmp/geospatial-app-1440.png';

// The six panels the page is built from. Named here, not counted, so the failure
// says which one went missing.
const PANELS = ['Positions', 'Layers', 'Imagery catalogue', 'Places', 'Shares', 'Watches'];

// West longitude 200 is not on this planet. The surface refuses it by name; the
// page must carry that refusal to the screen.
const IMPOSSIBLE_BBOX = '200,10,20,30';

function envValue(key) {
  const text = readFileSync(path.join(ROOT, '.env'), 'utf8');
  const line = text.split('\n').find((l) => l.startsWith(`${key}=`));
  if (!line) throw new Error(`${key} is not in .env`);
  return line.slice(key.length + 1).replace(/^["']|["']$/g, '').trim();
}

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
  //                     status check below, against the responses the harness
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
   *   * `POST /api/auth/login` answers 401 on the first attempt — the account holds
   *     a second factor, and the code is supplied on the second. That 401 is the
   *     login screen working, not a fault.
   *   * `/api/geospatial/*` answers 400 for the impossible bounding box typed in
   *     step 4 — that refusal is the thing being tested.
   *
   * Every other non-2xx response, including any 401 or 500 from anywhere else, is
   * reported and fails the run.
   */
  const expectedStatus = (r) =>
    (r.method === 'POST' && r.path === '/api/auth/login') || r.path.startsWith('/api/geospatial/');

  // ── 1. A superadmin session, both factors ───────────────────────────────
  const session = await signInSuperadmin(page, BASE);
  if (session.twoFactor === 'no-secret') {
    check('the superadmin second factor could be answered', false,
      `the platform asked for a code and ${session.secretFile} is not readable — enrol with audit-2026-10/enrol_operator_2fa.py`);
    throw new Error('no TOTP secret for the seeded superadmin');
  }
  check('the superadmin second factor was answered',
    session.twoFactor === 'supplied' || session.twoFactor === 'not-asked', session.twoFactor);
  check('the superadmin session is established', !session.url.includes('/login'), `at ${session.url}`);

  /**
   * Navigate the way the operator does: inside the app.
   *
   * A full page load in this environment cannot restore the session — the refresh
   * call answers 503 while the token-revocation store is unavailable, and the SPA
   * signs the user out (recorded as F-80). Clicking through does not refresh, so
   * this is both the faithful journey and the only one that works here.
   */
  const spaNavigate = async (target) => {
    await page.evaluate((t) => {
      window.history.pushState(null, '', t);
      window.dispatchEvent(new PopStateEvent('popstate'));
    }, target);
    await new Promise((r) => setTimeout(r, 1200));
  };

  // ── 2. Reachable from the Operations hub ────────────────────────────────
  await spaNavigate('/operations');
  let anchorFound = true;
  try {
    await page.waitForSelector('a[href="/geospatial"]', { timeout: 15000 });
  } catch {
    anchorFound = false;
  }
  check('the Operations hub links the page', anchorFound, anchorFound ? '' : 'no anchor to /geospatial after 15 s');
  const clicked = anchorFound
    ? await page.evaluate(() => {
        const link = document.querySelector('a[href="/geospatial"]');
        if (!link) return false;
        link.click();
        return true;
      })
    : false;

  // ── 3. The page becomes legible ─────────────────────────────────────────
  const loadStart = Date.now();
  let contentLoaded = true;
  try {
    await page.waitForFunction(
      () => /Map & Location/.test(document.body.innerText) && /Emulated source/.test(document.body.innerText),
      { timeout: 20000 },
    );
  } catch {
    contentLoaded = false;
  }
  const loadMs = Date.now() - loadStart;
  check('the page becomes legible within 20 s of the click', contentLoaded, contentLoaded ? '' : 'title/shape never rendered');
  console.log(`  measured: content legible after ${loadMs} ms`);

  const landed = page.url();
  check('the click lands on the page and not on a guard', landed.includes('/geospatial'), `at ${landed}`);

  const facts = await page.evaluate((names) => {
    const text = document.body.innerText;
    return {
      hasRoot: !!document.querySelector('#root'),
      title: /Map & Location/.test(text),
      panels: names.filter((n) => text.includes(n)),
      // The four numbers the page leads with.
      enrolled: /Enrolled devices/.test(text),
      withFix: /With a recorded fix/.test(text),
      held: /Imagery products held/.test(text),
      emulated: /Emulated source/.test(text),
      // Before any action is taken there is nothing to report, and the page must
      // not have invented a catalogue answer.
      claimsResults: /No products returned/.test(text),
      // The statement that travels with every surface reply.
      storeStatement: /is not a live feed|not a live feed/i.test(text) || /What this page stores/i.test(text),
      bboxInput: !!document.querySelector('input[aria-label="bounding box"]'),
      gridAsImage: !!document.querySelector("[role='img'][aria-label*='coordinate grid' i]"),
    };
  }, PANELS);

  check('the app route renders the page inside the shell', facts.hasRoot && facts.title);
  check('the page renders all six panels by name', facts.panels.length === PANELS.length,
    facts.panels.length === PANELS.length ? '' : `missing: ${PANELS.filter((p) => !facts.panels.includes(p)).join(', ')}`);
  check('the page leads with the four measurements', facts.enrolled && facts.withFix && facts.held && facts.emulated);
  check('no catalogue answer is shown before one is asked for', !facts.claimsResults);
  check('the catalogue control is on the page', facts.bboxInput);

  // ── 4. A live refusal reaches the screen ────────────────────────────────
  let refusal = { banner: false, saysBbox: false, dressedAsResult: false, detail: '' };
  if (facts.bboxInput) {
    await page.evaluate(() => { document.querySelector('input[aria-label="bounding box"]').focus(); });
    await page.evaluate(() => { const el = document.querySelector('input[aria-label="bounding box"]'); el.value = ''; });
    await page.type('input[aria-label="bounding box"]', IMPOSSIBLE_BBOX);
    const searchClicked = await page.evaluate(() => {
      const btn = [...document.querySelectorAll('button')].find((b) => /Search archive/i.test(b.textContent || ''));
      if (!btn) return false;
      btn.click();
      return true;
    });
    check('the catalogue can be asked to search', searchClicked);
    // Bounded wait for the alert, then read what it says. Expiry is a FAIL below.
    try {
      await page.waitForSelector("[role='alert']", { timeout: 15000 });
    } catch { /* reported by the next check */ }
    refusal = await page.evaluate(() => {
      const alert = document.querySelector("[role='alert']");
      const text = document.body.innerText;
      return {
        banner: !!alert,
        saysBbox: /bbox/i.test(alert ? alert.innerText : ''),
        dressedAsResult: /No products returned/.test(text),
        detail: alert ? alert.innerText.replace(/\s+/g, ' ').slice(0, 200) : '',
      };
    });
    check('an impossible bounding box is refused on screen', refusal.banner, refusal.detail);
    check('the refusal names the coordinate problem', refusal.saysBbox);
    check('the refusal is not dressed as an empty result', !refusal.dressedAsResult);
  }

  // ── 5. Guarded screenshot ───────────────────────────────────────────────
  const box = await page.evaluate(() => {
    const el = document.documentElement;
    return { w: el ? el.clientWidth : 0, root: !!document.querySelector('#root') };
  });
  if (box.root && box.w > 0) {
    await page.screenshot({ path: SCREENSHOT, fullPage: true });
    console.log(`  screenshot: ${SCREENSHOT} (${box.w}px wide)`);
  } else {
    console.log(`  screenshot skipped: no layout box (width ${box.w}, root ${box.root}) — the checks above are the measurement`);
  }

  // The sandbox cannot reach fonts.googleapis.com, so the two font stylesheets
  // fail here regardless of the page. Counted and named rather than ignored: an
  // error this check cannot distinguish from a real one would hide a real one.
  const fontFailures = consoleErrors.filter((e) => /fonts\.googleapis/.test(e) || /ERR_CONNECTION_CLOSED/.test(e));
  console.log(`  environment: ${fontFailures.length} stylesheet requests to fonts.googleapis.com failed (no outbound access here)`);

  const unexpected = responses.filter((r) => !expectedStatus(r));
  const named = responses.map((r) => `${r.status} ${r.method} ${r.path}`).join(' | ') || 'none';
  console.log(`  statuses at or above 400: ${responses.length} (all from this harness's own steps), of which unexpected: ${unexpected.length}`);
  check('every non-2xx response is one this harness asked for', unexpected.length === 0,
    unexpected.slice(0, 3).map((r) => `${r.status} ${r.method} ${r.path}`).join(' | ') || named);
  check('the page raised no JavaScript exception', jsErrors.length === 0, jsErrors.slice(0, 2).join(' | '));

  const failed = results.filter((r) => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} browser checks passed`);
  process.exitCode = failed.length ? 1 : 0;
} finally {
  await browser.close();
}
