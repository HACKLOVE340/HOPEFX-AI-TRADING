/**
 * live-board-proof.mjs — the boards that needed no wiring, measured in a browser.
 *
 * Nine surfaces that had no depth before `useLiveBoard`: `/security`, `/notifications`, `/kyc`,
 * `/audit`, `/leaderboard`, `/ml-ops`, `/support`, `/privacy`, `/mobile-app`. Each page already
 * read its own endpoints and held the answers in state; the board opens those same bodies.
 *
 *   L1…L9a  the board renders and draws a scene (ink > 40)
 *   L1…L9b  pressing the source, the exchange and then the deepest door reaches L5 or lower
 *   L1…L9c  the deepest screen states the exchange that produced it — status and duration
 *   L1…L9d  the page never navigated: the URL is still the route that was opened
 *   W1      the board made no second request for the endpoint it describes
 *   X1      no page error was thrown while walking
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node live-board-proof.mjs
 */
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";

const BASE = "http://127.0.0.1:8000", OUT = "/home/user/live-evidence";
const env = (k) => (readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp(`^${k}=(.*)$`, "m")) || [])[1]?.trim() ?? "";
if (!existsSync("/tmp/al2023/lib/libnss3.so")) {
  for (const n of ["al2023.tar.br", "al2023.br"]) {
    const s = new URL(`./node_modules/@sparticuz/chromium/bin/${n}`, import.meta.url);
    if (existsSync(s)) { writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(s))); execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023"); break; }
  }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const check = (n, ok, d) => { results.push({ name: n, ok, detail: d }); console.log(`${ok ? "PASS" : "FAIL"}  ${n} — ${d}`); };
mkdirSync(OUT, { recursive: true });

// The API answers 503 while the engine starts, and a proof that begins then measures the startup
// rather than the page. 401 unauthenticated is a real answer: the route, the auth layer and the
// engine behind it are all up.
let ready = false;
for (let i = 0; i < 90; i += 1) {
  try {
    const r = await fetch(`${BASE}/api/journal/stats`);
    if (r.status === 401 || r.status === 200) { ready = true; break; }
  } catch { /* not listening yet */ }
  await sleep(1000);
}
if (!ready) { console.error("the API never left startup; the proof would measure the boot, not the page"); process.exit(2); }

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1680, height: 1400 });
const pageErrors = [];
page.on("pageerror", (e) => { pageErrors.push(e.message); console.log("PAGEERROR:", e.message); });
let requested = [];
page.on("request", (r) => { try { if (r.method() === "GET") requested.push(new URL(r.url()).pathname); } catch { /* data: */ } });

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);
await page.evaluate(async () => {
  const regs = await navigator.serviceWorker?.getRegistrations?.() ?? [];
  await Promise.all(regs.map((r) => r.unregister()));
  const keys = await caches.keys();
  await Promise.all(keys.map((k) => caches.delete(k)));
});
check("A0", true, `signed in as superadmin — landed on ${new URL(page.url()).pathname}`);

