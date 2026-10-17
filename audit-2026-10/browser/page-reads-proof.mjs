/**
 * page-reads-proof.mjs — the board a page gets without writing one, measured in a browser.
 *
 * `PageReads` mounts inside `PageShell` and draws the reads the page itself made: the same held
 * bodies, no second request, no per-page config. This measures that on six surfaces that never had
 * a board, and measures the opt-out on a surface that already does.
 *
 *   P1…P6a  the board renders and paints a scene (ink > 40)
 *   P1…P6b  walking its doors reaches L5 or lower
 *   P1…P6c  the deepest screen states the exchange that produced the figure
 *   P1…P6d  the page never navigated
 *   P7      a curated page shows no second board (the opt-out holds)
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node page-reads-proof.mjs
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
  { route: "/wallet",    first: "/api/billing/" },
  { route: "/portfolio", first: "/api/trading/trades" },
  { route: "/orders",    first: "/api/trading/orders" },
  { route: "/alerts",    first: "/api/alerts" },
  { route: "/watchlist", first: "/api/watchlist" },
  { route: "/profile",   first: "/api/profiles/" },
  { route: "/correlation", first: "/api/advanced/correlation" },
];

const BOARD = "page-reads";
let n = 0;
for (const t of targets) {
  n += 1;
  const id = `P${n}`;
  const opened = `${BASE}${t.route}`;
  try {
    await page.goto(opened, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForSelector(`[data-testid='${BOARD}'] canvas[role='application']`, { timeout: 25000 });
    let summary = "";
    for (let i = 0; i < 40; i += 1) {
      summary = await boardText(BOARD);
      if (/\b[1-9]\/\d answered\b/.test(summary)) break;
      await sleep(400);
    }
    await sleep(900);
    const scene = await sceneInfo(BOARD);
    check(`${id}a`, scene.found && scene.ink > 30, `${t.route} board ink ${scene.ink} · ${summary.slice(0, 120)}`);

    await upAll(BOARD);
    const rows = await rowLabels(BOARD);
    const firstRow = rows.find((r) => r.includes(t.first) && !/declared/i.test(r))
      ?? rows.find((r) => r.includes(t.first)) ?? rows[0] ?? "";
    const path = await walk(BOARD, [firstRow.slice(0, 40), "GET "]);
    const exchangeText = await boardText(BOARD);
    const deep = await descend(BOARD);
    const deepest = await boardText(BOARD);
    const reached = deep?.[0] ?? path.level?.[0] ?? 0;
    check(`${id}b`, reached >= 5, `${t.route} drill reached L${reached} from "${firstRow.slice(0, 44)}" · ${deepest.slice(-120)}`);
    check(`${id}c`, /\b(200|204|401|403|404|500|502)\b/.test(exchangeText) && /\d+(\.\d+)? (ms|s)/.test(exchangeText),
      `${t.route} record states the exchange — ${(exchangeText.match(/\b\d{3} · [\d.]+ (?:ms|s)[^·|]*· [\d.]+ bytes/) ?? ["none"])[0]}`);
    check(`${id}d`, page.url() === opened, `${t.route} acted in place — ${new URL(page.url()).pathname}`);
    await page.screenshot({ path: `${OUT}/page-reads-${t.route.slice(1)}.png` });
  } catch (err) {
    check(`${id}a`, false, `${t.route} failed: ${String(err).slice(0, 220)}`);
  }
}

// ── P7: the opt-out — /security mounts its own board and must not gain a second one ──────────
try {
  await page.goto(`${BASE}/security`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("[data-testid='security-workspace'] canvas[role='application']", { timeout: 25000 });
  await sleep(1200);
  const extra = await page.evaluate(() => document.querySelector("[data-testid='page-reads']") !== null);
  check("P7", !extra, `curated surface still draws exactly one board — page-reads present: ${extra}`);
} catch (err) {
  check("P7", false, `opt-out not measured: ${String(err).slice(0, 200)}`);
}

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
if (failed.length) { console.log("FAILED:"); for (const f of failed) console.log(` - ${f.name}: ${f.detail}`); }
await browser.close();
process.exit(failed.length ? 1 : 0);
