/**
 * /alerts — the rules as records that act.
 *
 *   A1 the board draws, and its label names the payload's own rule and firing counts
 *   A2 a rule created through the page's form is on the board and in the payload
 *   A3 the rule drills conditions → condition → as recorded → type, on /alerts
 *   A4 pause and resume act from the record; the payload follows
 *   A5 delete acts from the record; the payload is empty again
 *   A6 a rule that never fired says so — "none recorded", not a zero or a blank
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node alerts-workspace-proof.mjs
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
page.on("dialog", (d) => d.accept());

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/alerts`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='alerts-workspace'] canvas[role='application']", { timeout: 25000 }).catch(() => {});
await sleep(1500);

const fetchJSON = (path) => page.evaluate(async (p) => (await fetch(p, { credentials: "include" })).json(), path);
const boardText = () => page.evaluate(() => document.querySelector("[data-testid='alerts-workspace']")?.innerText.replace(/\s+/g, " ") ?? "");
const sceneInfo = () => page.evaluate(() => {
  const board = document.querySelector("[data-testid='alerts-workspace']");
  const c = board?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
});
// The canvas is repainted on the frame after a re-render; a screenshot of a bitmap that is one
// frame behind reads as an empty board. Wait for ink rather than racing the paint.
const waitForInk = async (min = 25, timeout = 10000) => {
  const started = Date.now();
  let info = await sceneInfo();
  while ((!info.found || info.ink < min) && Date.now() - started < timeout) {
    await sleep(300);
    info = await sceneInfo();
  }
  return info;
};
const readLevel = () => page.evaluate(() => {
  const t = document.querySelector("[data-testid='alerts-workspace']")?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
});
const clickRow = (needle) => page.evaluate((m) => {
  const board = document.querySelector("[data-testid='alerts-workspace']");
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle);

// ── A1: ink and a label that repeats the payload ─────────────────────────────
const firstScene = await sceneInfo();
const rulesBefore = await fetchJSON("/api/alerts/");
const firesBefore = await fetchJSON("/api/alerts/history/triggers");
const ruleWord = (n) => `${n} rule${n === 1 ? "" : "s"}`;
const fireWord = (n) => `${n} recorded firing${n === 1 ? "" : "s"}`;
const emptyWords = await boardText();
check("A1 an empty board says it is empty, and a drawn one names the payload",
  rulesBefore.length === 0
    ? !firstScene.found && /No rules yet/i.test(emptyWords)
    : Boolean(firstScene.found) && firstScene.ink > 25
      && firstScene.label.includes(ruleWord(rulesBefore.length))
      && firstScene.label.includes(fireWord(firesBefore.length)),
  rulesBefore.length === 0
    ? `payload 0 rules; board ${firstScene.found ? "DREW something" : `states "${(emptyWords.match(/No rules yet[^.]*/) || ["(nothing)"])[0]}"`}`
    : `ink ${firstScene.ink}; payload ${rulesBefore.length} rules / ${firesBefore.length} firings; "${(firstScene.label || "").slice(0, 100)}"`);

// ── A2: create through the page's own form ──────────────────────────────────
await page.evaluate(() => {
  const btn = Array.from(document.querySelectorAll("button")).find((b) => (b.textContent || "").trim().startsWith("+ Create Alert"));
  btn?.click();
});
await sleep(600);
await page.click("#pricealerts-alert-name");
await page.type("#pricealerts-alert-name", "Proof above 3450", { delay: 25 });
const selects = await page.$$("select");
if (selects[0]) await selects[0].select("XAUUSD");
await page.click("#pricealerts-price-level");
await page.type("#pricealerts-price-level", "3450", { delay: 25 });
await sleep(250);
await page.evaluate(() => {
  const btn = Array.from(document.querySelectorAll("button")).find((b) => (b.textContent || "").trim() === "Create Alert");
  btn?.click();
});
await sleep(2500);
const rulesAfter = await fetchJSON("/api/alerts/");
const created = rulesAfter.find((r) => r.name === "Proof above 3450");
const sceneAfter = await waitForInk();
check("A2 a rule created through the page is in the payload and on the board",
  Boolean(created) && created.symbol === "XAUUSD" && created.conditions?.[0]?.threshold === 3450
    && sceneAfter.found && sceneAfter.ink > 25 && sceneAfter.label.includes(ruleWord(rulesAfter.length)),
  created ? `${created.id} · ${created.symbol} · ${created.conditions[0].type} ${created.conditions[0].threshold} · ${created.status}; ink ${sceneAfter.ink}; board "${sceneAfter.label.slice(0, 76)}"` : "rule missing from /api/alerts/");

