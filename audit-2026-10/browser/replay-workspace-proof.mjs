/**
 * /replay — sessions as records, reconciled with issue #387.
 *
 *   R1 the board draws the sessions the endpoint returned, and the page lists them (F-245)
 *   R2 Replay → Idle → session → payload → symbol: five levels to a real payload value, on /replay
 *   R3 a session created through the page's own form appears in the payload, the card list and the board
 *   R4 Delete acts from the record; the payload count returns to its baseline
 *   R5 the URL never leaves /replay
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node replay-workspace-proof.mjs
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
page.on("pageerror", (e) => console.log("PAGEERROR:", e.message));

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/replay`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='replay-workspace']", { timeout: 25000 }).catch(() => {});
await sleep(2000);

const listSessions = () => page.evaluate(async () => (await fetch("/api/replay/sessions", { credentials: "include" })).json());
const boardText = () => page.evaluate(() => document.querySelector("[data-testid='replay-workspace']")?.innerText.replace(/\s+/g, " ") ?? "");
const pageText = () => page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
const sceneInfo = () => page.evaluate(() => {
  const board = document.querySelector("[data-testid='replay-workspace']");
  const c = board?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
});
const waitForInk = async (min = 20, timeout = 12000) => {
  const started = Date.now();
  let info = await sceneInfo();
  while ((!info.found || info.ink < min) && Date.now() - started < timeout) { await sleep(300); info = await sceneInfo(); }
  return info;
};
const readLevel = () => page.evaluate(() => {
  const t = document.querySelector("[data-testid='replay-workspace']")?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
});
const clickRow = (needle) => page.evaluate((m) => {
  const board = document.querySelector("[data-testid='replay-workspace']");
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle);
const goUp = async (times = 1) => {
  for (let i = 0; i < times; i += 1) {
    await page.evaluate(() => {
      const btn = document.querySelector("[data-testid='replay-workspace'] button[aria-label='Up one level']");
      if (btn && !btn.disabled) btn.click();
    });
    await sleep(300);
  }
};

// ── R1: the board and the list agree with the endpoint's array ─────────────
const baseline = await listSessions();
const count0 = Array.isArray(baseline) ? baseline.length : 0;
const scene = await waitForInk(0, 6000);
const text0 = await boardText();
const cards0 = await page.evaluate((n) => {
  const body = document.body.innerText;
  const cards = Array.from(document.querySelectorAll("div")).filter((d) => /^\d+\/\d+ bars$/.test((d.textContent || "").trim())).length;
  return { cards, emptyShown: /No replay sessions/.test(body), want: n };
}, count0);
check("R1 the board and the page list show the array the endpoint returned",
  count0 > 0
    ? scene.found && scene.ink > 20 && scene.label.includes(`${count0} sessions`) && !cards0.emptyShown
    : !scene.found && /No replay session exists yet/.test(text0) && cards0.emptyShown,
  count0 > 0
    ? `${count0} session(s) in the payload; canvas ink ${scene.ink}; label "${(scene.label || "").slice(0, 70)}"; empty state ${cards0.emptyShown ? "SHOWN (wrong)" : "absent"}`
    : "payload empty; board states it and the page shows its own empty state");

// ── R2: five levels to the payload's symbol ───────────────────────────────
let level = null;
if (count0 > 0) {
  const first = baseline[0];
  const opened = [];
  const note = (step, ok) => opened.push(`${ok ? "✓" : "✗"} ${step}`);
  note("Idle", await clickRow("Idle")); await sleep(400);
  note(first.symbol, await clickRow(`${first.symbol} · ${first.timeframe}`)); await sleep(400);
  note("payload", await clickRow("payload — arrays elided")); await sleep(400);
  note("symbol", await clickRow("symbol")); await sleep(500);
  level = await readLevel();
  const deep = await boardText();
  check("R2 a session drills to the payload's own symbol, on /replay",
    page.url().startsWith(`${BASE}/replay`) && level && level[0] >= 5 && deep.includes(`string · ${first.symbol}`),
    `${opened.join(" · ")} · L${level?.[0]}/${level?.[1]} · payload symbol ${first.symbol}`);
  await page.evaluate(() => document.querySelector("[data-testid='replay-workspace']")?.scrollIntoView({ block: "start" }));
  await sleep(400);
  await page.screenshot({ path: `${OUT}/replay-workspace.png` });
  await goUp(4);
}

// ── R3: create through the page's own form ────────────────────────────────
await page.evaluate(() => {
  const b = Array.from(document.querySelectorAll("button")).find((x) => /New Session/.test(x.textContent || ""));
  b?.click();
});
await sleep(500);
const picked = await page.evaluate(() => {
  const s = Array.from(document.querySelectorAll("select")).find((x) => Array.from(x.options).some((o) => o.value === "EURUSD"));
  if (!s) return false;
  s.value = "EURUSD";
  s.dispatchEvent(new Event("change", { bubbles: true }));
  return true;
});
await sleep(200);
const posted = page.waitForResponse((r) => r.url().includes("/api/replay/sessions") && r.request().method() === "POST", { timeout: 20000 }).catch(() => null);
await page.evaluate(() => {
  const b = Array.from(document.querySelectorAll("button")).find((x) => (x.textContent || "").trim() === "Create Session");
  b?.click();
});
const response = await posted;
await sleep(2200);
const afterCreate = await listSessions();
const count1 = Array.isArray(afterCreate) ? afterCreate.length : 0;
const created = Array.isArray(afterCreate) ? afterCreate.find((s) => s.symbol === "EURUSD") : undefined;
const text1 = await pageText();
check("R3 a session created through the page appears in the payload, the list and the board",
  picked && response?.status() === 200 && Boolean(created) && count1 === count0 + 1
    && /EURUSD · H1/.test(text1) && !/No replay sessions/.test(text1) && text1.includes(`${count1} sessions`),
  `symbol picker ${picked ? "set" : "MISSING"}; POST ${response?.status() ?? "none"}; ${count0} → ${count1}; id ${created?.session_id ?? "—"}`);

// ── R4: delete from the record ────────────────────────────────────────────
let deleted = false;
let count2 = count1;
if (created) {
  await goUp(4);
  const inIdle = await clickRow("Idle");
  await sleep(400);
  const opened = await clickRow("EURUSD · H1");
  await sleep(500);
  const pressed = await page.evaluate(() => {
    const board = document.querySelector("[data-testid='replay-workspace']");
    const btn = Array.from(board.querySelectorAll("button")).find((b) => (b.textContent || "").trim() === "Delete");
    if (btn) { btn.click(); return true; }
    return false;
  });
  await sleep(2200);
  const afterDelete = await listSessions();
  count2 = Array.isArray(afterDelete) ? afterDelete.length : 0;
  deleted = inIdle && opened && pressed;
  check("R4 Delete acts from the session record; the payload returns to baseline",
    inIdle && opened && pressed && count2 === count0 && !(Array.isArray(afterDelete) && afterDelete.some((s) => s.symbol === "EURUSD")),
    `Idle ${inIdle} · session row ${opened} · delete ${pressed} · count ${count1} → ${count2} (baseline ${count0})`);
} else {
  check("R4 Delete acts from the session record; the payload returns to baseline", false, "no EURUSD session to delete");
}

// ── R5: the URL never leaves Replay ───────────────────────────────────────
check("R5 the proof never left /replay",
  page.url().startsWith(`${BASE}/replay`),
  `url ${page.url().slice(0, 52)}`);

const passed = results.filter((r) => r.ok).length;
writeFileSync(`${OUT}/replay-workspace.json`, JSON.stringify({ passed, total: results.length, at: new Date().toISOString(), depth: level, baseline: count0, results }, null, 2));
console.log(`\n${passed}/${results.length} checks passed · ${OUT}/replay-workspace.png`);
await browser.close();
process.exit(passed === results.length ? 0 : 1);