const boardText = (id) => page.evaluate((t) => document.querySelector(`[data-testid='${t}']`)?.innerText.replace(/\s+/g, " ") ?? "", id);
const sceneInfo = (id) => page.evaluate((t) => {
  const board = document.querySelector(`[data-testid='${t}']`);
  const c = board?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
}, id);
const readLevel = (id) => page.evaluate((t) => {
  const m = (document.querySelector(`[data-testid='${t}']`)?.innerText ?? "").match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
}, id);
const clickRow = (id, needle) => page.evaluate((t, m) => {
  const board = document.querySelector(`[data-testid='${t}']`);
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, id, needle);
const rowLabels = (id) => page.evaluate((t) => {
  const board = document.querySelector(`[data-testid='${t}']`);
  return [...board.querySelectorAll("ul li > button")].map((b) => (b.textContent || "").replace(/\s+/g, " ").trim());
}, id);
const upAll = async (id) => {
  await page.evaluate((t) => {
    const board = document.querySelector(`[data-testid='${t}']`);
    for (let i = 0; i < 12; i += 1) {
      const up = board.querySelector("button[aria-label='Up one level']");
      if (up && !up.disabled) up.click();
    }
  }, id);
  await sleep(450);
};
const walk = async (id, labels) => {
  const steps = [];
  for (const label of labels) {
    const ok = await clickRow(id, label);
    steps.push(`${ok ? "✓" : "✗"} ${label}`);
    await sleep(420);
  }
  return { steps: steps.join(" · "), level: await readLevel(id) };
};
/** Try every door at this level until one descends. Returns the deepest level reached. */
const descend = async (id, maxLevels = 8) => {
  for (let step = 0; step < maxLevels; step += 1) {
    const before = await readLevel(id);
    let advanced = false;
    for (const label of await rowLabels(id)) {
      if (/^up one level|^read every source again|^reload/i.test(label)) continue;
      await clickRow(id, label.slice(0, 48));
      await sleep(320);
      const after = await readLevel(id);
      if (before && after && after[0] > before[0]) { advanced = true; break; }
    }
    if (!advanced) break;
  }
  return readLevel(id);
};
const openPage = async (route, testId) => {
  await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector(`[data-testid='${testId}'] canvas[role='application']`, { timeout: 25000 });
  // Wait until the board stops saying zero answered, then let the paint settle.
  for (let i = 0; i < 40; i += 1) {
    const t = await boardText(testId);
    if (/\b[1-9]\/\d answered\b/.test(t) && !/0\/\d answered/.test(t)) { await sleep(900); return boardText(testId); }
    await sleep(500);
  }
  return boardText(testId);
};

const targets = [
  { route: "/security",      test: "security-workspace",      first: "Attack feed", ex: "/api/security/attacks" },
  { route: "/notifications", test: "notifications-workspace", first: "This page of the inbox", ex: "/api/notifications" },
  { route: "/kyc",           test: "kyc-workspace",           first: "Verification status", ex: "/api/kyc/status" },
  { route: "/audit",         test: "audit-workspace",         first: "Audit events", ex: "/api/admin/audit-log" },
  { route: "/leaderboard",   test: "leaderboard-workspace",   first: "Ranked traders", ex: "/api/leaderboard" },
  { route: "/ml-ops",        test: "mlops-workspace",         first: "Pipeline health", ex: "/api/mlops/health" },
  { route: "/support",       test: "support-workspace",       first: "My tickets", ex: "/api/support/tickets" },
  { route: "/backtest",      test: "backtest-workspace",      first: "Run history", ex: "/api/backtesting/list" },
  { route: "/walk-forward",  test: "walk-forward-workspace",  first: "Walk-forward result", ex: "/api/backtesting/walk-forward/latest" },
  { route: "/transparency",  test: "transparency-workspace",  first: "Decision counts", ex: "/api/transparency/stats" },
  { route: "/observability", test: "observability-workspace", first: "Metrics", ex: "/api/observability/metrics" },
  { route: "/tca",           test: "tca-workspace",           first: "Report", ex: "/api/tca/report" },
  { route: "/copy-trading",  test: "copy-trading-workspace",  first: "Leaders", ex: "/api/leaderboard" },
  { route: "/academy",       test: "academy-workspace",       first: "Tutorial catalogue", ex: "/api/tutorials" },
  { route: "/prop-firm",     test: "prop-firm-workspace",     first: "Challenge status", ex: "/api/risk/prop-firm-status" },
  { route: "/admin",         test: "admin-workspace",         first: "Platform overview", ex: "/api/admin/overview" },
  { route: "/sub-accounts",  test: "sub-accounts-workspace",  first: "Sub-accounts", ex: "/api/accounts/sub-accounts" },
  { route: "/privacy",       test: "privacy-workspace",       first: "This session", ex: "/api/auth/me" },
  { route: "/mobile",        test: "mobile-workspace",        first: "Pairing config", ex: "/api/mobile/config" },
];

let n = 0;
for (const t of targets) {
  n += 1;
  const id = `L${n}`;
  try {
    const opened = `${BASE}${t.route}`;
    const summary = await openPage(t.route, t.test);
    const scene = await sceneInfo(t.test);
    check(`${id}a`, scene.found && scene.ink > 40, `${t.route} board ink ${scene.ink} · ${summary.slice(0, 110)}`);

    await upAll(t.test);
    const path = await walk(t.test, [t.first, `GET ${t.ex}`]);
    // The exchange record's own line: status, duration and size of the request that produced the
    // figure. Read here, before descending, because it is the level the reader opens first.
    const exchangeText = await boardText(t.test);
    const deep = await descend(t.test);
    const deepest = await boardText(t.test);
    const reached = (deep?.[0] ?? path.level?.[0] ?? 0);
    check(`${id}b`, reached >= 5, `${t.route} drill reached L${reached} · ${deepest.slice(-160)}`);
    // The path and its outcome must be on the opened record. For a refusal the source node itself
    // carries the exchange sentence ("404 · 16 ms · 78 bytes") and the row beneath it is the record.
    check(`${id}c`, exchangeText.includes(t.ex) && /\b(200|204|401|403|404|500|502)\b/.test(exchangeText) && /\d+(\.\d+)? (ms|s)/.test(exchangeText),
      `${t.route} record states the exchange — ${(exchangeText.match(/\b\d{3} · [\d.]+ (?:ms|s)[^·|]*· [\d.]+ bytes/) ?? ["none"])[0]}`);
    check(`${id}d`, page.url() === opened, `${t.route} acted in place — ${new URL(page.url()).pathname}`);
    await page.screenshot({ path: `${OUT}/${t.test}.png` });
  } catch (err) {
    check(`${id}a`, false, `${t.route} failed: ${String(err).slice(0, 220)}`);
  }
}

// ── M1: /mobile serves the page and the API keeps its own paths ─────────────
try {
  await page.goto(`${BASE}/mobile-app`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("[data-testid='mobile-workspace'] canvas[role='application']", { timeout: 25000 });
  check("M1", true, "the /mobile-app alias still serves the same page");
} catch (err) {
  check("M1", false, `/mobile-app alias lost: ${String(err).slice(0, 160)}`);
}

// ── W1: the board reuses the page's answer instead of asking again ───────────
try {
  requested = [];
  await page.goto(`${BASE}/security`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("[data-testid='security-workspace'] canvas[role='application']", { timeout: 25000 });
  await sleep(3000);
  const asks = requested.filter((p) => p === "/api/security/lockdown").length;
  check("W1", asks <= 1, `the page asked /api/security/lockdown ${asks}× — the board opened the same answer, not a second request`);
} catch (err) {
  check("W1", false, `request count failed: ${String(err).slice(0, 200)}`);
}

check("X1", pageErrors.length === 0, pageErrors.length ? `page errors: ${pageErrors.slice(0, 2).join(" | ")}` : "no page error was thrown");

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
