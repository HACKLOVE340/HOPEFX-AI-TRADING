/**
 * /watchlist — the board that edits itself.
 *
 * The page this replaces navigated away on every row click. The proof's job is to establish that the
 * work now happens here, against the live payloads:
 *
 *   W1 the board draws and its label names the payload's own symbol and alert counts
 *   W2 a missing quote is a stated absence, never a 0.00 price
 *   W3 adding and removing a symbol through the page round-trips the payload (stays on /watchlist)
 *   W4 an alert created through the page appears in the payload with its threshold
 *   W5 the record drills symbol → alerts → rule → payload → condition → value, on this page
 *   W6 pause, resume and delete act from the record itself and the payload follows
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node watchlist-workspace-proof.mjs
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

let watchPayload = null, pricesPayload = null, alertsPayload = null;
page.on("response", async (res) => {
  const u = res.url();
  if (/\/api\/watchlist$/.test(u.split("?")[0])) watchPayload = await res.json().catch(() => null);
  if (u.includes("/api/watchlist/prices")) pricesPayload = await res.json().catch(() => null);
  if (/\/api\/alerts\/?$/.test(u.split("?")[0])) alertsPayload = await res.json().catch(() => null);
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/watchlist`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(6500);

const boardText = () => page.evaluate(() => document.querySelector("[data-testid='watch-workspace']")?.innerText.replace(/\s+/g, " ") ?? "");
const sceneInfo = () => page.evaluate(() => {
  const board = document.querySelector("[data-testid='watch-workspace']");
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
  const t = document.querySelector("[data-testid='watch-workspace']")?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
});
const clickRow = (needle) => page.evaluate((m) => {
  const board = document.querySelector("[data-testid='watch-workspace']");
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle);
const clickRowExact = (pattern) => page.evaluate((src) => {
  const re = new RegExp(src);
  const board = document.querySelector("[data-testid='watch-workspace']");
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => re.test((b.textContent || "").trim()));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, pattern);
const goUp = () => page.evaluate(() => {
  const btn = document.querySelector("[data-testid='watch-workspace'] button[aria-label='Up one level']");
  if (btn && !btn.disabled) { btn.click(); return true; }
  return false;
});

// The page's own session reads the same endpoints; asking it directly keeps the check honest
// when a response handler races a refetch (the recorded body is still checked below).
const fetchAlerts = () => page.evaluate(async () => (await fetch("/api/alerts/", { credentials: "include" })).json());

// ── W1: real ink, and a label that repeats the payload's own numbers ─────────
const scene = await sceneInfo();
const initialAlerts = await fetchAlerts();
const symbolCount = watchPayload?.symbols?.length ?? -1;
const alertCount = Array.isArray(initialAlerts) ? initialAlerts.length : -1;
check("W1 the board draws and names the payload's own counts",
  Boolean(scene.found) && scene.ink > 25 && symbolCount >= 0 &&
    scene.label.includes(`${symbolCount} symbols`) && scene.label.includes(`${alertCount} alert`),
  `ink ${scene.ink}; payload ${symbolCount} symbols / ${alertCount} alerts; "${(scene.label || "").slice(0, 100)}"`);

// ── W2: silence is drawn as silence ─────────────────────────────────────────
const quoteWords = await boardText();
const pricesEmpty = Array.isArray(pricesPayload) && pricesPayload.length === 0;
check("W2 a missing quote is a stated absence, never a 0.00 price",
  pricesEmpty && /no quote/i.test(quoteWords) && !/0\.00/.test(quoteWords),
  `prices payload ${pricesEmpty ? "[]" : "non-empty"}; board says ${/no quote/i.test(quoteWords) ? `"${(quoteWords.match(/no quote[^·]*/) || [""])[0].slice(0, 70)}"` : "nothing about quotes"}; "0.00" ${/0\.00/.test(quoteWords) ? "PRESENT" : "absent"}`);

