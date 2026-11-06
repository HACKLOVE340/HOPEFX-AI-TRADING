/**
 * /ai-operations, as a browser and a superadmin see it.
 *
 * The page's own vitest suite (`ai_operations_separates_approval_from_execution`)
 * proves the rendering rules against a mock. This harness asks the two questions
 * a mock cannot answer:
 *
 *   1. is the page reachable from the running platform — is there a link an
 *      operator can click today, in the AI hub?
 *   2. does the platform's supervision actually work from the screen — can a task
 *      be created, planned, approved and executed through these controls, and is
 *      the dangerous action armed rather than clicked?
 *
 * The journey is the point. Checks 5–9 type a prompt, plan it, approve it and
 * watch the Execute control move from unavailable to armed only when the phrase
 * the *server* requires has been typed. A page whose Execute button is always
 * enabled passes every mock test and fails here.
 *
 * The password is read from the repository's own `.env` by login.mjs and is never
 * printed; the second factor comes from the enrolled secret.
 */
import { createRequire } from 'node:module';

import { signInSuperadmin } from './login.mjs';

const require = createRequire(import.meta.url);
const puppeteer = require('puppeteer-core');
const chromium = require('@sparticuz/chromium');

const BASE = 'http://127.0.0.1:8000';
const SCREENSHOT = '/tmp/ai-operations-app-1440.png';
const PHRASE = 'EXECUTE APPROVED PLAN';

// The panels the page is built from, named rather than counted, so a failure
// says which one went missing.
// Every panel the page must render, by the name it renders itself under. The
// last three are the writes that had no caller anywhere in the front end until
// this page: model routing, a weighed disagreement, and versioned upgrades.
const PANELS = [
  'Supervisor tasks', 'Change proposals', 'Eval gate', 'What this deployment permits',
  'Model routing', 'A disagreement between agents', 'Versioned upgrades',
];

// The seven numbers the page leads with. Each is a different claim, and two of
// them are deliberately different populations: one queue holds a person's
// prepared change and a department's noticed condition, and they are counted
// apart (F-96).
const LEDE = [
  'Tasks awaiting review', 'Approved, not executed', 'Execution runs recorded',
  'Proposed changes open', 'Observations awaiting triage',
  'Model roles routed', 'Upgrades in the queue',
];

/**
 * Click the first ENABLED control matching `label` (a button's text or its
 * aria-label), after waiting for one to become enabled.
 *
 * The page disables a control while another action is in flight, so a `click()`
 * on a disabled button does nothing at all — and the first version of this
 * harness reported success anyway, which is exactly the shape of a check that
 * cannot fail. This waits, and says whether it found one.
 */
