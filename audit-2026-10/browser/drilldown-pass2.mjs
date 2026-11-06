// audit-2026-10/browser/drilldown-pass2.mjs
// ---------------------------------------------------------------------------
// Second pass: recover the controls the first sweep could not re-find, and
// finish pages whose control set was larger than the cap.
//
// Why a separate file: the first sweep's capture is evidence, and editing the
// instrument that produced it after the fact is how a register loses its
// provenance. This pass writes its own file (`drilldown/drilldown-pass2.json`)
// with the same click schema plus `pass: 2`, so the analyser can merge them with
// provenance intact.
//
// What it does per route (routes taken from the first pass's skips):
//   * opens the route fresh and waits for the content area to stop changing;
//   * for every control that was skipped, looks it up by label, then by href,
//     then by first-24-characters prefix — with a long wait between attempts,
//     because the first pass's failure mode was a re-mount that had not finished;
//   * if an element is present but zero-sized, it is scrolled into view and the
//     lookup is retried (a zero rect was the leading hypothesis for "present in
//     the DOM, absent from the enumeration");
//   * records exactly what it clicked, as pass 1 does.
//
// Usage: LD_LIBRARY_PATH=/tmp/al2023/lib node drilldown-pass2.mjs <role> <pass1.json> <out.json> [maxWaitMs]
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 12000);
const CLICK_WAIT_MS = Number(process.env.CLICK_WAIT_MS ?? 4000);
const DESTRUCTIVE = /delete|remove|cancel order|close position|close all|kill|purge|reset|revoke|suspend|deactivate|wipe|terminate|flatten|liquidat|disable/i;

const role = process.argv[2] ?? "superadmin";
const inPath = process.argv[3] ?? "../drilldown/drilldown.json";
const outPath = process.argv[4] ?? "../drilldown/drilldown-pass2.json";
const maxWaitMs = Number(process.argv[5] ?? 30000);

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

