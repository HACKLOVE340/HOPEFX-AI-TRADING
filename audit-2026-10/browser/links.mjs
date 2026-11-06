// audit-2026-10/browser/links.mjs
// ---------------------------------------------------------------------------
// Per-page link & control inventory, content-scoped.
//
// Answers, for every route: what does this page actually render, what can you
// click inside it, and where does each of those clicks go? Feeds two things the
// audit brief asks for by name:
//   * "top-clicking links" per page, and
//   * the drill-down verdict (does an in-page link reach a DETAIL route, or only
//     other top-level pages?) — floor F4 of depth/SUMMARY.md.
//
// Deliberately a separate pass from anatomy.mjs: anatomy is resumable and its
// dataset must stay internally consistent, so it is never patched mid-sweep.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node links.mjs <role> <routes.txt> <out.json>
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import path from "node:path";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 6000);
const role = process.argv[2] ?? "superadmin";
const routesFile = process.argv[3] ?? "routes.txt";
const outPath = process.argv[4] ?? "links.json";

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}
// The account's LIVE password first (see the same note in contrast-rendered.mjs): since
// F-129 the startup seed no longer re-applies BOOTSTRAP_*_PASSWORD over an existing
// account, so after a `create_superadmin.py --reset` the .env value is stale by design.
// Falls back to the .env value for accounts that have never been rotated.
const CREDS = {
  trader: ["trader@hopefx.io", process.env.HOPEFX_TRADER_PASSWORD || envValue("BOOTSTRAP_TRADER_PASSWORD")],
  admin: ["admin@hopefx.io", process.env.HOPEFX_ADMIN_PASSWORD || envValue("BOOTSTRAP_ADMIN_PASSWORD")],
  superadmin: ["superadmin@hopefx.io", process.env.HOPEFX_SUPERADMIN_PASSWORD || envValue("BOOTSTRAP_SUPERADMIN_PASSWORD")],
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

// Classify an href from the point of view of THIS route.
function classify(href, route) {
  if (!href) return "no-href";
  if (href.startsWith("#")) return "in-page-anchor";
  if (/^(mailto|tel|javascript):/i.test(href)) return "other-scheme";
  let u;
  try {
    u = new URL(href, BASE);
  } catch {
    return "unparseable";
  }
  const sameOrigin = u.origin === new URL(BASE).origin;
  if (!sameOrigin) return "external";
  const p = u.pathname.replace(/\/+$/, "") || "/";
  const r = (route.replace(/\/+$/, "") || "/");
  if (p === r) return "self";
  const segs = p.split("/").filter(Boolean);
  const rsegs = r.split("/").filter(Boolean);
  if (segs.length > rsegs.length && p.startsWith(rsegs.length ? "/" + rsegs[0] : "/")) return "detail-child";
  return "top-level-nav";
}

const collect = (page, route) =>
  page.evaluate((route) => {
    const root = document.querySelector("main") ?? document.body;
    const clean = (s) => (s ?? "").replace(/\s+/g, " ").trim();
    const items = [];
    root.querySelectorAll("a[href]").forEach((a) => {
      const r = a.getBoundingClientRect();
      items.push({
        kind: "link",
        href: a.getAttribute("href"),
        label: clean(a.innerText || a.getAttribute("aria-label") || a.getAttribute("title")) || "(no text)",
        visible: r.width > 0 && r.height > 0,
        in_viewport: r.top < window.innerHeight && r.bottom > 0,
      });
    });
    const controls = [];
    root.querySelectorAll("button, [role=button], [role=tab], input, select, textarea").forEach((el) => {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) return;
      const tag = el.tagName.toLowerCase();
      controls.push({
        tag,
        type: el.getAttribute("type") || el.getAttribute("role") || "",
        label: clean(el.innerText || el.getAttribute("aria-label") || el.getAttribute("placeholder") || el.value) || "(unlabelled)",
        disabled: el.disabled === true || el.getAttribute("aria-disabled") === "true",
        aria_expanded: el.getAttribute("aria-expanded"),
      });
    });
    // Structural affordances an institutional surface is expected to expose.
    const panels = root.querySelectorAll("[class*=panel], [class*=Panel], [class*=card], [class*=Card]").length;
    const tabs = root.querySelectorAll("[role=tab], [role=tablist]").length;
    const filters = root.querySelectorAll("select, input[type=date], input[type=search], [class*=filter], [class*=Filter]").length;
    return {
      route,
      title: document.title,
      content_headings: Array.from(root.querySelectorAll("h1,h2,h3")).map((h) => clean(h.innerText)).filter(Boolean),
      tab_labels: Array.from(root.querySelectorAll("[role=tab]")).map((t) => clean(t.innerText)).filter(Boolean),
      links: items,
      controls,
      panels,
      tabs,
      filters,
      body_links: document.querySelectorAll("a[href]").length,
    };
  }, route);

