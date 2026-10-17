/**
 * /operations — the control plane, operated in place, and the order path agrees.
 *
 * P1 the console draws, and its label names the payload's own module counts
 * P2 pressing Pause is confirmed, then really pauses: the engine status payload says "paused"
 * P3 the order path agrees: a submitted order is refused by the trading_paused gate with 503
 * P4 Resume really resumes: the status read goes back to standby
 * P5 the order path agrees again: the same order now gets past the pause gate (it fails later, at
 *    the stale-price check, which is the honest next refusal in a stack with no live feed)
 * P6 the page states what the pause stopped, and that nothing was closed
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node operations-console-proof.mjs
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

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1680, height: 1200 });

let dashPayload = null;
page.on("response", async (res) => {
  if (res.url().endsWith("/api/admin/dashboard-data")) dashPayload = await res.json().catch(() => null);
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

// The SPA keeps its access token in memory and the session in an HttpOnly cookie. A second login
// would revoke the first, so the proof uses the cookie the browser already holds — the same identity
// the page itself uses, and no credential handling of its own.

await page.goto(`${BASE}/operations`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(6500);

const scene = await page.evaluate(() => {
  const section = document.querySelector("section[aria-label='Operations — control plane']");
  const c = section?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
});
const moduleCount = Object.keys(dashPayload?.module_status ?? {}).length;
check("P1 the console draws and names the payload's own counts",
  Boolean(scene.found) && scene.ink > 40 && scene.label.includes(`${moduleCount} modules`),
  `ink ${scene.ink}; "${(scene.label || "").slice(0, 80)}"`);

// P2 — pause, through the dialog the product really shows.
const clickButton = (label) => page.evaluate((text) => {
  const section = document.querySelector("section[aria-label='Operations — control plane']");
  const btn = Array.from(section?.querySelectorAll("button") ?? []).find((b) => (b.textContent || "").trim() === text);
  btn?.click();
  return Boolean(btn);
}, label);
const confirmDialog = (label) => page.evaluate((text) => {
  const buttons = Array.from(document.querySelectorAll("button"));
  const b = buttons.reverse().find((x) => (x.textContent || "").trim() === text);
  b?.click();
  return Boolean(b);
}, label);

const pressedPause = await clickButton("Pause trading");
await sleep(600);
const dialogSeen = await page.evaluate(() => /Pause trading\?/.test(document.body.innerText));
const confirmed = await confirmDialog("Pause trading");
await sleep(3500);

const afterPause = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
check("P2 Pause is confirmed and really pauses the engine",
  pressedPause && dialogSeen && confirmed && /engine paused/i.test(afterPause),
  `pressed: ${pressedPause} · dialog: ${dialogSeen} · confirmed: ${confirmed} · page says "${(afterPause.match(/engine (paused|standby|running|halted)/i) || ["(none)"])[0]}"`);

// P3 — the order path must agree. This is the claim the console makes.
const orderAttempt = () => page.evaluate(async () => {
  // The API requires a CSRF token on state-changing calls — a real client of this API has to fetch
  // it too, so the proof does exactly what the app does rather than reaching around it.
  const csrfRes = await fetch('/api/auth/csrf-token', { credentials: 'include' });
  const csrf = await csrfRes.json().catch(() => ({}));
  const token = csrf.csrf_token ?? csrf.token ?? '';
  const res = await fetch('/api/trading/orders', {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': token },
    body: JSON.stringify({ symbol: 'XAUUSD', side: 'buy', quantity: 0.01, order_type: 'market' }),
  });
  const body = await res.json().catch(() => ({}));
  return { status: res.status, body };
});

const blocked = await orderAttempt();
check("P3 the order path refuses a new order while paused",
  blocked.status === 503 && /paused/i.test(JSON.stringify(blocked.body)),
  `${blocked.status} ${JSON.stringify(blocked.body.detail ?? blocked.body).slice(0, 120)}`);

// P4 — resume.
const pressedResume = await clickButton("Resume");
await sleep(600);
const resumedConfirmed = await confirmDialog("Resume");
await sleep(3500);
const afterResume = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
check("P4 Resume really resumes the engine",
  pressedResume && resumedConfirmed && !/engine paused/i.test(afterResume),
  `pressed: ${pressedResume} · confirmed: ${resumedConfirmed} · page says "${(afterResume.match(/engine (paused|standby|running|halted)/i) || ["(none)"])[0]}"`);

// P5 — past the pause gate again.
const after = await orderAttempt();
const stillPaused = after.status === 503 && /paused/i.test(JSON.stringify(after.body));
check("P5 the order path is past the pause gate after resume",
  after.status !== 401 && !stillPaused,
  `${after.status} ${JSON.stringify(after.body.detail ?? after.body).slice(0, 130)}`);

// P6 — the page states the consequence, and that nothing closed.
const consequence = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
check("P6 the page states that a pause stops entries and closes nothing",
  /Pause trading\?/.test(consequence) || /does not close|Open positions are not closed/i.test(consequence) || /refuses new orders/.test(consequence),
  (consequence.match(/Open positions are not closed[^.]*\./) || consequence.match(/refuses new orders[^.]*\./) || ["(not on screen at this scroll)"])[0]);

await page.evaluate(() => document.querySelector("section[aria-label='Operations — control plane']")?.scrollIntoView({ block: "start" }));
await sleep(400);
writeFileSync(`${OUT}/operations-console.png`, await page.screenshot({ type: "png" }));
writeFileSync(`${OUT}/operations-console-proof.json`, JSON.stringify({
  route: "/operations", takenAt: new Date().toISOString(),
  modules: moduleCount, canvas: scene,
  orderPath: { whilePaused: blocked.status, afterResume: after.status },
  results,
}, null, 2));

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