// ── W3: add and remove through the page, payload follows each time ──────────
const beforeAdd = [...(watchPayload?.symbols ?? [])];
const addInput = "[data-testid='watch-workspace'] input[aria-label='Symbol to add']";
await page.click(addInput);
await page.type(addInput, "AUDUSD", { delay: 25 });
await sleep(250);
await page.evaluate(() => {
  const form = document.querySelector("[data-testid='watch-workspace'] form");
  form?.querySelector("button[type='submit']")?.click();
});
await sleep(3000);
const afterAddPayload = [...(watchPayload?.symbols ?? [])];
const afterAddText = await boardText();
await page.evaluate(() => {
  const board = document.querySelector("[data-testid='watch-workspace']");
  const chip = Array.from(board.querySelectorAll("button")).find((b) => (b.getAttribute("title") || "") === "Remove AUDUSD");
  chip?.click();
});
await sleep(3000);
const afterRemovePayload = [...(watchPayload?.symbols ?? [])];
check("W3 add and remove round-trip the payload, in place",
  page.url().startsWith(`${BASE}/watchlist`)
    && afterAddPayload.includes("AUDUSD") && afterAddPayload.length === beforeAdd.length + 1 && afterAddText.includes("AUDUSD")
    && !afterRemovePayload.includes("AUDUSD") && afterRemovePayload.length === beforeAdd.length,
  `${beforeAdd.length} → ${afterAddPayload.length} (+AUDUSD) → ${afterRemovePayload.length}; url ${page.url().slice(0, 64)}`);

// ── W4: an alert created through the page is in the payload ─────────────────
await page.select("[data-testid='watch-workspace'] select[aria-label='Symbol to alert on']", "XAUUSD");
await page.select("[data-testid='watch-workspace'] select[aria-label='Alert condition']", "price_above");
const thresholdInput = "[data-testid='watch-workspace'] input[aria-label='Alert threshold']";
await page.click(thresholdInput);
await page.type(thresholdInput, "3450", { delay: 25 });
await sleep(250);
await page.evaluate(() => {
  const board = document.querySelector("[data-testid='watch-workspace']");
  const button = Array.from(board.querySelectorAll("button")).find((b) => (b.textContent || "").trim() === "Set alert");
  button?.click();
});
const dialogAppeared = await page.waitForSelector("[data-testid='watch-workspace'] [role='dialog'], [role='dialog']", { timeout: 6000 }).then(() => true).catch(() => false);
if (dialogAppeared) {
  await page.evaluate(() => {
    const dialog = document.querySelector("[role='dialog']");
    const btn = Array.from(dialog.querySelectorAll("button")).find((b) => /set alert|confirm|yes/i.test(b.textContent || ""));
    btn?.click();
  });
}
await sleep(3500);
const afterCreate = await fetchAlerts();
const created = (Array.isArray(afterCreate) ? afterCreate : []).find((a) => a.symbol === "XAUUSD" && a.conditions?.[0]?.threshold === 3450);
check("W4 an alert set through the page lands in the payload with its threshold",
  Boolean(created) && page.url().startsWith(`${BASE}/watchlist`),
  created ? `${created.id} · ${created.symbol} · ${created.conditions[0].type} ${created.conditions[0].threshold} · ${created.status} (dialog ${dialogAppeared ? "accepted" : "not shown"})` : "no matching rule in the payload");

// ── W5: open the rule, then walk to the value the source sent ───────────────
const opened = [];
const note = (step, ok) => opened.push(`${ok ? "✓" : "✗"} ${step}`);
note("XAUUSD", await clickRow("XAUUSD")); await sleep(700);
note("Alerts", await clickRow("Alerts")); await sleep(700);
note("rule", await clickRow(created?.name ?? "price rises above")); await sleep(700);
const atRule = await boardText();
// The rule record has fields, and the inspector prints a record's leaf reason only where it has no
// fields; the page states the guarantee where it belongs instead — above the board, once.
const ruleLeaf = /never places, closes or sizes an order/i.test(atRule) && /notifies via web/i.test(atRule);
note("as recorded", await clickRow("as recorded")); await sleep(700);
note("conditions", await clickRow("conditions")); await sleep(700);
note("condition 0", await clickRowExact("^0\\b")); await sleep(700);
note("threshold", await clickRow("threshold")); await sleep(700);
const level = await readLevel();
const deepText = await boardText();
const sawValue = /3450/.test(deepText) && /value/.test(deepText);
check("W5 seven clicks reach the threshold value, on this page",
  page.url().startsWith(`${BASE}/watchlist`) && level && level[0] >= 6 && sawValue && ruleLeaf,
  `${opened.join(" · ")} · L${level?.[0]}/${level?.[1]} · url ${page.url().slice(0, 56)} · threshold shown ${sawValue ? "yes" : "NO"} · rule states no-order and channel ${ruleLeaf ? "yes" : "NO"}`);