async function main() {
  unpackIfNeeded();
  const routes = readFileSync(routesFile, "utf8").split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
  mkdirSync(path.dirname(outPath), { recursive: true });
  const results = existsSync(outPath)
    ? JSON.parse(readFileSync(outPath, "utf8"))
    : { role, base: BASE, settle_ms: SETTLE_MS, startedAt: new Date().toISOString(), pages: [] };
  const done = new Set(results.pages.map((p) => p.route));

  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: "shell",
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"],
  });
  const seed = await browser.newPage();
  await seed.setViewport({ width: 1440, height: 900 });
  await login(seed, CREDS[role]);
  await seed.close();

  for (const route of routes) {
    if (done.has(route)) continue;
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    let row;
    try {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await sleep(SETTLE_MS);
      const raw = await collect(page, route);
      const counts = {};
      for (const l of raw.links) {
        const k = classify(l.href, route);
        counts[k] = (counts[k] ?? 0) + 1;
      }
      row = {
        route,
        title: raw.title,
        counts,
        detail_links: raw.links.filter((l) => classify(l.href, route) === "detail-child")
          .map((l) => ({ href: l.href, label: l.label })).slice(0, 25),
        top_level_links: raw.links.filter((l) => classify(l.href, route) === "top-level-nav")
          .map((l) => ({ href: l.href, label: l.label })).slice(0, 40),
        external_links: raw.links.filter((l) => classify(l.href, route) === "external")
          .map((l) => ({ href: l.href, label: l.label })).slice(0, 15),
        // every content href, so classification can be done offline against the
        // authoritative route inventory instead of a shape heuristic inside the
        // browser (the heuristic called all 32 links on "/" detail drill-downs)
        all_links: raw.links.map((l) => ({ href: l.href, label: l.label })).slice(0, 400),
        headings: raw.content_headings.slice(0, 25),
        tab_labels: raw.tab_labels,
        controls: raw.controls.slice(0, 60),
        control_count: raw.controls.length,
        disabled_controls: raw.controls.filter((c) => c.disabled).length,
        panels: raw.panels,
        tabs: raw.tabs,
        filters: raw.filters,
        body_links: raw.body_links,
      };
      // `detail<shape>` is the in-browser heuristic and NOT the drill-down count:
      // it decides from the shape of the href, so it disagrees with the offline
      // classification (link-classify.py against routes.tsv) in both directions.
      // Read the drill-down number from that step, never from this column.
      console.log(`  ${route.padEnd(24)} links=${String(raw.links.length).padStart(3)} detail<shape>=${counts["detail-child"] ?? 0} nav=${counts["top-level-nav"] ?? 0} ctrls=${String(raw.controls.length).padStart(2)} panels=${raw.panels} tabs=${raw.tabs} filters=${raw.filters}`);
    } catch (err) {
      row = { route, error: String(err).slice(0, 300) };
      console.log(`  ${route.padEnd(24)} ERROR ${row.error}`);
    } finally {
      await page.close().catch(() => {});
    }
    results.pages.push(row);
    writeFileSync(outPath, JSON.stringify(results, null, 2));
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
