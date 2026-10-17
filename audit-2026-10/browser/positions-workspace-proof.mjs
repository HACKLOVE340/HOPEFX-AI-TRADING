/**
 * /portfolio — the open book as records.
 *
 * B1  the workspace renders on the portfolio page with a canvas that has ink
 * B2  clicking a position opens its record without leaving /portfolio
 * B3  one more click reaches "Protective orders", and the leaf states the exposure
 * B4  the "N of M without a stop" count equals what the positions payload says
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node positions-workspace-proof.mjs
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
await page.setViewport({ width: 1600, height: 1100 });

let positionsPayload = null;
page.on("response", async (res) => {
  if (res.url().includes("/api/trading/positions")) positionsPayload = await res.json().catch(() => null);
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/portfolio`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(6000);

const canvas = await page.evaluate(() => {
  const c = document.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  const ctx = c.getContext("2d");
  let ink = 0;
  try {
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) ink += 1;
  } catch (e) { return { found: true, ink: -1, err: String(e) }; }
  return { found: true, ink, w: c.width, h: c.height, label: c.getAttribute("aria-label") || "" };
});

const rows = positionsPayload?.positions ?? [];
// An empty book is a legitimate state; the proof records it rather than pretending to click.
if (rows.length === 0) {
  // An empty book draws the stated empty state instead of a canvas — by design. The honest
  // assertion is that the workspace is present and says which kind of empty this is, not that a
  // canvas exists where the component deliberately draws none.
  const emptyState = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " ").match(/No open positions[^.]*\./i)?.[0] ?? null);
  check("B1 the workspace renders its empty state, truthfully",
    Boolean(emptyState) && !canvas.found,
    `canvas present: ${canvas.found}; empty state: "${emptyState ?? "(none)"}"; payload unmeasured: ${JSON.stringify(positionsPayload?.unmeasured ?? null)}`);
  const reason = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " ").match(/No open positions[^.]*\.|empty book[^.]*/i)?.[0] ?? null);
  check("B2 an empty book says so on the page", Boolean(reason), reason ?? "no empty-book statement found");
  writeFileSync(`${OUT}/positions-workspace-proof.json`, JSON.stringify({ route: "/portfolio", takenAt: new Date().toISOString(), empty: true, payload: positionsPayload, canvas, results }, null, 2));
  console.log(`\n${results.filter((r) => r.ok).length}/${results.length} PASS (empty book)`);
  await browser.close();
  process.exit(results.every((r) => r.ok) ? 0 : 1);
}

check("B1 the workspace draws the book", Boolean(canvas.found && canvas.ink > 50), `canvas ${canvas.w}×${canvas.h}, ${canvas.ink} sampled pixels carry ink; "${(canvas.label || "").slice(0, 70)}"`);

const clickFirst = () => page.evaluate(() => {
  for (const ul of Array.from(document.querySelectorAll("ul"))) {
    const btn = ul.querySelector("li > button");
    if (btn) { const t = (btn.textContent || "").trim(); btn.click(); return t; }
  }
  return null;
});

const first = await clickFirst();
await sleep(800);
const second = await clickFirst();
await sleep(800);
const third = await clickFirst();
await sleep(800);

const body = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
const level = (body.match(/L(\d+)\/(\d+)/) || []).slice(1).map(Number);
check("B2/B3 a position opens its record, and its prices open the protection",
  page.url().includes("/portfolio") && level[0] >= 3 && /Protective orders/.test(body),
  `opened ${JSON.stringify([first, second, third])} · L${level[0]}/${level[1]} · url ${page.url().slice(0, 70)}`);

const exposure = body.match(/No stop and no target are attached[^.]*\./);
const heldLevels = body.match(/(The broker holds these levels[^.]*\.)/);
check("B4 the protection leaf states the exposure", Boolean(exposure || heldLevels), (exposure || heldLevels || ["(none found)"])[0].slice(0, 120));

const unprotected = rows.filter((p) => !p.stop_loss).length;
check("B5 the 'without a stop' count equals the payload",
  body.includes(`${unprotected} of ${rows.length} without a stop`),
  `payload: ${unprotected} of ${rows.length}; looked for "${unprotected} of ${rows.length} without a stop"`);

await page.evaluate(() => document.querySelector("canvas[role='application']")?.scrollIntoView({ block: "center" }));
await sleep(400);
writeFileSync(`${OUT}/portfolio-positions-workspace.png`, await page.screenshot({ type: "png" }));
writeFileSync(`${OUT}/positions-workspace-proof.json`, JSON.stringify({
  route: "/portfolio", takenAt: new Date().toISOString(),
  payload: { positions: rows.length, unprotected },
  rendered: { opened: [first, second, third], level, body: body.slice(0, 600) },
  results,
}, null, 2));

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
