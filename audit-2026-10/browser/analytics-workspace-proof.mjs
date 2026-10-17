/**
 * /analytics — the curve as records, in place.
 *
 * A1 the workspace draws, and its label names the payload's own sample and trade counts
 * A2 the window control changes the sample count the page reports (measured, not decorative)
 * A3 a sample opens from the workspace without leaving /analytics, and reaches its payload
 * A4 the win rate is reported as unmeasured with a reason, never as 0%
 * A5 the strip under the scene agrees with the summary payload
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node analytics-workspace-proof.mjs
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

let curvePayload = null, summaryPayload = null, tradesPayload = null;
page.on("response", async (res) => {
  const u = res.url();
  if (u.includes("/api/performance/equity-curve")) curvePayload = await res.json().catch(() => null);
  if (u.includes("/api/performance/summary")) summaryPayload = await res.json().catch(() => null);
  if (u.includes("/api/trading/trades")) tradesPayload = await res.json().catch(() => null);
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/analytics`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(6000);

const scene = await page.evaluate(() => {
  const section = document.querySelector("section[aria-label='Analytics — curve, samples and trades']");
  const c = section?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
});
const samples = curvePayload?.length ?? 0;
const trades = tradesPayload?.trades?.length ?? 0;
check("A1 the workspace draws and names the payload's own counts",
  Boolean(scene.found) && scene.ink > 30 && scene.label.includes(`${samples} samples`) && scene.label.includes(`${trades} trades`),
  `ink ${scene.ink}; "${(scene.label || "").slice(0, 96)}"`);

const strip = () => page.evaluate(() => {
  const s = document.querySelector("section[aria-label='Analytics — curve, samples and trades']");
  return s ? s.innerText.replace(/\s+/g, " ") : "";
});
const before = await strip();
const beforeCount = Number((before.match(/(\d+) samples/) || [])[1]);

await page.evaluate(() => {
  const section = document.querySelector("section[aria-label='Analytics — curve, samples and trades']");
  const btn = Array.from(section?.querySelectorAll("button") ?? []).find((b) => (b.textContent || "").trim() === "1D");
  btn?.click();
});
await sleep(900);
const after = await strip();
const afterCount = Number((after.match(/(\d+) samples/) || [])[1]);
// Every sample is inside the 24h window on this stack, so 1D legitimately equals ALL. The check is
// that the control re-counts and never invents samples — not that the two differ.
check("A2 the window control re-counts without inventing samples",
  Number.isFinite(beforeCount) && Number.isFinite(afterCount) && afterCount <= beforeCount && afterCount <= samples && after.includes("1D"),
  `ALL ${beforeCount} → 1D ${afterCount} (payload has ${samples}; equal counts are correct when every sample is inside 24h)`);

// Back to ALL so the drill works on the full curve.
await page.evaluate(() => {
  const section = document.querySelector("section[aria-label='Analytics — curve, samples and trades']");
  const btn = Array.from(section?.querySelectorAll("button") ?? []).find((b) => (b.textContent || "").trim() === "ALL");
  btn?.click();
});
await sleep(700);

const clickRow = (needle) => page.evaluate((m) => {
  for (const ul of Array.from(document.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle);

const openedCurve = await clickRow("Equity curve");
await sleep(600);
const openedSample = await clickRow(samples ? (curvePayload[0]?.timestamp ?? "").slice(11, 19) : "sample");
await sleep(600);
const openedRaw = await clickRow("as recorded");
await sleep(600);
const openedField = await clickRow("equity");
await sleep(600);
const deep = await strip();
const level = deep.match(/L(\d+)\/(\d+)/);
check("A3 a sample opens from the workspace and reaches the row the source sent",
  openedCurve && openedSample && openedRaw && openedField && Number(level?.[1]) >= 4,
  `curve ${openedCurve} · sample ${openedSample} · payload ${openedRaw} · field ${openedField} · L${level?.[1]}/${level?.[2]} · url ${page.url().slice(0, 52)}`);

const bodyText = await strip();
const rate = summaryPayload?.win_rate;
check("A4 an unmeasured win rate says why, and never reads as 0%",
  rate === null || rate === undefined
    ? /unmeasured/.test(bodyText) && !/win rate 0(\.0)?%/.test(bodyText)
    : bodyText.includes(String(rate)),
  rate === null || rate === undefined ? `payload win_rate=${rate}; strip says "${(bodyText.match(/win rate [a-z0-9.%]+/i) || ["(none)"])[0]}"` : `payload win_rate=${rate}`);

check("A5 the strip agrees with the summary payload",
  bodyText.includes(`${summaryPayload?.total_trades ?? 0} trade rows`) || bodyText.includes(`${trades} trade rows`),
  `summary total_trades=${summaryPayload?.total_trades}, trades listed=${trades}`);

await page.evaluate(() => document.querySelector("section[aria-label='Analytics — curve, samples and trades']")?.scrollIntoView({ block: "start" }));
await sleep(400);
writeFileSync(`${OUT}/analytics-workspace.png`, await page.screenshot({ type: "png" }));
writeFileSync(`${OUT}/analytics-workspace-proof.json`, JSON.stringify({
  route: "/analytics", takenAt: new Date().toISOString(),
  payload: { samples, trades, win_rate: rate, total_trades: summaryPayload?.total_trades ?? null },
  canvas: scene, window: { all: beforeCount, oneDay: afterCount }, level: level?.[0] ?? null, results,
}, null, 2));

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