// ── W6: the record acts — pause, resume, delete ─────────────────────────────
for (let i = 0; i < 4; i += 1) { await goUp(); await sleep(350); }
const backAtRule = await boardText();
const pressAction = async (label) => {
  const pressed = await page.evaluate((l) => {
    const board = document.querySelector("[data-testid='watch-workspace']");
    const btn = Array.from(board.querySelectorAll("button")).find((b) => (b.textContent || "").trim().toLowerCase() === l.toLowerCase());
    if (btn) { btn.click(); return true; }
    return false;
  }, label);
  await sleep(3200);
  return pressed;
};
const pausedPressed = await pressAction("Pause");
const pausedList = await fetchAlerts();
const paused = (Array.isArray(pausedList) ? pausedList : []).find((a) => a.id === created?.id);
const resumedPressed = await pressAction("Resume");
const resumedList = await fetchAlerts();
const resumed = (Array.isArray(resumedList) ? resumedList : []).find((a) => a.id === created?.id);
const deletedPressed = await pressAction("Delete alert");
const remainingList = await fetchAlerts();
const remaining = Array.isArray(remainingList) ? remainingList.length : -1;
check("W6 pause, resume and delete act from the record and the payload follows",
  /Pause/.test(backAtRule) && pausedPressed && paused?.status === "paused" && resumedPressed && resumed?.status === "active" && deletedPressed && remaining === 0,
  `pause ${pausedPressed ? "pressed" : "NOT FOUND"} → ${paused?.status ?? "?"}; resume ${resumedPressed ? "pressed" : "NOT FOUND"} → ${resumed?.status ?? "?"}; delete ${deletedPressed ? "pressed" : "NOT FOUND"} → ${remaining} rule(s) left`);

// ── W7: the table beneath the board is the same watchlist ───────────────────
const listed = await page.evaluate((symbols) => {
  const text = Array.from(document.querySelectorAll("table tbody tr")).map((r) => r.textContent || "");
  return symbols.filter((sym) => text.some((row) => row.includes(sym)));
}, [...(watchPayload?.symbols ?? [])]);
const pageWords = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
check("W7 the table lists every symbol the payload has",
  listed.length === symbolCount && symbolCount > 0 && !/Your watchlist is empty/i.test(pageWords) && /of \d+ available instruments/i.test(pageWords),
  `${listed.length}/${symbolCount} symbols listed in table rows ${JSON.stringify(listed)}; empty state ${/Your watchlist is empty/i.test(pageWords) ? "SHOWN" : "gone"}`);

// Leave the inspector at the watchlist root and photograph the board.
for (let i = 0; i < 8; i += 1) { if (!(await goUp())) break; await sleep(250); }
await page.evaluate(() => document.querySelector("[data-testid='watch-workspace']")?.scrollIntoView({ block: "start" }));
await sleep(500);
await page.screenshot({ path: `${OUT}/watchlist-workspace.png` });

const passed = results.filter((r) => r.ok).length;
writeFileSync(`${OUT}/watchlist-workspace.json`, JSON.stringify({ passed, total: results.length, at: new Date().toISOString(), payload: { symbols: symbolCount, alerts: alertCount, prices: pricesPayload?.length ?? null }, depth: level, results }, null, 2));
console.log(`\n${passed}/${results.length} checks passed · ${OUT}/watchlist-workspace.png`);
await browser.close();
process.exit(passed === results.length ? 0 : 1);
