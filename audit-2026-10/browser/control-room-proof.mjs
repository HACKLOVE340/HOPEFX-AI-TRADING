/**
 * /master-control — the platform states whether it is armed, and why it is not.
 *
 *   C1 the board draws the seven control-plane sources and its label carries the gate's own refusal
 *   C2 the gate record opens in place: allowed no, with the paper clock's own reason
 *   C3 the walk reaches six levels to the OOS refusal text, on /master-control
 *   C4 the record's action opens the Trading Engine section **on this page**
 *   C5 the proof never leaves /master-control
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node control-room-proof.mjs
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

await page.goto(`${BASE}/master-control`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='control-room']", { timeout: 25000 }).catch(() => {});
await sleep(3000);

const boardText = () => page.evaluate(() => document.querySelector("[data-testid='control-room']")?.innerText.replace(/\s+/g, " ") ?? "");
const sceneInfo = () => page.evaluate(() => {
  const board = document.querySelector("[data-testid='control-room']");
  const c = board?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
});
const clickRow = (needle) => page.evaluate((m) => {
  const board = document.querySelector("[data-testid='control-room']");
  if (!board) return false;
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle);
const clickAction = (needle) => page.evaluate((m) => {
  const board = document.querySelector("[data-testid='control-room']");
  const btn = Array.from(board?.querySelectorAll("button") ?? []).find((b) => (b.textContent || "").includes(m));
  if (btn) { btn.click(); return true; }
  return false;
}, needle);
const readLevel = () => page.evaluate(() => {
  const t = document.querySelector("[data-testid='control-room']")?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
});
const goUp = async (times = 1) => {
  for (let i = 0; i < times; i += 1) {
    await page.evaluate(() => {
      const btn = document.querySelector("[data-testid='control-room'] button[aria-label='Up one level']");
      if (btn && !btn.disabled) btn.click();
    });
    await sleep(300);
  }
};

// ── C1: the board draws and states the refusal ─────────────────────────────
const text0 = await boardText();
const scene = await sceneInfo();
check("C1 the board draws the seven sources and carries the gate's own refusal",
  scene.found && scene.ink > 20 && /7\/7 sources/.test(text0) && /gate refused · 5\/9/.test(scene.label) && /kill switch clear/.test(scene.label),
  `ink ${scene.ink}; label "${(scene.label || "").slice(0, 120)}"`);

// ── C2: the gate record opens in place ─────────────────────────────────────
const openedGate = await clickRow("Live-trading gate");
await sleep(500);
let level = await readLevel();
let deep = await boardText();
check("C2 the gate record opens at L2 with allowed no and the paper clock's reason",
  openedGate && level && level[0] === 2 && /allowed\s+no/.test(deep) && /Paper clock incomplete/.test(deep),
  `opened ${openedGate} · L${level?.[0]}/${level?.[1]} · reason "${(deep.match(/Paper clock incomplete[^.]*\./) || ["—"])[0].slice(0, 70)}"`);

// ── C3: six levels to the OOS refusal ──────────────────────────────────────
const raw = await clickRow("as recorded"); await sleep(400);
const checksNode = await clickRow("checks"); await sleep(400);
const oos = await clickRow("oos_accuracy"); await sleep(400);
const message = await clickRow("message"); await sleep(500);
level = await readLevel();
deep = await boardText();
check("C3 the walk reaches six levels to the OOS refusal text, on /master-control",
  raw && checksNode && oos && message && level && level[0] >= 6 && /OOS accuracy 0\.573 < threshold 0\.600/.test(deep),
  `payload ${raw} · checks ${checksNode} · oos_accuracy ${oos} · message ${message} · L${level?.[0]}/${level?.[1]}`);

// ── C4: the action acts on this page ───────────────────────────────────────
await goUp(4);
await clickRow("Live-trading gate"); await sleep(400);
const pressed = await clickAction("Open Trading Engine");
await sleep(1200);
const after = {
  path: await page.evaluate(() => location.pathname),
  search: await page.evaluate(() => location.search),
  board: await page.evaluate(() => Boolean(document.querySelector("[data-testid='control-room']"))),
  body: await page.evaluate(() => document.body.innerText.replace(/\s+/g, " ")),
};
check("C4 the record's action opens the Trading Engine section on this page",
  pressed && after.path === "/master-control" && /section=trading-engine/.test(after.search) && after.board && /Trading Engine/.test(after.body),
  `pressed ${pressed} · ${after.path}${after.search} · board ${after.board}`);

await page.evaluate(() => document.querySelector("[data-testid='control-room']")?.scrollIntoView({ block: "start" }));
await sleep(400);
await page.screenshot({ path: `${OUT}/control-room.png` });

// ── C5: never left ─────────────────────────────────────────────────────────
const finalUrl = page.url();
check("C5 the proof never left /master-control", finalUrl.startsWith(`${BASE}/master-control`), `url ${finalUrl}`);

const passed = results.filter((r) => r.ok).length;
console.log(`\n${passed}/${results.length} checks passed · ${OUT}/control-room.png`);
await browser.close();
process.exit(passed === results.length ? 0 : 1);
