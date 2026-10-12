// audit-2026-10/browser/drilldown.mjs
// ---------------------------------------------------------------------------
// Operating-page test: for each control on a page, does clicking it produce a
// result ON THAT PAGE, or does it navigate the user somewhere else (the reported
// complaint: "I click replay and it sends me to strategy / AI bot")?
//
// Design notes (learned from the superseded 2026-10-12 probe):
//  * Text comparison is EXACT — the earlier probe stripped digits, so a control
//    whose only effect was numeric (a KPI, a period total) looked dead. Never
//    normalise the text before comparing.
//  * A click is attributed the API requests it caused, measured within its own
//    window, and the page's background refetching is measured separately as an
//    idle control so agent pages cannot fake an effect.
//  * Sidebar / footer navigation and the "WHERE TO NEXT" block are navigation,
//    not page controls: clicking them always leaves the page by design, so they
//    are excluded from the "did the result appear here" test and reported apart.
//  * Destructive-looking labels are never clicked.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node drilldown.mjs <role> <routes.txt> <out.json> [maxPerPage]
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 9000);
const CLICK_WAIT_MS = Number(process.env.CLICK_WAIT_MS ?? 4000);

const role = process.argv[2] ?? "superadmin";
const routesFile = process.argv[3] ?? "routes.txt";
const outPath = process.argv[4] ?? "drilldown.json";
const maxPerPage = Number(process.argv[5] ?? 10);

const DESTRUCTIVE = /delete|remove|cancel order|close position|close all|kill|purge|reset|revoke|suspend|deactivate|wipe|terminate|flatten|liquidat|disable/i;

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

// Content-scoped snapshot. The whole-document version of this measurement is
// what produced the retracted "33/48 clicks leave the page" figure: body text
// includes the sidebar, whose own state changes made unrelated clicks look
// effective. Everything below is measured inside <main>; body figures are kept
// alongside purely so the difference is auditable.
const snapshot = (page) =>
  page.evaluate(() => {
    const root = document.querySelector("main") ?? document.body;
    const t = (root.innerText ?? "").replace(/\s+/g, " ").trim();
    const q = (sel) => root.querySelectorAll(sel).length;
    return {
      path: location.pathname + location.search,
      text: t,
      nodes: q("*"),
      dialogs: q("[role=dialog], dialog, [class*=modal], [class*=drawer], [class*=panel]"),
      expanded: q("[aria-expanded=true]"),
      rows: q("table tr, [role=row]"),
      canvases: q("canvas"),
      body_chars: (document.body?.innerText ?? "").replace(/\s+/g, " ").trim().length,
    };
  });

// Candidate controls: visible buttons/links that are NOT global navigation.
const enumerate = (page) =>
  page.evaluate(() => {
    const clean = (s) => (s ?? "").replace(/\s+/g, " ").trim();
    const inChrome = (el) => !!el.closest("nav, aside, header, footer, [class*=sidebar], [class*=Sidebar], [class*=WHERE], [class*=whats-next], [class*=WhatNext]");
    const out = [];
    document.querySelectorAll("button, a[href], [role=button], [role=tab]").forEach((el, i) => {
      const label = clean(el.innerText || el.getAttribute("aria-label") || el.value);
      const r = el.getBoundingClientRect();
      const visible = r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden";
      if (!visible || !label || label.length > 60) return;
      out.push({
        idx: i,
        label,
        tag: el.tagName.toLowerCase(),
        href: el.getAttribute("href") || null,
        role: el.getAttribute("role") || null,
        expandedAttr: el.getAttribute("aria-expanded"),
        inChrome: inChrome(el),
        disabled: el.disabled === true || el.getAttribute("aria-disabled") === "true",
      });
    });
    return out;
  });

async function clickByIndex(page, idx) {
  return page.evaluate((i) => {
    const el = document.querySelectorAll("button, a[href], [role=button], [role=tab]")[i];
    if (!el) return false;
    el.scrollIntoView({ block: "center" });
    el.click();
    return true;
  }, idx);
}

