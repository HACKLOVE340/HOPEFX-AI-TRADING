// audit-2026-10/browser/anatomy.mjs
// ---------------------------------------------------------------------------
// Per-route anatomy capture — the durable replacement for the lost 2026-10-12
// sweep. For every route it records WHAT THE PAGE RENDERS (not just its length),
// using two independent text instruments plus structural counts, a screenshot
// and the API traffic, so one faulty measure cannot carry a conclusion alone.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node anatomy.mjs <role> <routes.txt> <out.json> [outdir-png]
//
// routes.txt: one path per line, '#' comments allowed.
// Resumable: routes already present in out.json are skipped unless SKIP_EXISTING=0.
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import path from "node:path";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const role = process.argv[2] ?? "superadmin";
const routesFile = process.argv[3] ?? "routes.txt";
const outPath = process.argv[4] ?? "anatomy.json";
const shotDir = process.argv[5] ?? "";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 12000);
const SKIP_EXISTING = process.env.SKIP_EXISTING !== "0";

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
  await page.waitForFunction(() => !!localStorage.getItem("hopefx-store"), { timeout: 15000 });
}

function collect(page) {
  return page.evaluate(() => {
    const txt = (sel, root = document) => Array.from(root.querySelectorAll(sel));
    // Scope matters: the sidebar contributes 30+ buttons ("Pin to favorites") and
    // 7 aria-expanded group toggles to EVERY page, so whole-document counts measure
    // chrome, not the page. Count both and label them.
    const contentRoot = document.querySelector('main') ?? document.body;
    const count = (root) => ({
      buttons: txt("button, [role=button], input[type=submit]", root).length,
      links: txt("a[href]", root).length,
      tables: txt("table", root).length,
      table_rows: txt("table", root).reduce((n, t) => n + t.querySelectorAll("tr").length, 0),
      canvases: txt("canvas", root).length,
      svg: txt("svg", root).length,
      inputs: txt("input, select, textarea", root).length,
      forms: txt("form", root).length,
      dialogs: txt("[role=dialog], dialog", root).length,
      tabs_declared: txt("[role=tab]", root).length,
      aria_expanded: txt("[aria-expanded]", root).length,
      lists: txt("ul, ol", root).length,
      list_items: txt("li", root).length,
      cards: txt("[class*=card], [class*=Card]", root).length,
      charts: txt("[class*=chart], [class*=Chart], [class*=recharts]", root).length,
    });
    const body = document.body ?? document.documentElement;
    const inner = (body.innerText ?? "").replace(/\s+/g, " ").trim();
    const content = (body.textContent ?? "").replace(/\s+/g, " ").trim();
    const clean = (s) => s.replace(/\s+/g, " ").trim().slice(0, 140);
    const buttons = txt("button, [role=button], input[type=submit]");
    const tables = txt("table");
    return {
      path: location.pathname + location.search,
      title: document.title,
      // two independent text instruments
      chars_innerText: inner.length,
      chars_textContent: content.length,
      text_head: inner.slice(0, 700),
      // the app accumulates a "RECENT" breadcrumb trail across navigations; recorded
      // so its size is never mistaken for page content
      doc_height: (document.body?.scrollHeight ?? 0),
      // structure — whole document (includes sidebar chrome) and content-only
      counts_content: count(contentRoot),
      counts: {
        headings_h1: txt("h1").length,
        headings_h2: txt("h2").length,
        headings_h3: txt("h3").length,
        buttons: buttons.length,
        links: txt("a[href]").length,
        tables: tables.length,
        table_rows: tables.reduce((n, t) => n + t.querySelectorAll("tr").length, 0),
        canvases: txt("canvas").length,
        svg: txt("svg").length,
        inputs: txt("input, select, textarea").length,
        forms: txt("form").length,
        dialogs: txt("[role=dialog], dialog").length,
        tabs_declared: txt("[role=tab]").length,
        aria_expanded: txt("[aria-expanded]").length,
        lists: txt("ul, ol").length,
        list_items: txt("li").length,
        cards: txt("[class*=card], [class*=Card]").length,
        charts: txt("[class*=chart], [class*=Chart], [class*=recharts]").length,
      },
      // what the user can act on
      // label lists are content-scoped: the sidebar's "Pin to favorites" x30 would
      // otherwise drown out every page's own controls
      button_labels: txt("button, [role=button], input[type=submit]", contentRoot)
        .map((b) => clean(b.innerText || b.value || b.getAttribute("aria-label") || "")).filter(Boolean).slice(0, 40),
      headings: [...txt("h1,h2,h3", contentRoot)].map((h) => clean(h.innerText)).filter(Boolean).slice(0, 30),
      table_headers: [...txt("table", contentRoot)].slice(0, 4).map((t) =>
        [...t.querySelectorAll("th")].map((th) => clean(th.innerText)).filter(Boolean),
      ),
      // empty-state / gate detection
      markers: {
        loading: /loading|starting up|please retry/i.test(inner.slice(0, 500)),
        // The workspace boards state their read state in the platform's own
        // words ("2/3 answered · 1 refused · 1 not read yet · all answered").
        // A page whose only state sentence is that line was scored as having
        // none, which was the probe's vocabulary gap, not the page's.
        empty_state: /no data|nothing (here|yet)|no .* yet|empty|not found|0 results|not read yet|answered/i.test(inner),
        access_denied: /access denied|forbidden|not available on your plan|upgrade to/i.test(inner),
        error_state: /error|failed|unavailable|try again/i.test(inner.slice(0, 900)),
      },
    };
  });
}