// ── A3: rule → conditions → condition → as recorded → type ──────────────────
const opened = [];
const note = (step, ok) => opened.push(`${ok ? "✓" : "✗"} ${step}`);
note("rule", await clickRow(created?.name ?? "Proof above")); await sleep(700);
note("Conditions", await clickRow("Conditions")); await sleep(700);
note("condition 0", await clickRow("condition 0")); await sleep(700);
note("as recorded", await clickRow("as recorded")); await sleep(700);
note("type", await clickRow("type")); await sleep(700);
const level = await readLevel();
const deepText = await boardText();
check("A3 the walk reaches the condition's type, on /alerts",
  page.url().startsWith(`${BASE}/alerts`) && level && level[0] >= 6 && /price_above/.test(deepText),
  `${opened.join(" · ")} · L${level?.[0]}/${level?.[1]} · url ${page.url().slice(0, 52)} · type shown ${/price_above/.test(deepText) ? "yes" : "NO"}`);

// Photograph the board with a rule on it and the record at its deepest value — the empty board
// after the delete is correct, but it is not the artifact that shows the surface working.
await page.evaluate(() => document.querySelector("[data-testid='alerts-workspace']")?.scrollIntoView({ block: "start" }));
await sleep(500);
await page.screenshot({ path: `${OUT}/alerts-workspace.png` });

// ── A4: pause and resume from the record ────────────────────────────────────
const goUp = () => page.evaluate(() => {
  const btn = document.querySelector("[data-testid='alerts-workspace'] button[aria-label='Up one level']");
  if (btn && !btn.disabled) { btn.click(); return true; }
  return false;
});
for (let i = 0; i < 4; i += 1) { await goUp(); await sleep(300); }
const atRule = await boardText();
const press = async (label) => {
  const pressed = await page.evaluate((l) => {
    const board = document.querySelector("[data-testid='alerts-workspace']");
    const btn = Array.from(board.querySelectorAll("button")).find((b) => (b.textContent || "").trim().toLowerCase() === l.toLowerCase());
    if (btn) { btn.click(); return true; }
    return false;
  }, label);
  await sleep(3000);
  return pressed;
};
const pausedPressed = await press("Pause");
const paused = (await fetchJSON("/api/alerts/")).find((r) => r.id === created?.id);
const resumedPressed = await press("Resume");
const resumed = (await fetchJSON("/api/alerts/")).find((r) => r.id === created?.id);
check("A4 pause and resume act from the record; the payload follows",
  /Pause/.test(atRule) && pausedPressed && paused?.status === "paused" && resumedPressed && resumed?.status === "active",
  `pause ${pausedPressed ? "pressed" : "NOT FOUND"} → ${paused?.status ?? "?"}; resume ${resumedPressed ? "pressed" : "NOT FOUND"} → ${resumed?.status ?? "?"}`);

// ── A6 (before the delete): a rule that never fired says so ─────────────────
const openedFirings = await clickRow("Firings");
await sleep(700);
const atFirings = await boardText();
const neverFired = (await fetchJSON("/api/alerts/history/triggers")).filter((t) => t.alert_id === created?.id).length === 0;
const absenceSaid = /none recorded|recorded no firing/i.test(atFirings);
check("A6 a rule that never fired says so",
  openedFirings && neverFired && absenceSaid,
  `firings opened ${openedFirings}; payload firings for this rule: 0; record says ${absenceSaid ? `"${(atFirings.match(/none recorded[^·]*|recorded no firing[^.]*/i) || [""])[0].slice(0, 80)}"` : "no absence text"}`);
await goUp();
await sleep(500);

// ── A5: delete from the record ──────────────────────────────────────────────
const deletedPressed = await press("Delete alert");
const remaining = await fetchJSON("/api/alerts/");
const sceneEnd = await sceneInfo();
const endText = await boardText();
check("A5 delete acts from the record; the payload is empty again",
  deletedPressed && remaining.length === 0 && (sceneEnd.label ? sceneEnd.label.includes("0 rules") : /No rules yet/i.test(endText)),
  `delete ${deletedPressed ? "pressed" : "NOT FOUND"} → ${remaining.length} rule(s); board ${sceneEnd.label ? `"${sceneEnd.label.slice(0, 70)}"` : `says "${(endText.match(/No rules yet[^.]*/) || ["(nothing)"])[0]}"`}`);

const passed = results.filter((r) => r.ok).length;
writeFileSync(`${OUT}/alerts-workspace.json`, JSON.stringify({ passed, total: results.length, at: new Date().toISOString(), depth: level, results }, null, 2));
console.log(`\n${passed}/${results.length} checks passed · ${OUT}/alerts-workspace.png`);
await browser.close();
process.exit(passed === results.length ? 0 : 1);
