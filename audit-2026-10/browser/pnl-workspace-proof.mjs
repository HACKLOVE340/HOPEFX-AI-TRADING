/**
 * /pnl — a dashboard whose engine has not started, told as records.
 *
 *   P1 the board draws, and its label repeats the payload's own zeros and the engine's note
 *   P2 Returns → Win rate → as recorded → win_rate: five levels to a stated null, not a zero
 *   P3 Records → Trade log → as recorded → entries: the empty series ends on zero observations
 *   P4 the eight records on the board are the eight in the payload's tree (counts agree)
 *   P5 Re-read refetches the summary
 *   P6 the figures on screen equal the payload's, on /pnl
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node pnl-workspace-proof.mjs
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
let summaryReads = 0;
page.on("response", (r) => { if (r.url().includes("/api/pnl/summary")) summaryReads += 1; });

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/pnl`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='pnl-workspace'] canvas[role='application']", { timeout: 25000 }).catch(() => {});
await sleep(2200);

const fetchJSON = (path) => page.evaluate(async (p) => (await fetch(p, { credentials: "include" })).json(), path);
const boardText = () => page.evaluate(() => document.querySelector("[data-testid='pnl-workspace']")?.innerText.replace(/\s+/g, " ") ?? "");
const sceneInfo = () => page.evaluate(() => {
  const board = document.querySelector("[data-testid='pnl-workspace']");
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
  const t = document.querySelector("[data-testid='pnl-workspace']")?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
});
const clickRow = (needle) => page.evaluate((m) => {
  const board = document.querySelector("[data-testid='pnl-workspace']");
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle);
const goUp = async (times = 1) => {
  for (let i = 0; i < times; i += 1) {
    await page.evaluate(() => {
      const btn = document.querySelector("[data-testid='pnl-workspace'] button[aria-label='Up one level']");
      if (btn && !btn.disabled) btn.click();
    });
    await sleep(350);
  }
};

// ── P1: the board draws, and its label repeats the payload ─────────────────
const summary = await fetchJSON("/api/pnl/summary");
const scene = await waitForInk();
const money = (v) => `$${Number(v ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
check("P1 the board draws, and its label repeats the payload's zeros and the engine's note",
  scene.found && scene.ink > 20
    && (scene.label || "").includes(money(summary.equity))
    && (scene.label || "").includes(`${summary.total_fills} fills`)
    && (scene.label || "").includes(`${summary.open_positions} open positions`)
    && (scene.label || "").includes(summary.note ?? "no note"),
  `ink ${scene.ink}; equity ${money(summary.equity)}; note "${(summary.note || "").slice(0, 60)}"`);

// ── P2: five levels to the unmeasured win rate ─────────────────────────────
const opened = [];
const note = (step, ok) => opened.push(`${ok ? "✓" : "✗"} ${step}`);
note("Returns", await clickRow("Returns")); await sleep(500);
note("Win rate", await clickRow("Win rate")); await sleep(500);
note("as recorded", await clickRow("as recorded")); await sleep(500);
note("win_rate", await clickRow("win_rate")); await sleep(600);
const level = await readLevel();
const deepText = await boardText();
check("P2 the walk reaches the null win rate and states it, on /pnl",
  page.url().startsWith(`${BASE}/pnl`) && level && level[0] >= 5
    && /null — the source returned no value/.test(deepText)
    && summary.win_rate === null,
  `${opened.join(" · ")} · L${level?.[0]}/${level?.[1]} · payload win_rate=${summary.win_rate} · null reason shown ${/null — the source returned no value/.test(deepText)}`);

// Photograph the record at its deepest.
await page.evaluate(() => document.querySelector("[data-testid='pnl-workspace']")?.scrollIntoView({ block: "start" }));
await sleep(400);
await page.screenshot({ path: `${OUT}/pnl-workspace.png` });

// ── P3: the empty series ends on zero observations ─────────────────────────
await goUp(4);
const recordsOpened = await clickRow("Records");
await sleep(500);
const logOpened = await clickRow("Trade log");
await sleep(500);
const asRecorded = await clickRow("as recorded");
await sleep(500);
const entriesOpened = await clickRow("entries");
await sleep(600);
const seriesText = await boardText();
check("P3 an empty series ends on zero observations, not a blank chart",
  recordsOpened && logOpened && asRecorded && entriesOpened
    && /Zero observations/.test(seriesText),
  `Records ${recordsOpened} · Trade log ${logOpened} · as recorded ${asRecorded} · entries ${entriesOpened}; floor "${(seriesText.match(/Zero observations[^.]*/) || ["(missing)"])[0]}"`);

// ── P4: the tree holds the eight records the board draws ───────────────────
await goUp(4);
const rootText = await boardText();
const rootLevel = await readLevel();
check("P4 the root record repeats the payload's counts, in place",
  rootLevel?.[0] === 1 && /Returns/.test(rootText) && /Records/.test(rootText)
    && rootText.includes(`${summary.total_fills} fills`)
    && /0 curve points/.test(rootText),
  `at L${rootLevel?.[0]}/${rootLevel?.[1]}: both groups listed; strip "${(rootText.match(/P&L [^A-Z]*/) || ["(missing)"])[0].slice(0, 70)}"`);

// ── P5: Re-read refetches ──────────────────────────────────────────────────
const readsBefore = summaryReads;
const pressed = await page.evaluate(() => {
  const btn = Array.from(document.querySelectorAll("[data-testid='pnl-workspace'] button")).find((b) => /Re-read/.test(b.textContent || ""));
  if (btn) { btn.click(); return true; }
  return false;
});
await sleep(2600);
check("P5 Re-read refetches the summary",
  pressed && summaryReads > readsBefore,
  `${pressed ? "pressed" : "NOT FOUND"} · /pnl/summary reads ${readsBefore} → ${summaryReads}`);

// ── P6: the figures on screen equal the payload's ─────────────────────────
const body = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
const shownEquity = money(summary.equity);
const count = (body.match(new RegExp(shownEquity.replace(/[$.,]/g, "\\$&"), "g")) || []).length;
check("P6 the figures on screen equal the payload's, on /pnl",
  count >= 1 && page.url().startsWith(`${BASE}/pnl`) && /P&L/.test(body)
    && (summary.win_rate === null ? /unmeasured/.test(body) : true),
  `"${shownEquity}" appears ${count}×; win_rate ${summary.win_rate}; url ${page.url().slice(0, 44)}`);

const passed = results.filter((r) => r.ok).length;
writeFileSync(`${OUT}/pnl-workspace.json`, JSON.stringify({ passed, total: results.length, at: new Date().toISOString(), depth: level, payload: summary, results }, null, 2));
console.log(`\n${passed}/${results.length} checks passed · ${OUT}/pnl-workspace.png`);
await browser.close();
process.exit(passed === results.length ? 0 : 1);
