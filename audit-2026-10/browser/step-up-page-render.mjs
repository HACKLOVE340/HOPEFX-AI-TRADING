/**
 * The step-up surface, driven against the running platform.
 *
 * F-84 was measured with a grep: no front-end file referenced the step-up routes
 * at all, so the biometric authorization could not be used from the platform. The
 * controls that answered it run against a mocked axios boundary — which proves the
 * page's behaviour but not that it *reaches* the backend. This check closes that
 * gap by driving the real application: sign in as the superadmin, open the page,
 * and use it the way an operator would — including a refused attempt, because a
 * refusal that is not *named* is the failure mode F-78 was about.
 *
 * What it asserts, in the order the page does:
 *   1. the policy loads from `GET /api/superadmin/step-up/status` — mode, matcher,
 *      matcher kind, factors — rendered from what the backend answered;
 *   2. the emulated matcher is labelled where the deployment enabled it;
 *   3. enrolment can be performed from the page, and the deployment records it as
 *      emulated (visible in its own response);
 *   4. a challenge is issued for a named operation and its binding is shown;
 *   5. frames can be captured and a verification submitted;
 *   6. a **refused** attempt renders every failed check by name, and the ledger the
 *      refusal wrote is readable from the page;
 *   7. a correct attempt mints a proof, labelled with its matcher kind;
 *   8. the spend card is honest about having nothing to spend it on;
 *   9. no console error and no sideways scroll at 1440.
 *
 * The deployment under test runs the EMULATED matcher (`HOPEFX_STEP_UP_EMULATED=1`),
 * so every proof it mints is emulated evidence, and the script says so in its
 * output rather than letting the numbers pass for a production biometric.
 *
 * Environment: `SUPERADMIN_TOTP_SECRET` (the account's enrolled TOTP secret) and
 * `BASE_URL` (default http://127.0.0.1:8000).
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { createHmac } from 'node:crypto';

const require = createRequire(import.meta.url);
const puppeteer = require('puppeteer-core');
const chromium = require('@sparticuz/chromium');

const BASE = process.env.BASE_URL ?? 'http://127.0.0.1:8000';

const envValue = (key) => {
  const line = readFileSync('/home/user/HOPEFX-AI-TRADING/.env', 'utf8')
    .split('\n')
    .find((l) => l.startsWith(`${key}=`));
  if (!line) throw new Error(`${key} not found in .env`);
  return line.slice(key.length + 1).replace(/^["']|["']$/g, '').trim();
};

/**
 * RFC 6238 TOTP, from the account's own secret.
 *
 * The superadmin's second factor was enrolled through the platform's own routes
 * (`POST /api/v1/auth/2fa/setup` → `/2fa/confirm`) before this check runs, because
 * the step-up flow re-proves that factor through the same service the login flow
 * uses — a stale or hand-typed code would make the verification refuse for a
 * reason that has nothing to do with the page. Fresh at every use, so neither the
 * login nor the verification depends on a window.
 */
function totp(secret, digits = 6, period = 30) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const char of secret.replace(/=+$/, '').toUpperCase()) {
    bits += alphabet.indexOf(char).toString(2).padStart(5, '0');
  }
  const key = Buffer.alloc(Math.floor(bits.length / 8));
  for (let i = 0; i < key.length; i += 1) key[i] = parseInt(bits.slice(i * 8, i * 8 + 8), 2);
  const counter = Math.floor(Date.now() / 1000 / period);
  const message = Buffer.alloc(8);
  message.writeBigUInt64BE(BigInt(counter));
  const digest = createHmac('sha1', key).update(message).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  const binary =
    ((digest[offset] & 0x7f) << 24) |
    ((digest[offset + 1] & 0xff) << 16) |
    ((digest[offset + 2] & 0xff) << 8) |
    (digest[offset + 3] & 0xff);
  return String(binary % 10 ** digits).padStart(digits, '0');
}

const TOTP_SECRET = process.env.SUPERADMIN_TOTP_SECRET ?? '';
if (!TOTP_SECRET) {
  throw new Error(
    'SUPERADMIN_TOTP_SECRET is required: the step-up routes need a 2FA-verified superadmin token, and the account factor is re-proved through the same service at login.',
  );
}

