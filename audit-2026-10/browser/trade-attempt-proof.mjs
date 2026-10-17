/**
 * /trade — send an order, then read its record without leaving the page.
 *
 * T1 the ticket stays on /trade: pressing Buy does not navigate anywhere
 * T2 the outcome is stated in the page, in the server's words — not "[object Object]"
 * T3 the remedy the server returned is listed as a remedy, not buried in JSON
 * T4 the decision behind the attempt is openable in place, with its gate sequence
 * T5 the deepest level is reachable from the ticket itself
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node trade-attempt-proof.mjs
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

let posted = null;
page.on("response", async (res) => {
  if (res.url().includes("/api/trading/orders") && res.request().method() === "POST") {
    posted = { status: res.status(), decision: res.headers()["x-risk-decision"] ?? null };
  }
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/trade`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(5000);
const before = page.url();

// Quantity: a tenth of a lot keeps the size gate happy so the attempt reaches routing.
const qtyId = await page.evaluate(() => {
  const el = Array.from(document.querySelectorAll("input")).find((i) => (i.id || "").endsWith("-qty"));
  if (!el) return null;
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
  setter.call(el, "0.01");
  el.dispatchEvent(new Event("input", { bubbles: true }));
  return el.id;
});
await sleep(300);

await page.evaluate(() => {
  const btn = Array.from(document.querySelectorAll("button[type='submit']")).find((b) => /Buy|Sell/i.test(b.textContent || ""));
  btn?.click();
});
await page.waitForFunction(() => /Place this order\?/.test(document.body.innerText), { timeout: 8000 }).catch(() => {});
await sleep(300);

// The confirmation restates the order; confirming is the commit. The dialog's button is the
// last one whose whole label is "Buy" — the ticket's own button reads "▲ Buy 0.01 XAU/USD".
const confirmed = await page.evaluate(() => {
  const buttons = Array.from(document.querySelectorAll("button"));
  const confirm = buttons.find((b) => (b.textContent || "").trim() === "Buy");
  confirm?.click();
  return Boolean(confirm);
});
await sleep(6000);

const after = page.url();
check("T1 the ticket stays on /trade", before === after && after.includes("/trade"), `${before} → ${after} · confirmed: ${confirmed}`);

const panel = await page.evaluate(() => {
  const section = document.querySelector("section[aria-label='What the platform did']");
  return section ? section.innerText.replace(/\s+/g, " ") : "";
});

check("T2 the outcome is stated in the page", Boolean(panel) && /Refused|Sent/.test(panel), panel.slice(0, 150) || "(no outcome panel)");
check("T3 the server's own words survive, not a stringified object",
  /stale_price|live feed|Risk check|halted|exceeds|not ready/i.test(panel) && !panel.includes("[object Object]"),
  (panel.match(/stale_price[^.]{0,120}|Risk check[^.]{0,120}|halted[^.]{0,120}/i) || ["(no specific reason)"])[0].slice(0, 160));
check("T4 the remedy is listed where a person can act on it",
  /what would change it/i.test(panel) || /Connect a live data feed/i.test(panel),
  (panel.match(/what would change it.{0,120}/i) || ["(no remedy section)"])[0].slice(0, 140));

const recordShown = /the record · \d+ levels/i.test(panel);
check("T5 the decision behind the attempt is open in place", recordShown,
  `POST ${posted?.status ?? "?"} · X-Risk-Decision ${posted?.decision ?? "absent"} · ${(panel.match(/the record · \d+ levels/i) || ["(no record)"]).slice(0, 1)}`);

let deep = null;
if (recordShown) {
  const clickRow = (m) => page.evaluate((needle) => {
    for (const ul of Array.from(document.querySelectorAll("ul"))) {
      const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(needle));
      if (btn) { btn.click(); return true; }
    }
    return false;
  }, m);
  const gateName = await page.evaluate(() => {
    const section = document.querySelector("section[aria-label='What the platform did']");
    const buttons = Array.from(section?.querySelectorAll("ul li > button") ?? []);
    const gate = buttons.find((b) => /gate|switch|risk|validation|subscription|safety/i.test(b.textContent || ""));
    if (!gate) return null;
    const name = (gate.textContent || "").trim();
    gate.click();
    return name;
  });
  await sleep(600);
  const requestStep = await page.evaluate(() => {
    const section = document.querySelector("section[aria-label='What the platform did']");
    const btn = Array.from(section?.querySelectorAll("ul li > button") ?? []).find((b) => /Against this request/.test(b.textContent || ""));
    btn?.click();
    return Boolean(btn);
  });
  await sleep(500);
  const payloadStep = await page.evaluate(() => {
    const section = document.querySelector("section[aria-label='What the platform did']");
    const btn = Array.from(section?.querySelectorAll("ul li > button") ?? []).find((b) => /as recorded/.test(b.textContent || ""));
    btn?.click();
    return Boolean(btn);
  });
  await sleep(500);
  const fieldStep = await page.evaluate(() => {
    const section = document.querySelector("section[aria-label='What the platform did']");
    const btn = Array.from(section?.querySelectorAll("ul li > button") ?? []).find((b) => /inputs_hash/.test(b.textContent || ""));
    btn?.click();
    return Boolean(btn);
  });
  await sleep(600);
  const deepest = requestStep && payloadStep && fieldStep;
  const trail = await page.evaluate(() => {
    const section = document.querySelector("section[aria-label='What the platform did']");
    return section ? section.innerText.replace(/\s+/g, " ") : "";
  });
  deep = trail.match(/L(\d+)\/(\d+)/);
  check("T6 the gate opens, and the record ends in its own payload",
    Boolean(gateName) && deepest && deep?.[1] === deep?.[2],
    `gate "${gateName ?? "(none)"}" · L${deep?.[1]}/${deep?.[2]}`);
}

await page.evaluate(() => document.querySelector("section[aria-label='What the platform did']")?.scrollIntoView({ block: "center" }));
await sleep(400);
writeFileSync(`${OUT}/trade-attempt.png`, await page.screenshot({ type: "png" }));
writeFileSync(`${OUT}/trade-attempt-proof.json`, JSON.stringify({
  route: "/trade", takenAt: new Date().toISOString(), qtyId, posted,
  outcome: panel.slice(0, 900), level: deep?.[0] ?? null, results,
}, null, 2));

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
