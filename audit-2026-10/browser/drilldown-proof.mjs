// audit-2026-10/browser/drilldown-proof.mjs
// ---------------------------------------------------------------------------
// WP-07 step 1 — turn "the markup has it" into "a user reaches it".
//
// F-44 as revised by X1: `/positions/:id` IS linked from the positions table,
// but with an empty paper account no row rendered, so the audit's link pass
// captured zero record-level links and could not tell a wired path from a
// missing one. This probe seeds nothing: it runs against a dev database that
// already holds two labelled open positions (placed through POST
// /api/trading/orders in offline-demo mode), then, as the trader:
//
//   1. visits each operating page that should show an open position,
//   2. reports, per page: does a row for the seeded symbol render, and is there
//      a real `<a href>` to `/positions/<id>` inside that row (as opposed to an
//      onClick handler, which is not a link in any meaningful sense),
//   3. clicks the first such link, confirms the detail route renders the same
//      position, and screenshots both.
//
// The distinction in step 2 is the point of the probe: a row with a click
// handler cannot be opened in a new tab, is not announced as a link, and is
// invisible to every link inventory — including the audit's own.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node drilldown-proof.mjs trader <out.json> [routes...]
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import path from "node:path";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 7000);
const role = process.argv[2] ?? "trader";
const outPath = process.argv[3] ?? "drilldown-proof.json";
const routes = process.argv.length > 4
  ? process.argv.slice(4)
  : ["/dashboard", "/portfolio", "/orders"];
const shotDir = process.env.SHOT_DIR ?? "shots";
mkdirSync(shotDir, { recursive: true });

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}
const CREDS = {
  trader: ["trader@hopefx.io", envValue("BOOTSTRAP_TRADER_PASSWORD")],
  admin: ["admin@hopefx.io", envValue("BOOTSTRAP_ADMIN_PASSWORD")],
  superadmin: ["superadmin@hopefx.io", envValue("BOOTSTRAP_SUPERADMIN_PASSWORD")],
};

function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.tar.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function login(page, [email, password]) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#identifier", { timeout: 15000 });
  await page.type("#identifier", email, { delay: 6 });
  await page.type("#password", password, { delay: 6 });
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 });
}

// Runs in the page. Two measurements, deliberately separate:
//
//   rows   — for every ROW container (tr / [role=row] / li / article) whose text
//            mentions a fixture symbol, does that row contain a real anchor to a
//            record route, and is it clickable without one?
//   anchors— every anchor in the document that points at a record route.
//
// The first version of this only looked at the innermost element containing the
// symbol, which on this markup is a <span> inside a <td> — so it reported
// rows=0 on a page that demonstrably rendered two anchors. Measuring the row
// container is the point: that is where the click target lives.
// The record routes the UI is supposed to reach a row's own page through.
// Extended for WP-07 step 2: the orders blotter, the journal and the alerts list
// each gained a detail route, and a row link is only evidence if the probe can
// see it. Kept as one list so a future route cannot be added to the app and
// forgotten here.
const INSPECT_ROWS = (symbols) => {
  // Defined INSIDE this function on purpose: page.evaluate serialises the body
  // and runs it in the browser, where no module-scope binding exists. The first
  // version referenced a const declared out here and every route reported
  // "RECORD_PREFIXES is not defined" instead of a measurement — which is the
  // failure mode to keep: it errored loudly rather than reporting zero anchors.
  const RECORD_PREFIXES = ["/positions/", "/orders/", "/journal/", "/alerts/"];
  // A record link, and ONLY a record link: the bare nav href ("/orders") is not
  // a drill-down. The first version also accepted the prefix minus its slash,
  // which counted the sidebar's own "/orders" link as a row destination and sent
  // the click-through to the list page instead of a record — caught because the
  // click-through prints the heading it landed on, which read "Orders".
  const isRecordHref = (h) => RECORD_PREFIXES.some((p) => h.startsWith(p));
  const hasSymbol = (t) => symbols.some((s) => t.includes(s));
  const rows = [];
  const containers = new Set();
  for (const el of document.querySelectorAll("tr, [role='row'], li, article")) {
    const text = (el.innerText || "").trim();
    if (!text || text.length > 600 || !hasSymbol(text)) continue;
    if (containers.has(el)) continue;
    containers.add(el);
    // innermost matching row container: skip one that wraps another match
    if (Array.from(el.querySelectorAll("tr, [role='row'], li, article")).some((c) => hasSymbol((c.innerText || "")))) continue;
    const anchors = Array.from(el.querySelectorAll("a[href]"))
      .map((a) => ({ href: a.getAttribute("href"), label: (a.innerText || "").trim().slice(0, 40) }))
      .filter((a) => a.href && isRecordHref(a.href));
    const cs = getComputedStyle(el);
    rows.push({
      tag: el.tagName.toLowerCase(),
      text: text.replace(/\s+/g, " ").slice(0, 140),
      detail_anchors: anchors,
      cursor: cs.cursor,
      has_click_listener_hint: cs.cursor === "pointer" || el.getAttribute("role") === "button",
    });
  }
  // clickable rows with no anchor are the shape that cannot be opened in a new tab
  return {
    rows,
    clickable_without_anchor: rows.filter((r) => r.detail_anchors.length === 0 && r.has_click_listener_hint).length,
    anchors: Array.from(document.querySelectorAll("a[href]"))
      .map((a) => ({ href: a.getAttribute("href"), label: (a.innerText || "").trim().slice(0, 40) }))
      .filter((a) => a.href && isRecordHref(a.href)),
  };
};