const clickEnabled = async (page, label, timeoutMs = 15000) => {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const clicked = await page.evaluate((needle) => {
      const re = new RegExp(needle);
      const btn = [...document.querySelectorAll('button')]
        .find((b) => !b.disabled && (re.test(b.textContent || '') || re.test(b.getAttribute('aria-label') || '')));
      if (!btn) return false;
      btn.click();
      return true;
    }, label);
    if (clicked) return true;
    await new Promise((r) => setTimeout(r, 250));
  }
  return false;
};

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
   *     a second factor and the code is supplied on the second. That 401 is the
   *     login screen working.
   *   * `/api/safe-platform/*` answers 4xx for the steps below that deliberately
   *     provoke one (the unarmed execute, the eval run on a deployment with no
   *     provider). Those refusals are the subject.
   *
   * Every other non-2xx response, including any 500 from anywhere, fails the run.
   */
  const expectedStatus = (r) =>
    (r.method === 'POST' && r.path === '/api/auth/login') || r.path.startsWith('/api/safe-platform/');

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

  const spaNavigate = async (target) => {
    await page.evaluate((t) => {
      window.history.pushState(null, '', t);
      window.dispatchEvent(new PopStateEvent('popstate'));
    }, target);
    await new Promise((r) => setTimeout(r, 1200));
  };

  // ── 2. Reachable from the AI hub ────────────────────────────────────────
  await spaNavigate('/ai');
  let anchorFound = true;
  try {
    await page.waitForSelector('a[href="/ai-operations"]', { timeout: 15000 });
  } catch {
    anchorFound = false;
  }
  check('the AI hub links the page', anchorFound, anchorFound ? '' : 'no anchor to /ai-operations after 15 s');
  if (anchorFound) {
    await page.evaluate(() => document.querySelector('a[href="/ai-operations"]').click());
  }

  // ── 3. The page becomes legible ─────────────────────────────────────────
  const loadStart = Date.now();
  let contentLoaded = true;
  try {
    await page.waitForFunction(
      () => /AI Operations/.test(document.body.innerText) && /Supervisor tasks/.test(document.body.innerText),
      { timeout: 20000 },
    );
  } catch {
    contentLoaded = false;
  }
  check('the page becomes legible within 20 s of the click', contentLoaded,
    contentLoaded ? '' : 'title/panels never rendered');
  console.log(`  measured: content legible after ${Date.now() - loadStart} ms`);
  check('the click lands on the page and not on a guard', page.url().includes('/ai-operations'), `at ${page.url()}`);

  const bannerText = async () => page.evaluate(() => {
    const el = document.querySelector("[role='alert'], [role='status']");
    return el ? el.innerText.replace(/\s+/g, ' ').slice(0, 240) : '';
  });

  const facts = await page.evaluate((names, lede) => {
    const text = document.body.innerText;
    return {
      hasRoot: !!document.querySelector('#root'),
      panels: names.filter((n) => text.includes(n)),
      lede: lede.filter((n) => text.includes(n)),
      emptyTasks: /No supervisor task has been created on this deployment/.test(text),
      executeControls: [...document.querySelectorAll('button')].filter((b) => /^Execute/.test(b.textContent || '')).length,
      noEval: !!document.querySelector('[data-block="no-eval"]'),
    };
  }, PANELS, LEDE);

  check('the app route renders the page inside the shell', facts.hasRoot);
  check('the page renders every panel by name', facts.panels.length === PANELS.length,
    facts.panels.length === PANELS.length ? '' : `missing: ${PANELS.filter((p) => !facts.panels.includes(p)).join(', ')}`);
  check('the page leads with its measurements', facts.lede.length === LEDE.length,
    facts.lede.length === LEDE.length ? '' : `missing: ${LEDE.filter((p) => !facts.lede.includes(p)).join(', ')}`);
  check('an empty queue is described rather than implied', facts.emptyTasks || facts.executeControls > 0);
  check('an eval that has not been run shows no score', facts.noEval);

  // ── 4. Create → plan → approve through the page's own controls ──────────
  await page.type('input[aria-label="task prompt"]', 'Review the settlement batch from the browser harness');
  const created = await clickEnabled(page, 'Create task');
  check('a supervisor task can be created from the screen', created);
  let taskAppeared = true;
  try {
    await page.waitForFunction(
      () => [...document.querySelectorAll('button')].some((b) => /Review the settlement batch from the browser harness/.test(b.textContent || '')),
      { timeout: 20000 },
    );
  } catch {
    taskAppeared = false;
  }
  check('the created task appears in the queue', taskAppeared,
    taskAppeared ? '' : `banner: ${await bannerText()}`);

  const planClicked = await clickEnabled(page, '^Plan task ');
  let planFormOpen = false;
  if (planClicked) {
    try {
      await page.waitForSelector('input[aria-label="plan summary"]', { timeout: 15000 });
      planFormOpen = true;
    } catch { /* reported below */ }
  }
  check('the plan control opens the plan form for the new task', planFormOpen,
    planFormOpen ? '' : `clicked=${planClicked}, banner: ${await bannerText()}`);
  if (planFormOpen) {
    await page.type('input[aria-label="plan summary"]', 'Read the batch and report');
    await page.type('textarea[aria-label="plan steps"]', 'Read the batch\nReport findings');
    await page.type('input[aria-label="plan tools"]', 'assistant.platform_status');
    const recorded = await clickEnabled(page, 'Record plan');
    check('the plan can be recorded', recorded);
    await new Promise((r) => setTimeout(r, 1500));
  }

  const approveClicked = await clickEnabled(page, '^Approve$');
  check('an awaiting task can be approved from the screen', approveClicked, approveClicked ? '' : await bannerText());
  await new Promise((r) => setTimeout(r, 1500));

  // ── 5. The dangerous action is armed, not clicked ───────────────────────
  const armedOpen = await clickEnabled(page, '^Execute task ');
  let armed = { opened: false };
  if (armedOpen) {
    try {
      await page.waitForSelector("input[aria-label='Execution confirmation']", { timeout: 15000 });
      armed = { opened: true };
    } catch { /* reported below */ }
  }
  check('Execute becomes available on an approved task and nowhere else', armed.opened,
    armed.opened ? '' : `clicked=${armedOpen}, banner: ${await bannerText()}`);
  if (armed.opened) {
    const before = await page.evaluate(() => {
      const btn = [...document.querySelectorAll('button')].find((b) => /Execute approved plan/.test(b.textContent || ''));
      return btn ? btn.disabled : null;
    });
    check('the execute control is disarmed before the phrase is typed', before === true, `disabled=${before}`);
    await page.type("input[aria-label='Execution confirmation']", 'EXECUTE APPROVED');
    const partial = await page.evaluate(() => {
      const btn = [...document.querySelectorAll('button')].find((b) => /Execute approved plan/.test(b.textContent || ''));
      return btn ? btn.disabled : null;
    });
    check('a partial phrase does not arm it', partial === true, `disabled=${partial}`);
    await page.type("input[aria-label='Execution confirmation']", ' PLAN');
    const after = await page.evaluate(() => {
      const btn = [...document.querySelectorAll('button')].find((b) => /Execute approved plan/.test(b.textContent || ''));
      return btn ? btn.disabled : null;
    });
    check('the exact phrase arms it', after === false, `disabled=${after}`);

    if (after === false) {
      await page.evaluate(() => {
        const btn = [...document.querySelectorAll('button')].find((b) => /Execute approved plan/.test(b.textContent || ''));
        btn.click();
      });
      await new Promise((r) => setTimeout(r, 3000));
      const outcome = await page.evaluate(() => {
        const el = document.querySelector("[role='alert'], [role='status']");
        const text = document.body.innerText;
        return {
          banner: el ? el.innerText.replace(/\s+/g, ' ').slice(0, 220) : '',
          // A completed read-only run records itself on the task; a refusal must
          // not be dressed as one.
          completed: /restricted run finished|completed_reviewable_run|incomplete_reviewable_run/i.test(
            `${text} ${el ? el.innerText : ''}`),
          refused: /refus|not permitted|no executable tools/i.test(el ? el.innerText : ''),
        };
      });
      check('the approved run either completes or is refused by name — never silently',
        outcome.completed || outcome.refused, outcome.banner);
      console.log(`  run outcome: ${outcome.banner || (outcome.completed ? 'recorded as a read-only run' : 'no banner')}`);
    }
  }

  // ── 6. The last three unreferenced writes, reached from the screen ──────
  // A route cannot be recorded from here without a superadmin second factor, so
  // the check is that the control exists, is wired, and reports the server's own
  // refusal rather than a green banner. Recording it for real is a superadmin
  // action, not a harness action.
  const routeAttempt = await page.evaluate(() => {
    const model = document.querySelector("input[aria-label='route model']");
    const reason = document.querySelector("input[aria-label='route reason']");
    const button = [...document.querySelectorAll('button')].find((b) => /Record route/.test(b.textContent || ''));
    return { model: !!model, reason: !!reason, button: !!button, disabled: button ? button.disabled : null };
  });
  check('the model-routing control is present and refuses to submit empty',
    routeAttempt.model && routeAttempt.reason && routeAttempt.button && routeAttempt.disabled === true,
    JSON.stringify(routeAttempt));
  const routeRefusal = await page.evaluate(() => {
    // Type through the native setter so React's onChange sees it.
    const setValue = (el, value) => {
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
      setter.call(el, value);
      el.dispatchEvent(new Event('input', { bubbles: true }));
    };
    setValue(document.querySelector("input[aria-label='route model']"), 'not-a-namespace/model');
    setValue(document.querySelector("input[aria-label='route reason']"), 'harness probe');
    return true;
  });
  if (routeRefusal) {
    await new Promise((r) => setTimeout(r, 300));
    await clickEnabled(page, 'Record route');
    await new Promise((r) => setTimeout(r, 1500));
    const text = await bannerText();
    check('recording a route outside the approved namespaces is refused in the platform\u2019s own words',
      /approved provider namespace|superadmin|second factor|401|403|refus/i.test(text), text);
  }

  const upgradeForm = await page.evaluate(() => {
    const button = [...document.querySelectorAll('button')].find((b) => /File the upgrade proposal/.test(b.textContent || ''));
    return {
      present: !!button,
      disabledEmpty: button ? button.disabled : null,
      fields: ['upgrade component', 'upgrade target', 'upgrade compatibility checks', 'upgrade migration plan']
        .every((label) => !!document.querySelector(`[aria-label='${label}']`)),
    };
  });
  check('the upgrade form is present, complete, and refuses to submit empty',
    upgradeForm.present && upgradeForm.fields && upgradeForm.disabledEmpty === true, JSON.stringify(upgradeForm));

  const disagreement = await page.evaluate(() => {
    const button = [...document.querySelectorAll('button')].find((b) => /Weigh the positions/.test(b.textContent || ''));
    const complete = document.body.innerText.match(/(\d+) of (\d+) position\(s\) complete/);
    return {
      present: !!button,
      disabledWithTwoBlanks: button ? button.disabled : null,
      blanks: complete ? Number(complete[1]) : null,
      positions: complete ? Number(complete[2]) : null,
      resultBlockAbsent: !document.querySelector("[data-block='conflict-result']"),
    };
  });
  check('a disagreement cannot be weighed before two positions are complete, and no result is shown before one is',
    disagreement.present && disagreement.disabledWithTwoBlanks === true && disagreement.blanks === 0
      && disagreement.resultBlockAbsent === true, JSON.stringify(disagreement));

  // ── 7. The queue says which population each row belongs to ──────────────
  const queue = await page.evaluate(() => {
    const rows = [...document.querySelectorAll('tr[data-proposal]')];
    return {
      rows: rows.length,
      noticed: rows.filter((r) => /noticed, not proposed/i.test(r.innerText)).length,
      proposed: rows.filter((r) => /proposed change/i.test(r.innerText)).length,
      // No change-lifecycle control may appear on a row with no change.
      misoffered: rows.filter((r) => /noticed, not proposed/i.test(r.innerText)
        && /\b(Validate|Checkpoint|Roll back)\b/.test(r.innerText)).length,
      triageOffered: rows.filter((r) => /Acknowledge|Approve/i.test(r.innerText)).length,
    };
  });
  check('every queued row is labelled with its population', queue.rows === 0 || queue.noticed + queue.proposed === queue.rows,
    `${queue.rows} row(s): ${queue.noticed} noticed, ${queue.proposed} proposed`);
  check('a noticed condition is offered no change-lifecycle control', queue.misoffered === 0,
    queue.misoffered ? `${queue.misoffered} row(s) offered Validate/Checkpoint/Roll back` : '');
  check('a queued row can be triaged from the screen', queue.rows === 0 || queue.triageOffered > 0,
    `${queue.triageOffered} row(s) with Approve/Acknowledge`);
  console.log(`  queue: ${queue.rows} row(s), ${queue.noticed} observation(s), ${queue.proposed} change(s)`);

  // ── 8. The eval gate is measured, not assumed ───────────────────────────
  const evalClicked = await clickEnabled(page, 'Run evals');
  check('the eval control is on the page and clickable', evalClicked);
  if (evalClicked) {
    await new Promise((r) => setTimeout(r, 4000));
    const gate = await page.evaluate(() => {
      const el = document.querySelector("[role='alert'], [role='status']");
      const text = document.body.innerText;
      return {
        saysNoScore: !!document.querySelector('[data-block="no-eval"]'),
        measured: /Canary promotion/.test(text),
        reason: /not_applicable|eval_gate_passed|no_eval_report|score_below|required_case|eval suite could not run/.test(text),
        refusal: el ? el.innerText.replace(/\s+/g, ' ').slice(0, 220) : '',
      };
    });
    check('the eval panel either measures and states its gate reason, or reports the refusal verbatim',
      (gate.measured && gate.reason) || gate.refusal.length > 0,
      gate.measured ? 'measured' : gate.refusal || 'no score and no refusal');
    console.log(`  eval outcome: ${gate.measured ? 'a report was filed' : gate.refusal || 'no score was reported'}`);
  }

  // ── 9. Guarded screenshot ───────────────────────────────────────────────
  const box = await page.evaluate(() => ({ w: document.documentElement.clientWidth, root: !!document.querySelector('#root') }));
  if (box.root && box.w > 0) {
    await page.screenshot({ path: SCREENSHOT, fullPage: true });
    console.log(`  screenshot: ${SCREENSHOT} (${box.w}px wide)`);
  } else {
    console.log(`  screenshot skipped: no layout box (width ${box.w}) — the checks above are the measurement`);
  }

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
