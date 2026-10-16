// audit-2026-10/browser/figure-answers-in-place-proof.mjs
// ---------------------------------------------------------------------------
// F-35, the user-facing half, measured the way the defect was found.
//
// `drilldown.mjs` measured /dashboard as **1 in-place result out of 8 clicks** — seven
// headline figures that sent the reader to another page instead of answering. The repair
// makes each figure a disclosure that answers on the page and keeps the destination as a
// real link in its corner.
//
// This proves that on the running build, in the browser, through the app's own controls:
//   1. signs in through the app's own form (no token poked into storage);
//   2. opens /dashboard and reads the six figures' accessible names;
//   3. clicks each figure and records: did the URL change, did a named region appear,
//      what does the region say, and does it carry the door link;
//   4. closes it by clicking the figure again, and records that the URL still has not moved;
//   5. screenshots the open panel.
//
// What it does NOT claim: that the figures are interesting on an empty account. The
// deployment has no closed trades, so several readings are `—` by design — the panel says
// `—` and this probe records that rather than dressing it up.
//
// Usage (needs the API up and the frontend built into static/):
//   LD_LIBRARY_PATH=/tmp/al2023/lib node figure-answers-in-place-proof.mjs
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const OUT_DIR = process.env.OUT_DIR ?? "/home/user/live-evidence";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 2500);

/** The six figures the strip renders, in the order the page shows them. */
const FIGURES = ["Equity", "Daily P&L", "Max DD", "Open Trades", "Net exposure", "Unrealised"];

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}

function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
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

  const rows = [];
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });

    // 1. the app's own sign-in form
    await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForSelector("#identifier", { timeout: 15000 });
    await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
    await page.type("#password", PASSWORD, { delay: 5 });
    await Promise.all([
      page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}),
      page.click('button[type="submit"]'),
    ]);
    await sleep(SETTLE_MS);

    // 2. the dashboard
    await page.goto(`${BASE}/dashboard`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForFunction(
      () => Array.from(document.querySelectorAll("button[aria-expanded]")).some((b) => /^equity:/i.test(b.getAttribute("aria-label") || "")),
      { timeout: 25000 },
    );
    await sleep(SETTLE_MS);

    const readState = () =>
      page.evaluate(() => {
        const controls = Array.from(document.querySelectorAll("button[aria-expanded]"));
        return {
          url: location.pathname,
          figures: controls.map((b) => ({
            name: (b.getAttribute("aria-label") || "").split("—")[0].trim(),
            expanded: b.getAttribute("aria-expanded") === "true",
          })),
          region: (() => {
            const r = document.querySelector("section[role=region]");
            if (!r) return null;
            const door = r.querySelector("a[href]");
            return {
              label: r.getAttribute("aria-label"),
              lines: (r.innerText || "").split("\n").map((l) => l.trim()).filter(Boolean).slice(0, 24),
              door: door ? { href: door.getAttribute("href"), text: (door.innerText || "").trim() } : null,
            };
          })(),
        };
      });

    const first = await readState();
    console.log(`figures offered: ${first.figures.length} — ${first.figures.map((f) => f.name).join(" | ")}`);

    // 3. every figure, clicked one at a time
    for (const figure of FIGURES) {
      const before = await readState();
      if (!before.figures.some((f) => f.name.toLowerCase().startsWith(figure.toLowerCase()))) {
        rows.push({ figure, found: false });
        continue;
      }
      await page.evaluate((label) => {
        const b = Array.from(document.querySelectorAll("button[aria-expanded]")).find((x) =>
          (x.getAttribute("aria-label") || "").toLowerCase().startsWith(label.toLowerCase()),
        );
        b.click();
      }, figure);
      await sleep(SETTLE_MS);
      const open = await readState();
      // Photographed while it is OPEN — a screenshot taken after the close proves nothing
      // about the panel's contents.
      if (open.region) {
        writeFileSync(`${OUT_DIR}/figure-answer-${figure.replace(/[^A-Za-z0-9]+/g, "-")}.png`, await page.screenshot({ type: "png" }));
      }

      // 4. close it again with the same control
      await page.evaluate((label) => {
        const b = Array.from(document.querySelectorAll("button[aria-expanded]")).find((x) =>
          (x.getAttribute("aria-label") || "").toLowerCase().startsWith(label.toLowerCase()),
        );
        b.click();
      }, figure);
      await sleep(600);
      const closed = await readState();

      rows.push({
        figure,
        found: true,
        url_before: before.url,
        url_with_panel_open: open.url,
        stayed_on_page: before.url === open.url,
        expanded_after_click: open.figures.find((f) => f.name.toLowerCase().startsWith(figure.toLowerCase()))?.expanded ?? null,
        region: open.region,
        closed_again: closed.region === null && closed.url === before.url,
      });
    }

    const report = {
      base: BASE,
      url_after_sign_in: page.url(),
      figures_rendered: first.figures.length,
      rows,
      summary: {
        clicked: rows.filter((r) => r.found).length,
        stayed_on_page: rows.filter((r) => r.stayed_on_page).length,
        answered_in_a_named_region: rows.filter((r) => r.region).length,
        carried_a_door_link: rows.filter((r) => r.region?.door?.href).length,
        closed_by_the_same_control: rows.filter((r) => r.closed_again).length,
      },
    };
    writeFileSync(`${OUT_DIR}/figure-answers-in-place-2026-10-16.json`, JSON.stringify(report, null, 2));
    console.log("summary:", JSON.stringify(report.summary));
    for (const row of rows) {
      console.log(
        `  ${row.figure.padEnd(14)} stayed=${row.stayed_on_page} region=${row.region ? "yes" : "no"} door=${row.region?.door?.href ?? "-"} line="${(row.region?.lines ?? []).slice(1, 3).join(" / ")}"`,
      );
    }
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error("proof failed:", err.message);
  process.exit(1);
});
