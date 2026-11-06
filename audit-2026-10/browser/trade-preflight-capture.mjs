// audit-2026-10/browser/trade-preflight-capture.mjs
// ---------------------------------------------------------------------------
// What the Trade terminal shows BEFORE the button, and what the dashboard's figures
// do when you follow them — captured from the running platform, in both themes.
//
// Why this instrument exists. The order ticket used to state the cost of an order
// only after submitting it: the first sign of the 2% per-position ceiling was the
// refusal `403 Risk check failed: Size 4250.00 exceeds maximum 2000.00` (F-141).
// `GET /api/trading/risk-limits` now serves the limits the gate enforces, and
// `PreTradeRisk` renders them above the submit button. This file reads the panel
// out of the rendered DOM rather than out of the source, because the question is
// what a trader sees, and it does so in both themes because the panel is new and
// an unreadable panel is not a delivered panel.
//
// It also reads the dashboard's drill-through: each command-strip figure must be a
// link whose accessible name carries the reading and the destination (F187).
//
// Usage:
//   cd audit-2026-10/browser
//   LD_LIBRARY_PATH=/tmp/al2023/lib FORCE_THEME=light SHOT_DIR=/tmp/shots \
//     node trade-preflight-capture.mjs <out.json>
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import path from "node:path";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const THEME = process.env.FORCE_THEME ?? "light";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 9000);
const outPath = process.argv[2] ?? `trade-preflight-${THEME}.json`;
const shotDir = process.env.SHOT_DIR ?? "";
if (shotDir) mkdirSync(shotDir, { recursive: true });

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}

// The same sandbox-free Chromium build the other instruments use: the packaged
// browser is a brotli tarball unpacked once into /tmp/al2023, and it is the only
// Chromium in this image whose shared libraries are present.
function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
unpackIfNeeded();
const { default: chromium } = await import("@sparticuz/chromium");

const browser = await puppeteer.launch({
  executablePath: await chromium.executablePath(),
  headless: "shell",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"],
});

const out = { theme: THEME, base: BASE, when: new Date().toISOString(), dashboard: {}, trade: {} };

try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1600, height: 1000, deviceScaleFactor: 1 });
  await page.evaluateOnNewDocument((t) => {
    try { localStorage.setItem("hopefx-theme", t); } catch { /* ignore */ }
  }, THEME);

  // ── sign in ────────────────────────────────────────────────────────────────
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 60000 });
  const password = envValue("BOOTSTRAP_SUPERADMIN_PASSWORD");
  await page.evaluate((t) => localStorage.setItem("hopefx-theme", t), THEME);
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 60000 });
  await page.waitForSelector("#identifier", { timeout: 30000 });
  await page.type("#identifier", "superadmin@hopefx.io", { delay: 6 });
  await page.type("#password", password, { delay: 6 });
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 30000 });
  await new Promise((r) => setTimeout(r, 2500));

  // ── the dashboard: every command-strip figure must be a door ───────────────
  await page.goto(`${BASE}/dashboard`, { waitUntil: "networkidle2", timeout: 60000 });
  await new Promise((r) => setTimeout(r, SETTLE_MS));
  out.dashboard = await page.evaluate(() => {
    const links = Array.from(document.querySelectorAll("a.strip-cell-link")).map((a) => {
      const r = a.getBoundingClientRect();
      return {
        href: a.getAttribute("href"),
        name: a.getAttribute("aria-label"),
        title: a.getAttribute("title"),
        height: Math.round(r.height),
        doors: !!a.querySelector(".strip-cell-door"),
      };
    });
    return {
      strip_links: links,
      strip_link_count: links.length,
      all_at_least_44px: links.length > 0 && links.every((l) => l.height >= 44),
      every_name_names_destination: links.length > 0 && links.every((l) => /— open /.test(l.name ?? "")),
      distinct_routes: [...new Set(links.map((l) => l.href))].sort(),
    };
  });

  // Layout is measured in a real renderer, not inferred from a stale tile count.
  out.dashboard.layout = [];
  for (const width of [1600, 1280, 768, 390]) {
    await page.setViewport({ width, height: 1000, deviceScaleFactor: 1 });
    await new Promise((r) => setTimeout(r, 150));
    out.dashboard.layout.push(await page.evaluate((viewport) => {
      const rows = new Map();
      const values = [];
      for (const tile of document.querySelectorAll('.stat-row > .stat-tile')) {
        const r = tile.getBoundingClientRect();
        const top = Math.round(r.top);
        rows.set(top, (rows.get(top) ?? 0) + 1);
        const value = tile.querySelector('.stat-tile-value');
        values.push({ text: value?.textContent, fits: !!value && value.scrollWidth <= value.clientWidth + 1 });
      }
      return { viewport, rows: [...rows.values()], values, all_values_fit: values.length > 0 && values.every((v) => v.fits) };
    }, width));
  }
  await page.setViewport({ width: 1600, height: 1000, deviceScaleFactor: 1 });

  if (shotDir) await page.screenshot({ path: path.join(shotDir, `dashboard-${THEME}.png`), fullPage: false });

  // ── the trade terminal: the limits, before the button ─────────────────────
  await page.goto(`${BASE}/trade`, { waitUntil: "networkidle2", timeout: 60000 });
  await new Promise((r) => setTimeout(r, SETTLE_MS));
  out.trade = await page.evaluate(() => {
    const text = (sel) => {
      const el = document.querySelector(sel);
      return el ? (el.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 400) : null;
    };
    const meters = Array.from(document.querySelectorAll('[role="meter"]')).map((m) => ({
      label: m.getAttribute("aria-label"),
      now: m.getAttribute("aria-valuenow"),
      max: m.getAttribute("aria-valuemax"),
      text: (m.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 120),
    }));
    const panel = document.querySelector('[data-testid="pre-trade-risk"]');
    return {
      panel_present: !!panel,
      panel_above_submit: (() => {
        if (!panel) return null;
        const submit = document.querySelector('[data-testid="submit-order"], button[type="submit"]');
        if (!submit) return null;
        // A node is "above" when it precedes the submit button in document order.
        return !!(panel.compareDocumentPosition(submit) & Node.DOCUMENT_POSITION_FOLLOWING);
      })(),
      risk_at_stop: text('[data-testid="risk-at-stop"]'),
      utilisation: Array.from(document.querySelectorAll('[data-testid^="utilisation-"]')).map((el) => ({
        id: el.getAttribute("data-testid"),
        text: (el.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 160),
      })),
      meters,
      panel_text: panel ? (panel.textContent ?? "").replace(/\s+/g, " ").trim().slice(0, 900) : null,
    };
  });
  if (shotDir) await page.screenshot({ path: path.join(shotDir, `trade-${THEME}.png`), fullPage: false });

  // The ticket is tall; capture the entry form itself too.
  const form = await page.$('[data-testid="order-entry-form"], form');
  if (form && shotDir) {
    await form.screenshot({ path: path.join(shotDir, `trade-ticket-${THEME}.png`) }).catch(() => {});
  }
} finally {
  await browser.close();
}

writeFileSync(outPath, JSON.stringify(out, null, 2) + "\n");
console.log(JSON.stringify({
  theme: THEME,
  strip_links: out.dashboard.strip_link_count,
  all_44px: out.dashboard.all_at_least_44px,
  routes: out.dashboard.distinct_routes,
  trade_panel: out.trade.panel_present,
  above_submit: out.trade.panel_above_submit,
  meters: (out.trade.meters ?? []).length,
  utilisation: (out.trade.utilisation ?? []).length,
}, null, 2));
