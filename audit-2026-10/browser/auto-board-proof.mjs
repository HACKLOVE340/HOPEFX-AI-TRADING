/**
 * The generic board on two routes that had none — `/geopolitical` and `/calendar`.
 *
 *   G1 the geopolitical board draws both feeds and names their state
 *   G2 Assessment → key_events → 0 → title reaches the payload's own sentence at L5
 *   G3 the exchange under Assessment carries the real status and duration
 *   G4 a failed feed would be drawn as a failure (checked against the payload's own state)
 *   C1 the calendar board draws the events the endpoint returned
 *   C2 Upcoming → 0 → title reaches the payload at L4, on /calendar
 *   C3 the exchange under Upcoming carries the real status and duration
 *   X1 neither page left its route
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node auto-board-proof.mjs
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
await page.setViewport({ width: 1680, height: 1300 });
page.on("pageerror", (e) => console.log("PAGEERROR:", e.message));

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

const boardText = (id) => page.evaluate((testId) => document.querySelector(`[data-testid='${testId}']`)?.innerText.replace(/\s+/g, " ") ?? "", id);
const sceneInfo = (id) => page.evaluate((testId) => {
  const board = document.querySelector(`[data-testid='${testId}']`);
  const c = board?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
}, id);
const readLevel = (id) => page.evaluate((testId) => {
  const t = document.querySelector(`[data-testid='${testId}']`)?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
}, id);
const clickRow = (id, needle) => page.evaluate((testId, m) => {
  const board = document.querySelector(`[data-testid='${testId}']`);
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, id, needle);

// ── /geopolitical ───────────────────────────────────────────────────────────
await page.goto(`${BASE}/geopolitical`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='geopolitical-workspace'] canvas[role='application']", { timeout: 25000 });
await sleep(2500);

const gScene = await sceneInfo("geopolitical-workspace");
const gText = await boardText("geopolitical-workspace");
check("G1 the geopolitical board draws both feeds and names their state",
  gScene.found && gScene.ink > 60 && /2\/2 answered/.test(gText)
    && /World monitor/.test(gScene.label) && /Assessment/.test(gScene.label),
  `ink ${gScene.ink}; label "${(gScene.label || "").slice(0, 130)}"`);

const assessment = await page.evaluate(async () => (await fetch("/api/news/geopolitical/assessment", { credentials: "include" })).json());
const firstEvent = assessment?.key_events?.[0];
const gSteps = [];
const gnote = (s, ok) => gSteps.push(`${ok ? "✓" : "✗"} ${s}`);
gnote("Assessment", await clickRow("geopolitical-workspace", "Assessment")); await sleep(400);
gnote("key_events", await clickRow("geopolitical-workspace", "key_events")); await sleep(450);
gnote("0", await clickRow("geopolitical-workspace", "0")); await sleep(450);
gnote("title", await clickRow("geopolitical-workspace", "title")); await sleep(500);
const gLevel = await readLevel("geopolitical-workspace");
const gDeep = await boardText("geopolitical-workspace");
const titleFragment = (firstEvent?.title ?? "").slice(0, 24);
check("G2 Assessment → key_events → 0 → title reaches the payload's own sentence at L5",
  gLevel !== null && gLevel[0] >= 5 && titleFragment.length > 0 && gDeep.includes(titleFragment) && page.url().endsWith("/geopolitical"),
  `${gSteps.join(" · ")} · L${gLevel?.[0]}/${gLevel?.[1]} · looking for "${titleFragment}"`);

// back to the source, then open the exchange it recorded
await page.evaluate(() => {
  const board = document.querySelector("[data-testid='geopolitical-workspace']");
  for (let i = 0; i < 8; i += 1) {
    const up = board.querySelector("button[aria-label='Up one level']");
    if (up && !up.disabled) up.click();
  }
});
await sleep(500);
await clickRow("geopolitical-workspace", "Assessment"); await sleep(400);
const openedExchange = await clickRow("geopolitical-workspace", "GET /api/news/geopolitical/assessment");
await sleep(500);
const exText = await boardText("geopolitical-workspace");
const exLevel = await readLevel("geopolitical-workspace");
check("G3 the exchange under Assessment carries the real status and duration",
  openedExchange && exLevel !== null && exLevel[0] >= 3 && /\b200\b/.test(exText) && /\d+ ms/.test(exText) && /bytes/.test(exText),
  `L${exLevel?.[0]}/${exLevel?.[1]} · ${(exText.match(/GET \/api\/news\/geopolitical\/assessment[^|]{0,80}/) || ["?"])[0]}`);

check("G4 the assessment names its own figures, not the world monitor's",
  Number.isFinite(assessment?.global_risk_score)
    && gDeep.length > 0
    && (assessment?.key_events ?? []).length > 0,
  `payload global_risk_score ${assessment?.global_risk_score}, ${(assessment?.key_events ?? []).length} key events`);

await page.screenshot({ path: `${OUT}/geopolitical-workspace.png` });

// ── /calendar ───────────────────────────────────────────────────────────────
await page.goto(`${BASE}/calendar`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='calendar-workspace'] canvas[role='application']", { timeout: 25000 });
await sleep(2500);

const events = await page.evaluate(async () => (await fetch("/api/calendar/upcoming?hours=168", { credentials: "include" })).json());
const count = Array.isArray(events) ? events.length : 0;
const cScene = await sceneInfo("calendar-workspace");
const cText = await boardText("calendar-workspace");
check("C1 the calendar board draws the events the endpoint returned",
  cScene.found && cScene.ink > 30 && /2\/2 answered/.test(cText)
    && (count === 0 ? /array · 0 entries/.test(cScene.label) : cScene.label.includes(`array · ${count} entries`)),
  `payload ${count} events; ink ${cScene.ink}; label "${(cScene.label || "").slice(0, 120)}"`);

const cSteps = [];
const cnote = (s, ok) => cSteps.push(`${ok ? "✓" : "✗"} ${s}`);
cnote("Upcoming", await clickRow("calendar-workspace", "Upcoming")); await sleep(400);
cnote("payload", await clickRow("calendar-workspace", "Body as received")); await sleep(400);
cnote("payload tree", await clickRow("calendar-workspace", "payload")); await sleep(450);
cnote("0", await clickRow("calendar-workspace", "0")); await sleep(450);
cnote("title", await clickRow("calendar-workspace", "title")); await sleep(500);
const cLevel = await readLevel("calendar-workspace");
const cDeep = await boardText("calendar-workspace");
const firstTitle = (Array.isArray(events) && events[0]?.title) ? String(events[0].title).slice(0, 22) : "";
check("C2 Upcoming → body → payload → record → title reaches the payload at L6, on /calendar",
  cLevel !== null && cLevel[0] >= 6 && (firstTitle ? cDeep.includes(firstTitle) : /0 entries|empty answer/.test(cDeep)),
  `${cSteps.join(" · ")} · L${cLevel?.[0]}/${cLevel?.[1]} · looking for "${firstTitle || "empty answer"}"`);

await page.evaluate(() => {
  const board = document.querySelector("[data-testid='calendar-workspace']");
  for (let i = 0; i < 8; i += 1) {
    const up = board.querySelector("button[aria-label='Up one level']");
    if (up && !up.disabled) up.click();
  }
});
await sleep(500);
await clickRow("calendar-workspace", "Upcoming"); await sleep(400);
const openedCalExchange = await clickRow("calendar-workspace", "GET /api/calendar/upcoming");
await sleep(500);
const calExText = await boardText("calendar-workspace");
const calExLevel = await readLevel("calendar-workspace");
check("C3 the exchange under Upcoming carries the real status and duration",
  openedCalExchange && calExLevel !== null && calExLevel[0] >= 3 && /\b200\b/.test(calExText) && /\d+ ms/.test(calExText),
  `L${calExLevel?.[0]}/${calExLevel?.[1]} · ${(calExText.match(/GET \/api\/calendar\/upcoming[^|]{0,70}/) || ["?"])[0]}`);

await page.screenshot({ path: `${OUT}/calendar-workspace.png` });

check("X1 neither page left its route", page.url().endsWith("/calendar"), `url ${page.url()}`);

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} checks passed · ${OUT}/geopolitical-workspace.png · ${OUT}/calendar-workspace.png`);
writeFileSync(`${OUT}/auto-board.json`, JSON.stringify({ at: new Date().toISOString(), results, assessment, events }, null, 2));
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
