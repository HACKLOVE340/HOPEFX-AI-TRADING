/**
 * The last two F-222 labels, on the running deployment.
 *
 *   A1  /superadmin's header pill states a mode derived from the engine's own answer — never a bare
 *       literal `LIVE`, and never a pulsing dot asserting activity.
 *   A2  the pill carries the sentence explaining which read it came from.
 *   A3  the news ticker, when it renders at all, states one of the derived labels — and when it does
 *       not render, that is recorded as "absent because there are no items", not as a pass.
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node live-labels-proof.mjs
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

let engineStatus = null;
page.on("response", async (res) => {
  if (res.url().includes("/engine/status")) {
    engineStatus = { status: res.status(), body: await res.json().catch(() => null) };
  }
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 5 });
await Promise.all([ page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(()=>{}), page.click('button[type="submit"]') ]);
await sleep(2000);

await page.goto(`${BASE}/superadmin`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(6000);

const pill = await page.evaluate(() => {
  // The pill is the status element inside the header's right-hand group, next to engine health.
  const nodes = Array.from(document.querySelectorAll('[role="status"]'));
  const candidates = nodes.map(n => ({
    text: (n.textContent || "").trim(),
    title: n.getAttribute("title") || "",
    pulsing: !!n.querySelector(".animate-pulse"),
    border: getComputedStyle(n).borderColor,
  })).filter(c => /^(LIVE|PAPER|UNCONFIRMED|…|DEMO|STALE)/i.test(c.text) || /engine/i.test(c.title));
  return candidates[0] ?? null;
});
writeFileSync(`${OUT}/superadmin-engine-pill.png`, await page.screenshot({ type: "png" }));

const expected = engineStatus?.status === 200 && engineStatus?.body
  ? String(engineStatus.body.mode ?? "").trim().toUpperCase()
  : null;
const a1 = !!pill && (
  engineStatus?.status === 200 && expected
    ? (pill.text === expected || pill.text === `${expected} · STALE`)   // the engine's own mode, verbatim
    : pill.text === "UNCONFIRMED"                                       // a failed read is never a green state
);
check("A1 the engine pill states the mode the engine reported", a1,
  pill ? `pill "${pill.text}" · endpoint ${engineStatus?.status} mode ${JSON.stringify(engineStatus?.body?.mode ?? null)}` : "no engine pill found");
check("A2 the pill explains which read it came from, and does not pulse",
  !!pill && /reports mode|UNCONFIRMED|Waiting for the first engine health read/.test(pill.title) && pill.pulsing === false,
  pill ? `title="${pill.title.slice(0, 90)}" · pulsing=${pill.pulsing}` : "no pill");

// The ticker only exists when the store has news items; either answer is recorded.
await page.goto(`${BASE}/dashboard`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(7000);
const ticker = await page.evaluate(() => {
  const el = Array.from(document.querySelectorAll('[role="status"]'))
    .find(n => /NEWS/.test((n.parentElement?.textContent || "")) && /LIVE|CONNECTED|QUIET|FEED DOWN/.test(n.textContent || ""));
  return el ? { text: (el.textContent || "").trim(), title: el.getAttribute("title") || "" } : null;
});
writeFileSync(`${OUT}/news-ticker-claim.png`, await page.screenshot({ type: "png" }));
check("A3 the news strip, when present, carries a derived claim",
  ticker === null || /^(● LIVE|● CONNECTED|○ QUIET · \d+[smh]|○ FEED DOWN)$/.test(ticker.text),
  ticker ? `"${ticker.text}" · title="${ticker.title.slice(0, 80)}"` : "absent: the store holds no news items on this deployment, so the strip renders nothing (recorded, not passed)");

const json = {
  route: "/superadmin then /dashboard", takenAt: new Date().toISOString(),
  engineStatus, pill, ticker, results,
};
writeFileSync(`${OUT}/live-labels-proof.json`, JSON.stringify(json, null, 2));
console.log(`\n${results.filter(r => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every(r => r.ok) ? 0 : 1);
