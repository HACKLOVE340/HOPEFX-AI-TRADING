/**
 * /pnl — does the equity badge stop claiming LIVE when its read fails?
 *
 * The page showed a literal `● LIVE $183,220.00` beside the equity headline, sourced from
 * `GET /api/pnl/summary` polled every 30s. react-query keeps the last good payload when a poll fails, so the
 * old badge asserted liveness over an arbitrarily old reading — `● LIVE` on a stale money figure (F-222).
 *
 * The repair derives the label from the read that happened (lib/pnlFreshness.ts). This proves the transition
 * the unit tests cannot: with the running deployment, the badge first states LIVE **with the age of its own
 * read**, and when `/api/pnl/summary` is made to fail from the browser, the badge stops saying LIVE, reports
 * the outage, and keeps showing the last value that succeeded rather than a zero or a fresh-looking number.
 *
 * The failure is injected at the browser, not by stopping the backend: aborting the request from the page is
 * exactly what a failing read looks like to react-query, and it leaves the rest of the deployment for the
 * other evidence in flight.
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node pnl-equity-badge-proof.mjs
 */
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";

const BASE = "http://127.0.0.1:8000", OUT = "/home/user/live-evidence";
const env = (k) => (readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp(`^${k}=(.*)$`, "m")) || [])[1]?.trim() ?? "";
if (!existsSync("/tmp/al2023/lib/libnss3.so")) { for (const n of ["al2023.tar.br","al2023.br"]) { const s = new URL(`./node_modules/@sparticuz/chromium/bin/${n}`, import.meta.url); if (existsSync(s)) { writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(s))); execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023"); break; } } }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
mkdirSync(OUT, { recursive: true });

const results = [];
const check = (name, ok, detail) => { results.push({ name, ok, detail }); console.log(`${ok ? "PASS" : "FAIL"}  ${name} — ${detail}`); };

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage","--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });

const badge = () => page.evaluate(() => {
  const el = Array.from(document.querySelectorAll('[role="status"]'))
    .find(n => /LIVE|STALE|NO FEED|SYNCING/.test(n.textContent || ""));
  return el ? { text: (el.textContent || "").trim(), title: el.getAttribute("title") || "" } : null;
});

let summaryBody = null;
page.on("response", async (res) => {
  if (res.url().includes("/api/pnl/summary") && res.ok()) summaryBody = await res.json().catch(() => null);
});
// Cards are `div`s, except the ones with a destination — those are `<a>` (React `Link`). Take the widest
// match: the card wraps the header row that also starts with the label.
const tile = (label) => page.evaluate((l) => {
  const nodes = Array.from(document.querySelectorAll("div, a"))
    .filter(n => n.firstElementChild?.textContent?.trim() === l);
  const node = nodes.sort((a, b) => (b.innerText || "").length - (a.innerText || "").length)[0];
  return node ? (node.innerText || "").replace(/\s+/g, " ").trim() : null;
}, label);

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 5 });
await Promise.all([ page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(()=>{}), page.click('button[type="submit"]') ]);
await sleep(2000);

await page.goto(`${BASE}/pnl`, { waitUntil: "domcontentloaded", timeout: 30000 });
let live = null;
for (let i = 0; i < 20 && !live; i++) { await sleep(1000); const b = await badge(); if (b && /● LIVE/.test(b.text)) live = b; }
writeFileSync(`${OUT}/pnl-equity-badge-live.png`, await page.screenshot({ type: "png" }));

const liveMoney = live ? (live.text.match(/\$[\d,]+\.\d{2}/) || [])[0] : null;
const positionsTileLive = await tile("Open Positions");
check("A1 badge states LIVE only with the age and provenance of its own read",
  !!live && /● LIVE \$[\d,]+\.\d{2} · (just now|\d+[smh] ago)$/.test(live.text)
    && /re-reads it every 30s/.test(live.title) && !/just now ago/.test(live.title),
  live ? `"${live.text}" · title="${live.title}"` : "no LIVE badge found within 20s");

// Make the summary read fail from the page, and only that read.
let aborted = 0;
await page.setRequestInterception(true);
page.on("request", (req) => {
  if (req.url().includes("/api/pnl/summary")) { aborted++; return void req.abort("failed"); }
  return void req.continue();
});

let down = null;
for (let i = 0; i < 45 && !down; i++) { await sleep(1000); const b = await badge(); if (b && /NO FEED/.test(b.text)) down = b; }
writeFileSync(`${OUT}/pnl-equity-badge-no-feed.png`, await page.screenshot({ type: "png" }));

const downMoney = down ? (down.text.match(/\$[\d,]+\.\d{2}/) || [])[0] : null;
check("A2 the badge stops claiming LIVE once the read fails", !!down && /^NO FEED · last \$[\d,]+\.\d{2} · .+$/.test(down.text) && !/LIVE/.test(down.text),
  down ? `"${down.text}" (${aborted} summary reads aborted by the browser)` : `still no NO FEED after 45s (${aborted} aborts)`);
check("A3 the outage reports the last value that succeeded, not a new one", !!downMoney && downMoney === liveMoney,
  `before=${liveMoney} after=${downMoney}`);
check("A4 the outage says which read it came from", !!down && /last value that succeeded/.test(down.title),
  down ? `title="${down.title}"` : "no title");

const positionsTile = await tile("Open Positions");
const slippageTile = await tile("Avg Slippage");
const latencyTile = await tile("Avg Latency");
const fills = summaryBody && typeof summaryBody.total_fills === "number" ? summaryBody.total_fills : null;
check("A5 the position count is settled by the read that produced it, never by the word Live",
  !!positionsTileLive && /^Open Positions \d+ updated /.test(positionsTileLive)
    && !!positionsTile && !/\bLive\b/.test(positionsTile) && /last known — the latest read failed/.test(positionsTile),
  `live tile "${positionsTileLive}" → failing tile "${positionsTile}"`);
check("A6 a per-fill average is withheld when the summary reports no fills",
  fills === 0
    ? (!!slippageTile && /—/.test(slippageTile) && /No fills yet/.test(slippageTile)
       && !!latencyTile && /—/.test(latencyTile) && /No fills yet/.test(latencyTile))
    : true,
  `total_fills=${fills}; slippage "${slippageTile}"; latency "${latencyTile}"`);

const json = { route: "/pnl", takenAt: new Date().toISOString(), abortedSummaryReads: aborted, summaryTotalFills: fills, results };
writeFileSync(`${OUT}/pnl-equity-badge-proof.json`, JSON.stringify(json, null, 2));
console.log(`\n${results.filter(r => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every(r => r.ok) ? 0 : 1);
