/**
 * `/correlation` — the empty matrix, drawn honestly.
 *
 *   K1 the board names the window, the five symbols without history and the unavailable COT report
 *   K2 Universe → EUR_USD → as recorded → in_symbols_missing_data reaches the payload at L5, on page
 *   K3 the request record carries the server’s note at depth four
 *   K4 a window action re-reads the endpoint in place, and the board agrees with the new payload
 *   K5 the COT card refuses to print the unavailable report’s zeros as positions
 *   K6 the URL never leaves /correlation
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node correlation-workspace-proof.mjs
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
page.on("pageerror", (e) => console.log("PAGEERROR:", e.message));
const requested = [];
page.on("request", (r) => { if (r.url().includes("/api/advanced/correlation")) requested.push(r.url().replace(BASE, "")); });

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/correlation`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='correlation-workspace'] canvas[role='application']", { timeout: 25000 });
await sleep(2500);

const boardText = () => page.evaluate(() => document.querySelector("[data-testid='correlation-workspace']")?.innerText.replace(/\s+/g, " ") ?? "");
const pageText = () => page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
const sceneInfo = () => page.evaluate(() => {
  const board = document.querySelector("[data-testid='correlation-workspace']");
  const c = board?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
});
const readLevel = () => page.evaluate(() => {
  const t = document.querySelector("[data-testid='correlation-workspace']")?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
});
const clickRow = (needle, prefix = false) => page.evaluate((m, start) => {
  const board = document.querySelector("[data-testid='correlation-workspace']");
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const rows = Array.from(ul.querySelectorAll("li > button"));
    const btn = (start ? rows.find((b) => (b.textContent || "").trim().startsWith(m)) : null)
      ?? rows.find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle, prefix);
const clickAction = (label) => page.evaluate((m) => {
  const board = document.querySelector("[data-testid='correlation-workspace']");
  const btn = Array.from(board.querySelectorAll("button")).find((b) => (b.textContent || "").trim() === m && !b.disabled);
  if (btn) { btn.click(); return true; }
  return false;
}, label);

const payload = await page.evaluate(async () => (await fetch("/api/advanced/correlation?window=30", { credentials: "include" })).json());
const cot = await page.evaluate(async () => (await fetch("/api/advanced/cot-sentiment", { credentials: "include" })).json());

// ── K1: the board draws and states the payload's own facts ──────────────────
const scene = await sceneInfo();
const text0 = await boardText();
check("K1 the board names the window, the missing symbols and the unavailable COT report",
  scene.found && scene.ink > 60
    && scene.label.includes(`window ${payload.window} days`)
    && scene.label.includes(`${payload.symbols.length} symbols measured`)
    && scene.label.includes(`${payload.symbols_missing_data.length} without OHLCV`)
    && /unavailable/.test(scene.label),
  `ink ${scene.ink}; label "${(scene.label || "").slice(0, 150)}"`);

// ── K2: five levels to the payload's membership fact ────────────────────────
const steps = [];
const note = (step, ok) => steps.push(`${ok ? "✓" : "✗"} ${step}`);
note("Universe", await clickRow("Universe")); await sleep(400);
note("EUR_USD", await clickRow("EUR_USD", true)); await sleep(400);
note("as recorded", await clickRow("as recorded")); await sleep(450);
note("in_symbols_missing_data", await clickRow("in_symbols_missing_data", true)); await sleep(500);
const level = await readLevel();
const deep = await boardText();
check("K2 Universe → EUR_USD → as recorded → in_symbols_missing_data reaches L5, on page",
  level !== null && level[0] >= 5 && /boolean · true/.test(deep) && page.url().endsWith("/correlation"),
  `${steps.join(" · ")} · L${level?.[0]}/${level?.[1]} · url ${page.url()}`);

// ── K3: the server's sentence at depth four ─────────────────────────────────
await page.evaluate(() => {
  const board = document.querySelector("[data-testid='correlation-workspace']");
  for (let i = 0; i < 8; i += 1) {
    const up = board.querySelector("button[aria-label='Up one level']");
    if (up && !up.disabled) up.click();
  }
});
await sleep(600);
note("Request", await clickRow("Correlation request")); await sleep(400);
note("as recorded", await clickRow("as recorded")); await sleep(450);
note("note", await clickRow("note", true)); await sleep(500);
const noteLevel = await readLevel();
const noteText = await boardText();
check("K3 the request record carries the server’s note at depth four",
  noteLevel !== null && noteLevel[0] >= 4 && /at least 2 symbols/.test(noteText) && /Found data for/.test(noteText),
  `${steps.slice(-3).join(" · ")} · L${noteLevel?.[0]}/${noteLevel?.[1]}`);

// ── K4: a window action re-reads the endpoint in place ─────────────────────
await page.evaluate(() => {
  const board = document.querySelector("[data-testid='correlation-workspace']");
  for (let i = 0; i < 8; i += 1) {
    const up = board.querySelector("button[aria-label='Up one level']");
    if (up && !up.disabled) up.click();
  }
});
await sleep(600);
const before = requested.length;
const openedWindow = await clickRow("Window", true);
await sleep(350);
const acted = await clickAction("Read 90d here");
await sleep(1800);
const text90 = await boardText();
const newRequests = requested.slice(before);
check("K4 a window action re-reads the endpoint in place and the board follows",
  openedWindow && acted && page.url().endsWith("/correlation")
    && newRequests.some((u) => u.includes("window=90")) && /window 90d/.test(text90),
  `clicked ${openedWindow}/${acted}; requests ${newRequests.join(", ") || "none"}; board "${(text90.match(/window \d+d/) || ["?"])[0]}"`);

await page.screenshot({ path: `${OUT}/correlation-workspace.png` });

// ── K5: the unavailable COT report is not printed as positions ─────────────
const cotText = await pageText();
check("K5 the COT card refuses to print an unavailable report’s zeros as positions",
  cot.unavailable === true
    ? /Report unavailable/.test(cotText) && /placeholders, not positions/.test(cotText)
    : /CFTC COT/.test(cotText),
  cot.unavailable === true
    ? "card states the report is unavailable and the zeros are placeholders"
    : `report available in this environment (unavailable=${cot.unavailable})`);

// ── K6: the walk stayed on the page ────────────────────────────────────────
check("K6 the proof never left /correlation", page.url().replace(BASE, "") === "/correlation", `url ${page.url()}`);

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} checks passed · ${OUT}/correlation-workspace.png`);
writeFileSync(`${OUT}/correlation-workspace.json`, JSON.stringify({ at: new Date().toISOString(), url: page.url(), payload, cot, results }, null, 2));
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
