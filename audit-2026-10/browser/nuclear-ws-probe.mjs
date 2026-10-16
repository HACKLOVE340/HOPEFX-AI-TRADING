// audit-2026-10/browser/nuclear-ws-probe.mjs
// ---------------------------------------------------------------------------
// The instrument that found F-217, kept so the next person can repeat it.
//
// The first attempt used `page.on('websocket')` and reported that `/nuclear` opened **no
// socket at all** — which would have meant the page was fabricating its data. It is not:
// CDP's websocket events missed it. This version patches `window.WebSocket` through
// `page.evaluateOnNewDocument` **before the app's own scripts run**, so every construction,
// `open`, `error` and `close` is recorded by the page itself. With it, `/nuclear` was measured
// opening `ws://127.0.0.1:8000/ws/nuclear` (event `open`) while the server sent a status
// snapshot every two seconds that the page discarded unread — and its own bar said LIVE.
//
// It also reads the bar's text, the store handle (absent — this build exposes none) and the
// console errors, which is how the 503s and `ERR_CONNECTION_CLOSED` entries on this route
// were separated from the socket question.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node nuclear-ws-probe.mjs
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";
const BASE = "http://127.0.0.1:8000";
const env = (k) => (readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp(`^${k}=(.*)$`, "m")) || [])[1]?.trim() ?? "";
if (!existsSync("/tmp/al2023/lib/libnss3.so")) { for (const n of ["al2023.tar.br","al2023.br"]) { const s = new URL(`./node_modules/@sparticuz/chromium/bin/${n}`, import.meta.url); if (existsSync(s)) { writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(s))); execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023"); break; } } }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage","--disable-gpu"] });
const page = await browser.newPage();
await page.evaluateOnNewDocument(() => {
  window.__wsLog = [];
  const Native = window.WebSocket;
  const Patched = function (url, protocols) {
    const rec = { url: String(url), created: Date.now(), events: [] };
    window.__wsLog.push(rec);
    const ws = protocols === undefined ? new Native(url) : new Native(url, protocols);
    ws.addEventListener("open", () => rec.events.push("open"));
    ws.addEventListener("error", () => rec.events.push("error"));
    ws.addEventListener("close", (e) => rec.events.push(`close:${e.code}`));
    return ws;
  };
  Patched.prototype = Native.prototype;
  Object.assign(Patched, { CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3 });
  window.WebSocket = Patched;
});
page.on("console", (m) => { if (m.type() === "error") console.log("  console.error:", m.text().slice(0, 160)); });
await page.setViewport({ width: 1440, height: 900 });
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 5 });
await Promise.all([ page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(()=>{}), page.click('button[type="submit"]') ]);
await sleep(2000);
console.log("ws constructions after login:", JSON.stringify(await page.evaluate(() => window.__wsLog.map(r => ({ url: r.url, events: r.events })))));
await page.evaluate(() => { window.__wsLog = []; });
await page.goto(`${BASE}/nuclear`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(14000);
console.log("ws constructions on /nuclear:", JSON.stringify(await page.evaluate(() => window.__wsLog.map(r => ({ url: r.url, events: r.events }))), null, 1));
console.log("nuclear store state:", JSON.stringify(await page.evaluate(() => {
  const s = window.__nuclearStore ? window.__nuclearStore.getState() : null;
  if (!s) return "(no handle)";
  return { wsStatus: s.wsStatus, bars1m: s.bars1m.length, bars5m: s.bars5m.length, bars1h: s.bars1h.length, price: s.price, lastUpdate: s.lastUpdate, activeTimeframe: s.activeTimeframe };
})));
// what does the page paint for its own status text?
console.log("status text:", JSON.stringify(await page.evaluate(() => {
  const all = Array.from(document.querySelectorAll('*')).filter(e => e.children.length === 0 && /WS|LIVE|OFFLINE|CONNECT/i.test(e.textContent || ""));
  return all.map(e => ({ tag: e.tagName, cls: e.className?.toString().slice(0,40), text: (e.textContent||"").trim().slice(0,60) })).slice(0, 10);
})));
// and where does it come from in the bundle?
console.log("title attr on the ws pill:", JSON.stringify(await page.evaluate(() => {
  const el = Array.from(document.querySelectorAll('*')).find(e => /NUCLEAR WS/i.test(e.textContent || ""));
  if (!el) return null;
  const box = el.closest('[title]');
  return { text: (el.textContent||"").trim().slice(0,80), title: box ? box.getAttribute("title") : null, classes: el.className?.toString().slice(0,60) };
})));
await browser.close();
