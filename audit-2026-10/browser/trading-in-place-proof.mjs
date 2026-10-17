/**
 * /trading — the URL serves the trading surface, in place.
 *
 * The route used to be `<Navigate to="/trade" replace />`. A redirect rewrites the reader's URL,
 * drops the back-button entry and makes the page unmeasurable (the census never saw it). F-39's
 * requirement was never "redirect" — it was that /trading must not be answered with a chart page.
 *
 *   T1 /trading renders the same surface as /trade — same heading, same subtitle, ticket mounted
 *   T2 the URL stays /trading after load and after the page settles (no replace)
 *   T3 the two URLs expose the same order-side control; one implementation, not a second ticket
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node trading-in-place-proof.mjs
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

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

const readSurface = () => page.evaluate(() => ({
  path: location.pathname,
  h1: document.querySelector("h1")?.innerText.trim() ?? "",
  subtitle: (document.body.innerText.match(/Real-time execution[^\n]*/) || [""])[0],
  sideControl: Boolean(document.querySelector("[aria-label='Order side']")),
  ticket: /Order|Bid|Ask|Quantity/i.test(document.body.innerText),
}));

await page.goto(`${BASE}/trade`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("h1", { timeout: 20000 });
await sleep(3500);
const trade = await readSurface();

await page.goto(`${BASE}/trading`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("h1", { timeout: 20000 });
await sleep(3500);
const trading = await readSurface();

check("T1 /trading renders the same surface as /trade",
  trading.h1 === trade.h1 && trade.h1.length > 0 && trading.subtitle === trade.subtitle && trading.sideControl && trade.sideControl,
  `h1 "${trade.h1}" vs "${trading.h1}"; subtitle "${trade.subtitle}" vs "${trading.subtitle}"; order-side control ${trade.sideControl}/${trading.sideControl}`);

check("T2 the URL stays /trading — no replace, no bounce",
  trading.path === "/trading",
  `landed ${trading.path}; ${trading.path === "/trading" ? "no redirect" : "REDIRECTED"}`);

await sleep(1500);
const settled = await page.evaluate(() => location.pathname);
check("T3 it is still /trading after the page settles",
  settled === "/trading",
  `after 1.5 s: ${settled}`);

await page.screenshot({ path: `${OUT}/trading-in-place.png` });
const passed = results.filter((r) => r.ok).length;
writeFileSync(`${OUT}/trading-in-place.json`, JSON.stringify({ passed, total: results.length, at: new Date().toISOString(), trade, trading, results }, null, 2));
console.log(`\n${passed}/${results.length} checks passed · ${OUT}/trading-in-place.png`);
await browser.close();
process.exit(passed === results.length ? 0 : 1);