async function main() {
  unpackIfNeeded();
  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: "shell",
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"],
  });

  // The symbols the fixture placed. Read from the API rather than hard-coded, so
  // the probe describes the account it is actually looking at.
  const seedPage = await browser.newPage();
  await seedPage.setViewport({ width: 1440, height: 900 });
  await login(seedPage, CREDS[role]);
  // A page reached by a different persona than the one that placed the fixture
  // still has to be measurable — /alerts needs a plan-entitled account, while
  // the positions were opened by the trader — so an explicit override exists for
  // that case. It is named in the output as `fixture_source`, so a measurement
  // can never be mistaken for one taken from the signed-in account's own book.
  const override = (process.env.FIXTURE_SYMBOLS ?? "").split(",").map((v) => v.trim()).filter(Boolean);
  const symbols = override.length
    ? override
    : await seedPage.evaluate(async () => {
        const r = await fetch("/api/trading/positions", { credentials: "include" });
        if (!r.ok) return [];
        const rows = await r.json();
        return (Array.isArray(rows) ? rows : []).map((p) => p.symbol);
      });
  await seedPage.close();

  const out = {
    role, base: BASE, settle_ms: SETTLE_MS, at: new Date().toISOString(),
    fixture_symbols: symbols,
    fixture_source: override.length ? "FIXTURE_SYMBOLS override" : "signed-in account positions",
    pages: [], clickthrough: null,
  };
  console.log(`fixture symbols visible to ${role}: ${symbols.length ? symbols.join(", ") : "(none — no open positions to reach)"}`);

  let firstHref = null;
  for (const route of routes) {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    try {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await sleep(SETTLE_MS);
      const seen = await page.evaluate(INSPECT_ROWS, symbols);
      const shot = path.join(shotDir, `${route.replace(/\//g, "_") || "_root"}-${role}.png`);
      await page.screenshot({ path: shot, fullPage: false });
      out.pages.push({
        route,
        rows_rendered: seen.rows.length,
        rows_clickable_without_anchor: seen.clickable_without_anchor,
        position_anchors: [...new Set(seen.anchors.map((a) => a.href))],
        anchor_labels: [...new Set(seen.anchors.map((a) => a.label))],
        row_detail: seen.rows.slice(0, 6),
        screenshot: shot,
      });
      const row = out.pages[out.pages.length - 1];
      console.log(`  ${route.padEnd(12)} rows=${row.rows_rendered} clickable-without-anchor=${row.rows_clickable_without_anchor} anchors-to-detail=${row.position_anchors.length}`);
      if (!firstHref && row.position_anchors.length) firstHref = row.position_anchors[0];
    } catch (e) {
      out.pages.push({ route, error: String(e).slice(0, 200) });
      console.log(`  ${route.padEnd(12)} ERROR ${String(e).slice(0, 120)}`);
    }
    await page.close();
  }

  if (firstHref) {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await page.goto(`${BASE}${firstHref}`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await sleep(SETTLE_MS);
    const detail = await page.evaluate(() => ({
      path: location.pathname,
      heading: document.querySelector("main h1")?.innerText?.trim() ?? null,
      empty_state: /not open|could not be loaded|not permitted/i.test(document.querySelector("main")?.innerText ?? ""),
      text_sample: (document.querySelector("main")?.innerText ?? "").replace(/\s+/g, " ").slice(0, 600),
      cards: Array.from(document.querySelectorAll("main [class*='card'], main section")).length,
    }));
    const shot = path.join(shotDir, `detail${firstHref.replace(/\//g, "_")}-${role}.png`);
    await page.screenshot({ path: shot, fullPage: false });
    out.clickthrough = { from: firstHref, ...detail, screenshot: shot };
    console.log(`\nclick-through ${firstHref}`);
    console.log(`  heading=${JSON.stringify(detail.heading)} empty_state=${detail.empty_state}`);
    console.log(`  text: ${detail.text_sample.slice(0, 240)}`);
    await page.close();
  } else {
    console.log("\nno position anchor was rendered on any probed route — nothing to click through");
  }

  await browser.close();
  writeFileSync(outPath, JSON.stringify(out, null, 2));
  console.log(`\nwrote ${outPath}`);
}

main().catch((e) => { console.error(e); process.exit(1); });
