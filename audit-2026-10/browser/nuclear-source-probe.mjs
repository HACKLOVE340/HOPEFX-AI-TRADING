// audit-2026-10/browser/nuclear-source-probe.mjs
// ---------------------------------------------------------------------------
// "What is this page's data source doing?" — one pass, for any route of this shape.
//
// Counts websockets, counts frames per socket, lists the candle-ish API responses the page
// actually requests, and reports whether the DOM says anything about a missing feed. Written for
// `/nuclear`, where it answered the question that mattered first: the page requests no candle
// endpoint at all, and no socket was seen from the CDP side (see `nuclear-ws-probe.mjs` for the
// instrument that corrected that half).
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node nuclear-source-probe.mjs
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";
const BASE = "http://127.0.0.1:8000";
const env = (k) => (readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp(`^${k}=(.*)$`, "m")) || [])[1]?.trim() ?? "";
if (!existsSync("/tmp/al2023/lib/libnss3.so")) {
  for (const n of ["al2023.tar.br","al2023.br"]) { const s = new URL(`./node_modules/@sparticuz/chromium/bin/${n}`, import.meta.url); if (existsSync(s)) { writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(s))); execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023"); break; } }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage","--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });
const ws = [];
page.on("websocket", (s) => {
  ws.push({ url: s.url(), opened: false, frames: 0, chartState: 0, barsKeys: [], sample: null });
  const rec = ws[ws.length - 1];
  s.on("framereceived", (f) => {
    rec.frames += 1;
    const p = typeof f.payload === "string" ? f.payload : "";
    if (p.includes("chart_state")) { rec.chartState += 1; try { const j = JSON.parse(p); const bars = j?.data?.bars ?? j?.bars; if (bars && typeof bars === "object") { rec.barsKeys = Object.keys(bars); const first = Object.values(bars)[0]; rec.counts = Object.fromEntries(Object.entries(bars).map(([k,v]) => [k, Array.isArray(v) ? v.length : (v?.length ?? 'n/a')])); } if (!rec.sample) rec.sample = p.slice(0, 400); } catch { rec.sample = p.slice(0, 200); } }
  });
  s.on("framesent", (f) => { if (typeof f.payload === "string" && f.payload.length < 200 && !rec.sent) rec.sent = f.payload; });
});
const apis = [];
page.on("response", (r) => { const u = new URL(r.url()); if (u.pathname.startsWith("/api/") && /candle|ohlcv|chart|nuclear|ws|feed/i.test(u.pathname)) apis.push(`${r.status()} ${u.pathname}`); });
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 5 });
await Promise.all([ page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(()=>{}), page.click('button[type="submit"]') ]);
await sleep(2500);
await page.goto(`${BASE}/nuclear`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(20000);
console.log("websockets:", JSON.stringify(ws, null, 1));
console.log("candle-ish api responses:", apis.length ? apis.join("\n  ") : "(none)");
const dom = await page.evaluate(() => ({
  statuses: Array.from(document.querySelectorAll('[role="status"]')).map(n => (n.textContent||"").trim()).slice(0,6),
  bodyHas: /no .*(bars|candle)|offline|disconnected|reconnect/i.test(document.body.innerText),
  near: (document.body.innerText.match(/[^\n]*(bars|candles|feed|websocket|offline|reconnect)[^\n]*/gi) || []).slice(0,10),
}));
console.log("dom:", JSON.stringify(dom, null, 1));
await browser.close();