// Finds a control even when it is zero-sized: the rect check is what excluded it
// from the first pass's enumeration, so this lookup measures the rect, scrolls
// the element into view when it can, and returns both the rect and whether the
// element is reachable at all.
const findControl = (page, want) =>
  page.evaluate((w) => {
    const root = document.querySelector("main") ?? document.body;
    const clean = (s) => (s ?? "").replace(/\s+/g, " ").trim();
    const els = [...document.querySelectorAll("button, a[href], [role=button], [role=tab]")];
    const info = (el) => {
      const r = el.getBoundingClientRect();
      return { label: clean(el.innerText || el.getAttribute("aria-label") || el.value), tag: el.tagName.toLowerCase(),
               href: el.getAttribute("href"), rect: { w: r.width, h: r.height }, in_main: !!el.closest("main"),
               visible: r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden" };
    };
    let el =
      els.find((e) => info(e).label === w.label && e.tagName.toLowerCase() === w.tag && info(e).in_main) ??
      els.find((e) => info(e).label === w.label) ??
      (w.href ? els.find((e) => e.getAttribute("href") === w.href) : null) ??
      els.find((e) => info(e).label.slice(0, 24) === w.label.slice(0, 24));
    if (!el) return { found: false };
    let i = info(el);
    if (!i.visible) {
      el.scrollIntoView({ block: "center" });
      i = info(el);
    }
    return { found: true, ...i, idx: els.indexOf(el) };
  }, want);

async function clickByIndex(page, idx) {
  return page.evaluate((i) => {
    const el = document.querySelectorAll("button, a[href], [role=button], [role=tab]")[i];
    if (!el) return null;
    el.scrollIntoView({ block: "center" });
    const info = {
      tag: el.tagName.toLowerCase(),
      label: (el.innerText || el.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim().slice(0, 60),
      href: el.getAttribute("href"),
    };
    el.click();
    return info;
  }, idx);
}

async function settleMain(page, targetPath, timeoutMs = 20000) {
  const probe = () =>
    page.evaluate(() => {
      const root = document.querySelector("main") ?? document.body;
      return { n: root.querySelectorAll("button, a[href], [role=button], [role=tab]").length,
               path: location.pathname + location.search };
    });
  const deadline = Date.now() + timeoutMs;
  let last = -1, stable = 0;
  while (Date.now() < deadline) {
    const { n, path } = await probe();
    if (n > 0 && n === last && (!targetPath || path === targetPath)) {
      stable += 1;
      if (stable >= 3) return { n, path };
    } else stable = 0;
    last = n;
    await sleep(400);
  }
  return { n: last };
}

async function main() {
  unpackIfNeeded();
  const pass1 = JSON.parse(readFileSync(inPath, "utf8"));
  const todo = new Map(); // route -> [{label, tag, href}]
  for (const p of pass1.pages ?? []) {
    const skips = (p.skipped ?? []).map((s) => ({ label: s.label, tag: s.tag, href: s.href }));
    if (skips.length) todo.set(p.route, skips);
  }
  console.log(`pass 2 — ${todo.size} routes with skipped controls, ${[...todo.values()].reduce((n, v) => n + v.length, 0)} controls to recover`);

  const results = existsSync(outPath)
    ? JSON.parse(readFileSync(outPath, "utf8"))
    : { role, base: BASE, pass: 2, startedAt: new Date().toISOString(), pages: [] };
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

  for (const [route, skips] of todo) {
    if (done.has(route)) continue;
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    let reqs = [];
    const onReq = (r) => { const u = new URL(r.url()); if (u.pathname.startsWith("/api")) reqs.push(u.pathname); };
    page.on("request", onReq);
    const row = { route, pass: 2, clicks: [], skipped: [], recovered: [] };
    try {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await sleep(SETTLE_MS);
      if ((await page.evaluate(() => location.pathname)).startsWith("/login")) {
        await login(page, CREDS[role]);
        await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
        await sleep(SETTLE_MS);
        row.relogin = true;
      }
      const base = await snapshot(page);
      row.baseline = { path: base.path, chars: base.text.length, nodes: base.nodes };
      reqs = [];
      await sleep(CLICK_WAIT_MS);
      const idleReqs = [...new Set(reqs)];

      for (const want of skips) {
        // Look for it repeatedly. The first pass gave up after ~6 s; the page
        // can take tens of seconds to render its action block on a re-mount.
        let found = null;
        const deadline = Date.now() + maxWaitMs;
        let attempts = 0;
        let lastRect = null;
        while (Date.now() < deadline) {
          attempts += 1;
          found = await findControl(page, want);
          if (found.found && found.visible) break;
          if (found.found) lastRect = found.rect;
          await sleep(2500);
        }
        if (!found?.found || !found.visible) {
          row.skipped.push({ ...want, reason: found?.found ? "present-but-zero-sized" : "not-in-dom",
                             rect: lastRect, attempts });
          continue;
        }
        const target = row.baseline.path;
        if ((await page.evaluate(() => location.pathname + location.search)) !== target) {
          await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
          await settleMain(page, target);
        }
        const before = await snapshot(page);
        const fresh = await findControl(page, want);
        if (!fresh.found || !fresh.visible) {
          row.skipped.push({ ...want, reason: "vanished-before-click", attempts });
          continue;
        }
        reqs = [];
        const clicked = await clickByIndex(page, fresh.idx);
        if (!clicked) { row.skipped.push({ ...want, reason: "click-target-missing", attempts }); continue; }
        await sleep(CLICK_WAIT_MS);
        const after = await snapshot(page);
        await sleep(1500);
        const after2 = await snapshot(page);
        row.recovered.push(want.label);
        row.clicks.push({
          label: want.label, tag: want.tag, href: want.href,
          clicked_tag: clicked.tag, clicked_label: clicked.label, clicked_href: clicked.href,
          label_matches_click: clicked.label === want.label,
          left_page: after.path !== before.path,
          to_path: after.path !== before.path ? after.path : null,
          text_changed: after.text !== before.text,
          char_delta: after.text.length - before.text.length,
          node_delta: after.nodes - before.nodes,
          dialogs_delta: after.dialogs - before.dialogs,
          rows_delta: after.rows - before.rows,
          canvases_delta: after.canvases - before.canvases,
          click_reqs: [...new Set(reqs)],
          reqs_are_idle_only: JSON.stringify([...new Set(reqs)].sort()) === JSON.stringify([...idleReqs].sort()),
          path_after2: after2.path,
          late_bounce: after2.path !== after.path,
          attempts,
        });
      }
      row.controls_recovered = row.recovered.length;
      row.controls_still_skipped = row.skipped.length;
    } catch (err) {
      row.error = String(err).slice(0, 300);
    } finally {
      page.off("request", onReq);
      await page.close().catch(() => {});
    }
    results.pages.push(row);
    writeFileSync(outPath, JSON.stringify(results, null, 2));
    const away = row.clicks.filter((c) => c.left_page).length;
    const inplace = row.clicks.filter((c) => !c.left_page && c.text_changed).length;
    console.log(`  ${route.padEnd(24)} recovered=${row.controls_recovered}/${skips.length}  in-place=${inplace} away=${away} still-skipped=${row.controls_still_skipped}`);
  }
  results.finishedAt = new Date().toISOString();
  writeFileSync(outPath, JSON.stringify(results, null, 2));
  await browser.close();
  console.log(`\nwrote ${outPath} — ${results.pages.length} routes`);
}

main().catch((e) => { console.error("FATAL", e); process.exit(1); });