const results = [];
const check = (name, ok, detail = '') => {
  results.push({ name, ok: Boolean(ok) });
  console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ` — ${detail}` : ''}`);
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const browser = await puppeteer.launch({
  executablePath: await chromium.executablePath(),
  args: [
    ...chromium.args,
    '--no-sandbox',
    '--disable-dev-shm-usage',
    '--use-fake-ui-for-media-stream',
    '--use-fake-device-for-media-stream',
  ],
  headless: 'shell',
  env: { ...process.env, LD_LIBRARY_PATH: '/tmp/al2023/lib' },
});

try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 1200 });

  const consoleErrors = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text());
  });
  page.on('pageerror', (err) => consoleErrors.push(String(err)));

  /** Every step-up read/write the page made, with its status — the reachability claim. */
  const apiCalls = [];
  page.on('response', async (response) => {
    const url = response.url().replace(BASE, '');
    if (/\/superadmin\/(step-up|trading\/interventions)/.test(url)) {
      let body = '';
      try {
        body = (await response.text()).slice(0, 400);
      } catch {
        body = '';
      }
      apiCalls.push({ status: response.status(), method: response.request().method(), url, body });
    }
  });

  /**
   * Sets an input the way a person does — by event, not by assignment.
   *
   * Returns whether the field existed, and *does not throw*: a check that dies
   * mid-flow reports nothing about the checks it did not reach, and the whole
   * point of this script is to report.
   */
  const setByLabel = async (label, value) => {
    const found = await page.evaluate(
      ({ label, value }) => {
        const input = document.querySelector(`input[aria-label="${label}"]`);
        if (!input) return false;
        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
        setter.call(input, value);
        input.dispatchEvent(new Event('input', { bubbles: true }));
        return true;
      },
      { label, value },
    );
    await sleep(250);
    return found;
  };

  const clickByText = async (pattern) => {
    const verdict = await page.evaluate((p) => {
      const button = [...document.querySelectorAll('button')].find((b) => new RegExp(p).test(b.textContent || ''));
      if (!button) return 'missing';
      if (button.disabled) return 'disabled';
      button.click();
      return 'clicked';
    }, pattern);
    if (verdict === 'clicked') {
      await sleep(1500);
      return true;
    }
    return verdict;
  };

  const fact = async (label) =>
    page.evaluate((wanted) => {
      const node = [...document.querySelectorAll('div')].find(
        (d) => d.children.length === 2 && (d.children[0].textContent || '').trim() === wanted,
      );
      return node ? (node.children[1].textContent || '').trim().replace(/\s+/g, ' ').slice(0, 160) : null;
    }, label);

  const bodyText = () => page.evaluate(() => document.body.innerText);

  // ── Sign in ───────────────────────────────────────────────────────────────
  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle2' });
  await page.waitForSelector('input[autocomplete="username"]', { timeout: 20000 });
  await page.type('input[autocomplete="username"]', 'superadmin@hopefx.io');
  await page.type('input[autocomplete="current-password"]', envValue('BOOTSTRAP_SUPERADMIN_PASSWORD'));
  await page.click('button[type="submit"]');
  // The server signals 2FA is required and the page reveals the field; the code is
  // generated now, not at script start, so the window cannot expire first.
  try {
    await page.waitForSelector('input[autocomplete="one-time-code"]', { timeout: 8000 });
    await page.type('input[autocomplete="one-time-code"]', totp(TOTP_SECRET));
    await page.click('button[type="submit"]');
  } catch {
    console.log('  note: the login did not ask for a second factor');
  }
  // Wait for the SPA to finish the login hop — the in-memory token is set before
  // the router leaves /login, and a full page load before that re-bootstraps the
  // session and lands on the sign-in form instead of the page.
  await page.waitForFunction(() => !/\/login/.test(location.pathname), { timeout: 30000 });
  await sleep(1500);
  check('the superadmin session is established', true, await page.evaluate(() => location.pathname));

  // ── Open the page the way the app serves it ───────────────────────────────
  await page.goto(`${BASE}/step-up`, { waitUntil: 'networkidle2' });
  try {
    await page.waitForFunction(() => document.body.innerText.includes('Step-Up Authorization'), { timeout: 30000 });
  } catch (err) {
    const where = await page.evaluate(() => location.pathname);
    const head = (await page.evaluate(() => document.body.innerText)).replace(/\s+/g, ' ').slice(0, 200);
    throw new Error(`the step-up page did not render at ${where}: ${head}`);
  }
  await sleep(2000);

  const policyRead = apiCalls.find((c) => c.url.endsWith('/step-up/status'));
  check(
    'the page reads its policy from the backend and gets it',
    policyRead?.status === 200,
    policyRead ? `${policyRead.status} ${policyRead.url}` : 'no /step-up/status call observed',
  );
  check(
    'no superadmin read on this page is refused',
    apiCalls.every((c) => c.status < 400),
    apiCalls.filter((c) => c.status >= 400).map((c) => `${c.status} ${c.url}`).join(' | ') || 'all 2xx',
  );

  const text = await bodyText();
  const mode = await fact('Mode');
  check('the policy card is rendered from that answer', Boolean(mode) && /either|off|enforce/.test(mode), `MODE = ${mode}`);
  check(
    'the page states whether a proof is mintable, or why not',
    /A proof can be minted/.test(text) || /A proof would be refused right now/.test(text),
  );
  check(
    'the matcher and its kind are shown',
    /emulated-cosine@1/.test(text) && /EMULATED/.test(text),
    (await fact('Matcher')) ?? 'matcher not rendered',
  );
  check(
    'the emulated matcher is labelled as emulated evidence where the deployment enabled it',
    /emulated matcher — a proof minted here is emulated evidence/.test(text),
  );

  // ── Enrol ─────────────────────────────────────────────────────────────────
  const enrolClick = await clickByText('Re-enrol from camera|Enrol from camera');
  await sleep(2000);
  const afterEnrol = await bodyText();
  const enrolCall = apiCalls.find((c) => c.url.endsWith('/step-up/enrol'));
  check(
    'enrolment runs from the page, and the deployment records it as emulated',
    Boolean(enrolCall) && enrolCall.status === 200 && /"kind":"emulated"/.test(enrolCall.body),
    enrolCall
      ? `${enrolCall.status} ${enrolCall.body.slice(0, 120)}`
      : `no enrol call observed (button: ${enrolClick})`,
  );
  check(
    'the enrolment result is shown, and the policy now reports a reference',
    /reference stored/.test(afterEnrol) && /yes/.test((await fact('Reference enrolled')) ?? ''),
    `Reference enrolled = ${await fact('Reference enrolled')}`,
  );

  // ── A challenge bound to a named operation ────────────────────────────────
  await setByLabel('operation parameters (JSON object)', '{"account_id":"acct_review","position_id":"pos_review","size":0.25}');
  await setByLabel('scope (account), optional', 'acct_review');
  const asked = await clickByText('Request a challenge');
  const challengeCall = apiCalls.find((c) => c.url.endsWith('/step-up/challenge'));
  check(
    'a challenge is asked for, bound to the operation',
    asked === true && challengeCall?.status === 200,
    challengeCall ? `${challengeCall.status}` : `button: ${asked}`,
  );
  const challengeId = await fact('Challenge');
  const nonce = await fact('Nonce (returned once)');
  check('the challenge id, nonce and binding are rendered', Boolean(challengeId) && Boolean(nonce), `challenge ${challengeId} · nonce ${nonce}`);

  // ── Frames ────────────────────────────────────────────────────────────────
  const captured = await clickByText('Capture \\d+ frames?');
  await sleep(1200);
  const captureText = await bodyText();
  check('frames are captured on the page', captured === true && /\d+ frame\(s\) captured/.test(captureText), captureText.match(/\d+ frame\(s\) captured[^\n]*/)?.[0]);

  // ── A refused attempt, named check by check ───────────────────────────────
  const wrongCodeField = await setByLabel('second factor code', '000000');
  check(
    'the answer card exists — the challenge left the page able to answer it',
    wrongCodeField === true,
    wrongCodeField ? '' : 'no second-factor field: the page is not rendering the answer card',
  );
  await clickByText('Verify and mint the proof');
  await sleep(1500);
  const refusedText = await bodyText();
  const refusalHeader = refusedText.match(/Refused —[^\n]*/)?.[0] ?? 'no refusal rendered';
  check(
    'a wrong second factor is refused, and the refusal does not claim zero checks failed',
    /Refused —/.test(refusedText) && !/0 check\(s\) failed/.test(refusedText),
    refusalHeader,
  );
  check(
    'the refusal names what failed',
    /second_factor|totp|invalid_code|no_totp/.test(refusedText),
    [...(await page.evaluate(() =>
      [...document.querySelectorAll('code')].map((c) => c.textContent || '').filter((t) => /^[a-z_]{6,}$/.test(t)),
    ))].slice(0, 6).join(', '),
  );
  const attempts = await fact('Attempts recorded');
  check('the ledger the refusal wrote is readable from the page', Number(attempts) >= 1, `attempts recorded = ${attempts}`);

  // ── A correct attempt ─────────────────────────────────────────────────────
  // A fresh challenge clears the frames the refused attempt captured, so the
  // sequence is: ask, capture, *wait for the minimum to be met*, then answer.
  // Verifying without that wait leaves the answer button disabled and proves
  // nothing about the route.
  await clickByText('Request a challenge');
  await sleep(1200);
  const secondCapture = await clickByText('Capture \\d+ frames?');
  for (let waited = 0; waited < 12; waited += 1) {
    if (/minimum met/.test(await bodyText())) break;
    await sleep(500);
  }
  check(
    'a second challenge can be captured for',
    secondCapture === true && /minimum met/.test(await bodyText()),
    `capture button: ${secondCapture}`,
  );
  await setByLabel('second factor code', totp(TOTP_SECRET));
  const verified = await clickByText('Verify and mint the proof');
  await sleep(2000);
  check(
    'the answer is submitted',
    verified === true,
    verified === true ? '' : `the verify button was ${verified}`,
  );
  const endText = await bodyText();
  const minted = /The proof: single-use/.test(endText);
  const proofRef = await fact('Proof reference');
  const proofMatcher = await fact('Matcher');
  check(
    'a correct attempt mints a proof, labelled with the matcher that produced it',
    minted && Boolean(proofRef) && /emulated/.test(proofMatcher ?? ''),
    minted ? `proof ${proofRef} · matcher ${proofMatcher}` : endText.match(/Refused —[^\n]*/)?.[0] ?? 'no proof and no refusal',
  );

  // ── Spending it ───────────────────────────────────────────────────────────
  const pending = await fact('Pending');
  const spendText = await bodyText();
  check(
    'the spend card reports the queue honestly',
    pending !== null && (/No intervention is waiting for a decision/.test(spendText) ? pending === '0' : Number(pending) > 0),
    `pending = ${pending}`,
  );

  // ── Layout ────────────────────────────────────────────────────────────────
  const layout = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  check('no sideways scroll at 1440', layout.scrollWidth <= layout.clientWidth + 1, `scrollWidth ${layout.scrollWidth} vs ${layout.clientWidth}`);

  await page.screenshot({ path: '/tmp/step-up-page-1440.png', fullPage: true });
  console.log('  screenshot: /tmp/step-up-page-1440.png');

  console.log('  step-up traffic:');
  for (const call of apiCalls) console.log(`    ${call.status} ${call.method} ${call.url}`);

  // Expected, and named rather than waved through:
  //  * the font host is unreachable from this sandbox;
  //  * the login route answers 401 once, by design, to ask for the second factor;
  //  * the deliberately wrong code above is answered 403 — that refusal is the check.
  const expected = [
    /fonts\.googleapis/,
    /ERR_CONNECTION_CLOSED/,
    /401 \(Unauthorized\)/,
    /403 \(Forbidden\)/,
  ];
  const fontFailures = consoleErrors.filter((e) => /fonts\.googleapis/.test(e) || /ERR_CONNECTION_CLOSED/.test(e));
  const otherErrors = consoleErrors.filter((e) => !expected.some((pattern) => pattern.test(e)));
  console.log(`  environment: ${fontFailures.length} request(s) failed on the unreachable font host (no outbound access here)`);
  console.log(
    `  expected console errors not counted: ${consoleErrors.length - otherErrors.length} ` +
      '(font host, the login route\u2019s 2FA prompt, this run\u2019s deliberate refusal)',
  );
  check('no console errors beyond the ones this environment and this run expect', otherErrors.length === 0, otherErrors.slice(0, 2).join(' | '));

  const failed = results.filter((r) => !r.ok);
  const evidencePath = process.env.STEP_UP_EVIDENCE ?? '';
  if (evidencePath) {
    // The artifact, so the finding can point at a run instead of describing one.
    // `checked_at` and the deployment's own policy answer are in it because a
    // browser result without them is not reproducible.
    writeFileSync(
      evidencePath,
      `${JSON.stringify(
        {
          verdict: failed.length === 0 ? 'PASS' : 'FAIL',
          checked_at: new Date().toISOString(),
          base_url: BASE,
          runs_against: 'a live uvicorn process serving the built SPA with HOPEFX_STEP_UP_EMULATED=1 (the emulated matcher is labelled everywhere it appears)',
          checks: results,
          checks_passed: results.length - failed.length,
          checks_total: results.length,
          proof_minted_in_this_run: minted,
          api_calls: apiCalls.map((c) => ({ status: c.status, method: c.method, url: c.url })),
          labelled: 'emulated — the deployment under test runs the emulated matcher; every proof in this run is emulated evidence',
        },
        null,
        2,
      )}\n`,
    );
    console.log(`  evidence: ${evidencePath}`);
  }
  console.log(`\n${results.length - failed.length}/${results.length} step-up checks passed`);
  console.log(`measured: a proof was ${minted ? 'MINTED' : 'NOT minted'} in this run`);
  console.log(
    'labelled: the deployment under test runs the EMULATED matcher (HOPEFX_STEP_UP_EMULATED=1) — every proof in this run is emulated evidence, not a production biometric verification.',
  );
  process.exitCode = failed.length ? 1 : 0;
} finally {
  await browser.close();
}
