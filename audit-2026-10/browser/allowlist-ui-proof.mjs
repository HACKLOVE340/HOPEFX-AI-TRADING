// audit-2026-10/browser/allowlist-ui-proof.mjs
// ---------------------------------------------------------------------------
// DEFECT 3, the user-facing half. The instrument allowlist was repaired and
// re-probed over HTTP (`/home/user/live-evidence/allowlist-live-2026-10-16.txt`),
// but the place the user met the defect is the chart's instrument picker: it
// offered nine instruments the API then refused.
//
// This proves the repaired path where the user walks it:
//   1. signs in through the app's own form;
//   2. opens /ai-chart;
//   3. chooses one of the nine previously-refused instruments (XAG/USD) with the
//      app's own <select title="Select instrument"> — a real change event, not a
//      store poke;
//   4. records the request the page makes, the status the server answers, and
//      the page's own visible reaction;
//   5. repeats with XAU/USD as the control that was never refused.
//
// What it does NOT claim: that candles exist. No feed is configured here, so the
// honest answer for every instrument is 503 `ohlcv_unavailable` — which is a
// permitted instrument with no data, a different answer from a refusal.
//
// Usage (needs the API up and frontend/node_modules built):
//   LD_LIBRARY_PATH=/tmp/al2023/lib node allowlist-ui-proof.mjs
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const OUT_DIR = process.env.OUT_DIR ?? "/home/user/live-evidence";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 9000);

/** The nine the API used to refuse with 400, in the picker's own spelling. */
const PREVIOUSLY_REFUSED = ["XAG/USD", "NZD/USD", "USD/CAD", "US30", "US500", "NAS100", "USOIL", "UKOIL", "XPT/USD"];
const CONTROL = "XAU/USD";
const SELECTOR = 'select[title="Select instrument"]';

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}

function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  // The archive's name moved between chromium releases (`al2023.br` in the version
  // the older harnesses were written against, `al2023.tar.br` in the one installed
  // here). Accept either rather than pin the harness to one package version.
  for (const name of ["al2023.tar.br", "al2023.br"]) {
    const src = new URL(`./node_modules/@sparticuz/chromium/bin/${name}`, import.meta.url);
    if (!existsSync(src)) continue;
    writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
    execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
    return;
  }
  throw new Error("no al2023 archive in node_modules/@sparticuz/chromium/bin — run npm install there");
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  unpackIfNeeded();
  mkdirSync(OUT_DIR, { recursive: true });
  const PASSWORD = envValue("BOOTSTRAP_SUPERADMIN_PASSWORD");
  if (!PASSWORD) throw new Error("BOOTSTRAP_SUPERADMIN_PASSWORD missing from .env");

  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: "shell",
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
  });

  const calls = [];
  const rows = [];
  let options = [];
  let target = "";

  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    page.on("request", (r) => {
      if (r.url().includes("/ohlcv/")) calls.push({ kind: "request", url: r.url(), method: r.method() });
    });
    page.on("response", (r) => {
      if (r.url().includes("/ohlcv/")) calls.push({ kind: "response", url: r.url(), status: r.status() });
    });

    // 1. the app's own sign-in form
    await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForSelector("#identifier", { timeout: 15000 });
    await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
    await page.type("#password", PASSWORD, { delay: 5 });
    await Promise.all([
      page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}),
      page.click('button[type="submit"]'),
    ]);
    await sleep(1500);
    const afterLogin = page.url();
    console.log("after sign-in:", afterLogin);

    // 2. the chart page
    await page.goto(`${BASE}/ai-chart`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForSelector(SELECTOR, { timeout: 20000 });
    await sleep(SETTLE_MS);
    options = await page.$$eval(`${SELECTOR} option`, (els) => els.map((e) => e.value));
    console.log(`picker offers ${options.length} instruments`);

    // 3. one of the nine, then the control, through the app's own control
    for (const symbol of [PREVIOUSLY_REFUSED[0], CONTROL]) {
      target = symbol;
      const before = calls.length;
      await page.select(SELECTOR, symbol);
      await sleep(SETTLE_MS);
      const mine = calls.slice(before);
      const text = await page.evaluate(() => document.body.innerText || "");
      const notice = text
        .split("\n")
        .map((l) => l.trim())
        .filter((l) => /no data|unavailable|not in the permitted|no candles|feed/i.test(l));
      rows.push({
        symbol,
        requests: mine.filter((c) => c.kind === "request").map((c) => c.url),
        responses: mine.filter((c) => c.kind === "response").map((c) => `${c.status} ${c.url}`),
        notices: [...new Set(notice)].slice(0, 4),
      });
      writeFileSync(
        `${OUT_DIR}/allowlist-ui-proof-${symbol.replace("/", "-")}.png`,
        await page.screenshot({ type: "png" }),
      );
    }

    // 4. also read the picker's own names, to show the nine ARE offered
    const offered = PREVIOUSLY_REFUSED.filter((s) => options.includes(s));
    console.log(`of the nine previously refused, offered by the picker: ${offered.length}/9`);

    const report = { base: BASE, after_login: afterLogin, picker_count: options.length, offered, rows };
    writeFileSync(`${OUT_DIR}/allowlist-ui-proof-2026-10-16.json`, JSON.stringify(report, null, 2));
    for (const row of rows) {
      console.log(`\n── ${row.symbol} ──`);
      for (const u of row.responses) console.log("   response:", u);
      for (const n of row.notices) console.log("   page says:", n.slice(0, 120));
    }
    console.log(`\nreport: ${OUT_DIR}/allowlist-ui-proof-2026-10-16.json`);
  } finally {
    await browser.close();
  }
}

main().catch((e) => {
  console.error("PROOF FAILED:", e.message);
  process.exit(1);
});