async function main() {
  unpackIfNeeded();
  const routes = readFileSync(routesFile, "utf8")
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith("#"));

  const results = existsSync(outPath) && SKIP_EXISTING ? JSON.parse(readFileSync(outPath, "utf8")) : { role, base: BASE, startedAt: new Date().toISOString(), routes: [] };
  const done = new Set(results.routes.map((r) => r.route));
  if (shotDir) mkdirSync(shotDir, { recursive: true });

  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"],
    env: { ...process.env, LD_LIBRARY_PATH: process.env.LD_LIBRARY_PATH ?? "/tmp/al2023/lib" },
  });

  // Session is established once; each route then gets its OWN page so the
  // in-app "RECENT" trail cannot carry over and inflate the next page's text.
  const context = browser.defaultBrowserContext();
  const seedPage = await browser.newPage();
  await seedPage.setViewport({ width: 1440, height: 900 });
  await login(seedPage, CREDS[role]);
  const consoleErrors = [];
  seedPage.on("console", (m) => {
    if (m.type() === "error" && consoleErrors.length < 60) consoleErrors.push(m.text().slice(0, 200));
  });
  await seedPage.close();

  for (const route of routes) {
    if (done.has(route)) {
      process.stdout.write(`  ${route} (cached)\n`);
      continue;
    }
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    const api = { calls: 0, failed: [], empty_body: [] };
    const onRes = (r) => {
      const u = new URL(r.url());
      if (!u.pathname.startsWith("/api")) return;
      api.calls++;
      const st = r.status();
      if (st >= 400 && api.failed.length < 20) api.failed.push(`${st} ${u.pathname}`);
    };
    page.on("response", onRes);
    let row;
    try {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await sleep(SETTLE_MS);
      const snap = await collect(page);
      let shot = null;
      if (shotDir && !existsSync(path.join(shotDir, route.replace(/[^\w-]/g, "_") + ".jpg"))) {
        shot = path.join(shotDir, route.replace(/[^\w-]/g, "_") + ".jpg");
        await page.screenshot({ path: shot, fullPage: true, type: "jpeg", quality: 62 });
      }
      row = { route, ...snap, api: { calls: api.calls, failed: api.failed }, screenshot: shot ? path.relative(path.dirname(outPath), shot) : null };
    } catch (err) {
      row = { route, error: String(err).slice(0, 300) };
    } finally {
      page.off("response", onRes);
      await page.close().catch(() => {});
    }
    results.routes.push(row);
    writeFileSync(outPath, JSON.stringify(results, null, 2)); // incremental: survives interruption
    const r = row.counts_content ?? row.counts;
    console.log(
      `  ${route.padEnd(24)} chars=${String(row.chars_innerText ?? "-").padStart(6)} ` +
        `h1=${r?.headings_h1 ?? "-"} h2=${r?.headings_h2 ?? "-"} h3=${r?.headings_h3 ?? "-"} ` +
        `btn=${String(r?.buttons ?? "-").padStart(3)} tbl=${r?.tables ?? "-"} canv=${r?.canvas ?? r?.canvases ?? "-"} ` +
        `api=${api.calls}/${api.failed.length}f` + (row.error ? ` ERROR ${row.error.slice(0, 80)}` : ""),
    );
  }

  results.finishedAt = new Date().toISOString();
  results.consoleErrors = consoleErrors;
  writeFileSync(outPath, JSON.stringify(results, null, 2));
  await browser.close();
  console.log(`\nwrote ${outPath} — ${results.routes.length} routes`);
}

main().catch((e) => {
  console.error("FATAL", e);
  process.exit(1);
});
