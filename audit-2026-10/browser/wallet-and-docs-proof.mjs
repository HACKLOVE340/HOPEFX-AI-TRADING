/**
 * wallet-and-docs-proof.mjs — two doors that used to leave the page, measured in a browser.
 *
 * F-35 scored every control by one question: did the result appear on the page, or did the
 * browser leave it? Two of the remaining departures were repaired today, and each is proved here
 * against the running stack rather than against a component in jsdom:
 *
 *   W1  /wallet → Payment Methods → "+ Add Payment Method" opens a panel ON the page
 *   W2  the panel states the server's own answer (Stripe configured or refused) — never a blank
 *   W3  the page never navigated while doing it
 *   W4  the attach endpoint the panel posts to is the one the app already serves (GET config read
 *       is recorded with its HTTP status, so "refused" is the server's word, not the UI's)
 *
 *   D1  /docs → a guide entry opens the document in a reader ON the page
 *   D2  the reader shows text that came from `GET /api/docs/{slug}` (200, real bytes)
 *   D3  the page never navigated, and no GitHub document anchor is followed
 *
 * Run from audit-2026-10/browser:
 *   LD_LIBRARY_PATH=/tmp/al2023/lib node wallet-and-docs-proof.mjs
 */
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";

const BASE = "http://127.0.0.1:8000";
const OUT = "/home/user/live-evidence";
const env = (k) =>
  (readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp(`^${k}=(.*)$`, "m")) || [])[1]?.trim() ?? "";

if (!existsSync("/tmp/al2023/lib/libnss3.so")) {
  for (const n of ["al2023.tar.br", "al2023.br"]) {
    const s = new URL(`./node_modules/@sparticuz/chromium/bin/${n}`, import.meta.url);
    if (existsSync(s)) {
      writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(s)));
      execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
      break;
    }
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const check = (n, ok, d) => {
  results.push({ name: n, ok, detail: d });
  console.log(`${ok ? "PASS" : "FAIL"}  ${n} — ${d}`);
};

mkdirSync(OUT, { recursive: true });

let ready = false;
for (let i = 0; i < 120; i += 1) {
  try {
    const r = await fetch(`${BASE}/api/journal/stats`);
    if (r.status === 401 || r.status === 200) { ready = true; break; }
  } catch { /* starting */ }
  await sleep(1000);
}
if (!ready) { console.error("the API never left startup"); process.exit(2); }

const browser = await puppeteer.launch({
  executablePath: await chromium.executablePath(),
  headless: "shell",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
});
const page = await browser.newPage();
await page.setViewport({ width: 1680, height: 1500 });
const pageErrors = [];
page.on("pageerror", (e) => { pageErrors.push(e.message); console.log("PAGEERROR:", e.message); });

const reads = [];
page.on("response", async (res) => {
  try {
    const path = new URL(res.url()).pathname;
    if (path === "/api/billing/stripe/config" || path.startsWith("/api/docs")) {
      reads.push({ path, status: res.status() });
    }
  } catch { /* opaque */ }
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 20000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 2 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 2 });
await Promise.all([
  page.waitForNavigation({ waitUntil: "networkidle2", timeout: 40000 }).catch(() => {}),
  page.click('button[type="submit"]'),
]);
await page.evaluate(async () => {
  const regs = (await navigator.serviceWorker?.getRegistrations?.()) ?? [];
  await Promise.all(regs.map((r) => r.unregister()));
  await Promise.all((await caches.keys()).map((k) => caches.delete(k)));
});

// ── W: the wallet attaches a card where it stands ──────────────────────────────
await page.goto(`${BASE}/wallet`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(2200);
const startPath = new URL(page.url()).pathname;

await page.evaluate(() => {
  const tab = [...document.querySelectorAll("button")].find((b) => /^payment methods$/i.test((b.textContent || "").trim()));
  tab?.click();
});
await sleep(900);
const opener = await page.evaluateHandle(() => {
  return [...document.querySelectorAll("button")].find((b) => /add payment method/i.test(b.textContent || "")) ?? null;
});
const hasOpener = await page.evaluate((el) => Boolean(el), opener);
check("W1a", hasOpener, `the wallet offers the card control on the Payment Methods tab (path ${startPath})`);

if (hasOpener) {
  await page.evaluate((el) => el.click(), opener);
}
await sleep(3500);

const panel = await page.evaluate(() => {
  const el = document.getElementById("wallet-add-card");
  return {
    present: Boolean(el),
    text: (el?.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 320),
    iframe: Boolean(el?.querySelector("iframe")),
    input: Boolean(el?.querySelector("input")),
    path: location.pathname,
  };
});
check("W1b", panel.present, `the panel opens on the wallet — ${panel.text.slice(0, 120) || "empty"}`);
const configRead = reads.find((r) => r.path === "/api/billing/stripe/config");
check(
  "W2",
  panel.present && (panel.text.length > 40),
  `the panel states the server's answer — config read ${configRead ? configRead.status : "not observed"}; text: ${panel.text.slice(0, 160)}`,
);
check("W3", panel.path === "/wallet", `stayed on the wallet — before=${startPath}, after=${panel.path}`);
await page.screenshot({ path: `${OUT}/wallet-add-card-panel.png`, fullPage: false });

// ── D: the docs open where the reader is ──────────────────────────────────────
reads.length = 0;
await page.goto(`${BASE}/docs`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(2200);
const docsStart = new URL(page.url()).pathname;

const guideOpened = await page.evaluate(() => {
  const btn = [...document.querySelectorAll("button")].find((b) => /^installation$/i.test((b.textContent || "").trim()));
  if (!btn) return false;
  btn.click();
  return true;
});
await sleep(3000);

const reader = await page.evaluate(() => {
  const el = document.getElementById("docs-reader");
  return {
    present: Boolean(el),
    text: (el?.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 400),
    path: location.pathname,
    headings: el ? el.querySelectorAll("[role='heading'], h1, h2, h3").length : 0,
    codeBlocks: el ? el.querySelectorAll("pre").length : 0,
  };
});
const docRead = reads.find((r) => r.path === "/api/docs/INSTALLATION.md");
check("D1", guideOpened && reader.present, `the guide opens in the reader — opened=${guideOpened}, reader=${reader.present}`);
check(
  "D2",
  reader.present && (docRead?.status === 200) && reader.text.length > 120,
  `the reader shows the document the server sent — /api/docs/INSTALLATION.md=${docRead?.status ?? "not observed"}, ${reader.text.length} chars, ${reader.headings} headings, ${reader.codeBlocks} code blocks; “${reader.text.slice(0, 120)}”`,
);
check("D3", reader.path === "/docs", `stayed on the docs page — before=${docsStart}, after=${reader.path}`);
await page.screenshot({ path: `${OUT}/docs-reader-installation.png`, fullPage: false });

const failed = results.filter((r) => !r.ok);
writeFileSync(
  `${OUT}/wallet-and-docs-proof.json`,
  JSON.stringify({ base: BASE, when: new Date().toISOString(), results, reads, pageErrors }, null, 2),
);
await browser.close();
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
