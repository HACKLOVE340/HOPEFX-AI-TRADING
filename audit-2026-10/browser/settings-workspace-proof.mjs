/**
 * /settings — twelve stored objects as one board, and a control that acts on the page.
 *
 *   S1 the board draws all twelve sources, and its own label states the count
 *   S2 a record opens in place and states what is off (two-factor: enabled false)
 *   S3 the record's action switches the settings panel **on this page** — path stays /settings
 *   S4 the walk reaches five levels to the payload's own boolean, on /settings
 *   S5 the proof never leaves /settings
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node settings-workspace-proof.mjs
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

await page.goto(`${BASE}/settings`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='settings-workspace']", { timeout: 25000 }).catch(() => {});
await sleep(2500);

const boardText = () => page.evaluate(() => document.querySelector("[data-testid='settings-workspace']")?.innerText.replace(/\s+/g, " ") ?? "");
const pageText = () => page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
const sceneInfo = () => page.evaluate(() => {
  const board = document.querySelector("[data-testid='settings-workspace']");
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
  const board = document.querySelector("[data-testid='settings-workspace']");
  if (!board) return false;
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle);
const clickAction = (needle) => page.evaluate((m) => {
  const board = document.querySelector("[data-testid='settings-workspace']");
  const btn = Array.from(board?.querySelectorAll("button") ?? []).find((b) => (b.textContent || "").includes(m));
  if (btn) { btn.click(); return true; }
  return false;
}, needle);
const readLevel = () => page.evaluate(() => {
  const t = document.querySelector("[data-testid='settings-workspace']")?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
});
const goUp = async (times = 1) => {
  for (let i = 0; i < times; i += 1) {
    await page.evaluate(() => {
      const btn = document.querySelector("[data-testid='settings-workspace'] button[aria-label='Up one level']");
      if (btn && !btn.disabled) btn.click();
    });
    await sleep(300);
  }
};
const waitForStrip = async (needle, timeout = 12000) => {
  const started = Date.now();
  let text = await boardText();
  while (!text.includes(needle) && Date.now() - started < timeout) { await sleep(300); text = await boardText(); }
  return text;
};

// ── S1: twelve sources, drawn ───────────────────────────────────────────────
const text0 = await waitForStrip("12/12 sources");
const scene = await sceneInfo();
const sources = (text0.match(/(\d+)\/12 sources/) || [])[1];
check("S1 the board draws all twelve sources and its label states the count",
  scene.found && scene.ink > 20 && sources === "12" && /12 of 12 sources/.test(scene.label || ""),
  `canvas ink ${scene.ink}; strip "${text0.slice(0, 90)}"; label "${(scene.label || "").slice(0, 90)}"`);

// ── S2: the record states what is off ───────────────────────────────────────
const inAccess = await clickRow("Access"); await sleep(400);
const inTwoFactor = await clickRow("Two-factor"); await sleep(500);
let level = await readLevel();
let deep = await boardText();
check("S2 a record opens in place and states that two-factor is off",
  inAccess && inTwoFactor && level && level[0] >= 3 && /enabled\s+no/.test(deep) && /Two-factor is off/.test(deep),
  `Access ${inAccess} · Two-factor ${inTwoFactor} · L${level?.[0]}/${level?.[1]} · record says "${(deep.match(/Two-factor is off[^.]*\./) || ["—"])[0].slice(0, 60)}"`);

// ── S3: the control acts on this page ───────────────────────────────────────
const pressed = await clickAction("Open Security");
await sleep(900);
const afterAct = {
  path: await page.evaluate(() => location.pathname),
  search: await page.evaluate(() => location.search),
  board: await page.evaluate(() => Boolean(document.querySelector("[data-testid='settings-workspace']"))),
  body: await pageText(),
};
check("S3 the record's action switches the panel on /settings, and the board stays",
  pressed && afterAct.path === "/settings" && afterAct.search.includes("tab=security") && afterAct.board &&
    /Password, two-factor authentication, and active sessions/.test(afterAct.body),
  `pressed ${pressed} · path ${afterAct.path}${afterAct.search} · board ${afterAct.board} · panel ${/Password, two-factor authentication/.test(afterAct.body) ? "Security" : "unchanged"}`);

// ── S4: five levels to the payload's own boolean ────────────────────────────
await goUp(0);
await clickRow("Two-factor"); await sleep(300);
const raw = await clickRow("as recorded"); await sleep(400);
const field = await clickRow("enabled"); await sleep(500);
level = await readLevel();
deep = await boardText();
check("S4 the walk reaches five levels to the payload's boolean, on /settings",
  raw && field && level && level[0] >= 5 && /boolean · false/.test(deep) && page.url().startsWith(`${BASE}/settings`),
  `payload ${raw} · field ${field} · L${level?.[0]}/${level?.[1]} · "${(deep.match(/boolean · false/) || ["—"])[0]}"`);

await page.evaluate(() => document.querySelector("[data-testid='settings-workspace']")?.scrollIntoView({ block: "start" }));
await sleep(400);
await page.screenshot({ path: `${OUT}/settings-workspace.png` });

// ── S5: never left ──────────────────────────────────────────────────────────
const finalUrl = page.url();
check("S5 the proof never left /settings", finalUrl.startsWith(`${BASE}/settings`), `url ${finalUrl}`);

const passed = results.filter((r) => r.ok).length;
console.log(`\n${passed}/${results.length} checks passed · ${OUT}/settings-workspace.png`);
await browser.close();
process.exit(passed === results.length ? 0 : 1);