async function main() {
  unpackIfNeeded();
  const routes = readFileSync(routesFile, "utf8").split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
  const results = existsSync(outPath)
    ? JSON.parse(readFileSync(outPath, "utf8"))
    : { role, base: BASE, startedAt: new Date().toISOString(), pages: [] };
  const done = new Set(results.pages.map((p) => p.route));

  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
    env: { ...process.env, LD_LIBRARY_PATH: process.env.LD_LIBRARY_PATH ?? "/tmp/al2023/lib" },
  });

  const seed = await browser.newPage();
  await seed.setViewport({ width: 1440, height: 900 });
  await login(seed, CREDS[role]);
  await seed.close();

  for (const route of routes) {
    if (done.has(route)) continue;
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    let reqs = [];
    const onReq = (r) => {
      const u = new URL(r.url());
      if (u.pathname.startsWith("/api")) reqs.push(u.pathname);
    };
    page.on("request", onReq);

    const row = { route, clicks: [] };
    try {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await sleep(SETTLE_MS);

      // Idle control: what does the page fetch with nobody touching it?
      reqs = [];
      await sleep(CLICK_WAIT_MS);
      const idleReqs = [...new Set(reqs)];

      const base = await snapshot(page);
      const controls = (await enumerate(page)).filter((c) => !c.disabled && !c.inChrome && !DESTRUCTIVE.test(c.label));
      row.baseline = { path: base.path, chars: base.text.length, body_chars: base.body_chars,
                       nodes: base.nodes, dialogs: base.dialogs, rows: base.rows };
      row.idle_reqs = idleReqs;

      for (const c of controls.slice(0, maxPerPage)) {
        // Re-read the page each time: a click may have changed the DOM order, and
        // a click that navigated away must not be measured against a stale DOM.
        if (page.url() !== `${BASE}${route}`) {
          await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
          await sleep(1500);
        }
        const before = await snapshot(page);
        const fresh = await enumerate(page);
        const match = fresh.find((f) => f.label === c.label && f.tag === c.tag) ?? fresh.find((f) => f.label === c.label);
        if (!match) continue;

        reqs = [];
        const clicked = await clickByIndex(page, match.idx);
        if (!clicked) continue;
        await sleep(CLICK_WAIT_MS);
        const after = await snapshot(page);

        row.clicks.push({
          label: c.label,
          tag: c.tag,
          href: c.href,
          left_page: after.path !== before.path,
          to_path: after.path !== before.path ? after.path : null,
          text_changed: after.text !== before.text,
          char_delta: after.text.length - before.text.length,
          body_char_delta: after.body_chars - before.body_chars,
          node_delta: after.nodes - before.nodes,
          dialogs_delta: after.dialogs - before.dialogs,
          rows_delta: after.rows - before.rows,
          canvases_delta: after.canvases - before.canvases,
          aria_expanded_after: after.expanded,
          click_reqs: [...new Set(reqs)],
          reqs_are_idle_only: JSON.stringify([...new Set(reqs)].sort()) === JSON.stringify([...idleReqs].sort()),
        });
      }
      row.control_count = controls.length;
      // True if a click navigated away: restore for the next page. (Page is
      // closed per route, so this only matters for reporting.)
    } catch (err) {
      row.error = String(err).slice(0, 300);
    } finally {
      page.off("request", onReq);
      await page.close().catch(() => {});
    }

    results.pages.push(row);
    writeFileSync(outPath, JSON.stringify(results, null, 2));
    const away = row.clicks.filter((c) => c.left_page).length;
    const noop = row.clicks.filter((c) => !c.left_page && !c.text_changed).length;
    const inplace = row.clicks.filter((c) => !c.left_page && c.text_changed).length;
    console.log(`  ${route.padEnd(24)} controls=${String(row.control_count ?? "-").padStart(2)} clicks=${String(row.clicks.length).padStart(2)}  in-place=${inplace} away=${away} no-visible-result=${noop}`);
  }

  results.finishedAt = new Date().toISOString();
  writeFileSync(outPath, JSON.stringify(results, null, 2));
  await browser.close();
  console.log(`\nwrote ${outPath} — ${results.pages.length} pages`);
}

main().catch((e) => {
  console.error("FATAL", e);
  process.exit(1);
});
