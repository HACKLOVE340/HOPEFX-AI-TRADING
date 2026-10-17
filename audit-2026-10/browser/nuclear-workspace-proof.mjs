/**
 * `/nuclear` — the two risk figures, as records, and the chart that has nothing to draw.
 *
 *   N1 the board draws and its own sentence names both feeds and refuses an edge
 *   N2 World monitor → event → as recorded → risk reaches the payload's own number, on /nuclear
 *   N3 the empty chart says which half is missing instead of showing a black rectangle
 *   N4 the board holds no control that could arm, release or send an order
 *   N5 the URL never leaves /nuclear while drilling
 *   N6 the board's world-monitor figure equals the assessment payload's own score
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node nuclear-workspace-proof.mjs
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

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/nuclear`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='nuclear-workspace'] canvas[role='application']", { timeout: 25000 });
await sleep(2500);

const boardText = () => page.evaluate(() => document.querySelector("[data-testid='nuclear-workspace']")?.innerText.replace(/\s+/g, " ") ?? "");
const sceneInfo = () => page.evaluate(() => {
  const board = document.querySelector("[data-testid='nuclear-workspace']");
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
  const t = document.querySelector("[data-testid='nuclear-workspace']")?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
});
const clickRow = (needle, prefix = false) => page.evaluate((m, start) => {
  const board = document.querySelector("[data-testid='nuclear-workspace']");
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const rows = Array.from(ul.querySelectorAll("li > button"));
    const btn = (start ? rows.find((b) => (b.textContent || "").trim().startsWith(m)) : null)
      ?? rows.find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle, prefix);

// ── N1: the board draws, and its sentence carries both feeds ────────────────
const scene = await waitForInk(60);
const text0 = await boardText();
const wanted = [
  /supervisor \d+\/10/.test(scene.label),
  /world monitor \d+\/100/.test(scene.label),
  /No edge is drawn/.test(scene.label),
];
check("N1 the board names both risk feeds and refuses an edge",
  scene.found && scene.ink > 60 && wanted.every(Boolean) && /UNMEASURED|no gauge/.test(text0),
  `ink ${scene.ink}; label "${(scene.label || "").slice(0, 120)}"`);

// The payload the right-hand panel uses; the board reads the same endpoint.
const assessment = await page.evaluate(async () => (await fetch("/api/news/geopolitical/assessment", { credentials: "include" })).json());
const score = Number(assessment?.global_risk_score);

// ── N2: five levels to the event's own risk score ───────────────────────────
const steps = [];
const note = (step, ok) => steps.push(`${ok ? "✓" : "✗"} ${step}`);
const firstEvent = assessment?.key_events?.[0]?.title ?? null;
note("World monitor", await clickRow("World monitor")); await sleep(400);
note(firstEvent ? firstEvent.slice(0, 22) : "event (none published)", firstEvent ? await clickRow(firstEvent.slice(0, 22)) : true); await sleep(400);
note("as recorded", await clickRow("as recorded")); await sleep(450);
note("risk", await clickRow("risk", true)); await sleep(500);
const level = await readLevel();
const deep = await boardText();
check("N2 World monitor → event → as recorded → risk reaches the payload's own number, on /nuclear",
  level !== null && level[0] >= 5 && /number ·/.test(deep) && new RegExp(`\\b${score}\\b`).test(deep) && page.url().endsWith("/nuclear"),
  `${steps.join(" · ")} · L${level?.[0]}/${level?.[1]} · payload score ${score} · url ${page.url()}`);

await page.screenshot({ path: `${OUT}/nuclear-workspace.png` });

// ── N3: the empty chart states itself ───────────────────────────────────────
const empty = await page.evaluate(() => {
  const el = document.querySelector("[data-testid='chart-empty-state']");
  return el ? el.innerText.replace(/\s+/g, " ") : null;
});
// The socket is live: the board's count and the overlay's count are read seconds apart, so the
// check is that the overlay carries a count at all — not that two live reads are equal.
check("N3 the empty chart says which half is missing",
  Boolean(empty) && /No candles/.test(empty) && /no price or OHLCV/.test(empty)
    && /\d+ status snapshot/.test(empty) && /stays empty rather than/.test(empty),
  empty ? `"${empty.slice(0, 130)}…"` : "empty state absent");

// The empty chart sits below the board's fold; capture it on its own so the evidence shows what
// the page says where the candles would be.
// A taller viewport rather than a scroll: the board and the chart must both be in frame, and
// `scrollIntoView` inside the page's own scroller moved the whole dashboard out of the shot.
await page.setViewport({ width: 1680, height: 1700 });
await sleep(700);
await page.screenshot({ path: `${OUT}/nuclear-empty-chart.png` });

// ── N4: nothing on the board can move an order ─────────────────────────────
const dangerous = await page.evaluate(() => {
  const board = document.querySelector("[data-testid='nuclear-workspace']");
  return Array.from(board.querySelectorAll("button")).map((b) => (b.textContent || b.getAttribute("aria-label") || "").trim())
    .filter((t) => /^(buy|sell|close|arm|release|place order|resume trading)/i.test(t));
});
check("N4 the board holds no order or arming control", dangerous.length === 0,
  dangerous.length ? `found: ${dangerous.slice(0, 4).join(", ")}` : "no buy/sell/close/arm/release control in the board");

// ── N5: the walk stayed on the page ────────────────────────────────────────
check("N5 the proof never left /nuclear", page.url().replace(BASE, "") === "/nuclear", `url ${page.url()}`);

// ── N6: the board's figure equals the endpoint's ───────────────────────────
const boardNumbers = text0.match(/world monitor score (\d+|—)/i);
check("N6 the board's world-monitor score is the payload's own",
  Number.isFinite(score) && boardNumbers !== null && Number(boardNumbers[1]) === score,
  `payload ${score}; board "${boardNumbers?.[1] ?? "not shown"}"`);

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} checks passed · ${OUT}/nuclear-workspace.png`);
writeFileSync(`${OUT}/nuclear-workspace.json`, JSON.stringify({ at: new Date().toISOString(), url: page.url(), score, results }, null, 2));
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
