// audit-2026-10/browser/pathwatch.mjs
// ---------------------------------------------------------------------------
// One control, watched second by second, with the navigation itself traced.
//
// Why this exists: drilldown.mjs recorded a click that changed the path to
// /ai-chart, and then — with no probe action — found the page back on /replay
// a few seconds later. Two readings are possible: the click never really
// navigated, or something in the app navigated the user back. Those mean
// opposite things for the "each page must operate on its own" criterion, so:
//   * the path is sampled on a timeline instead of being inferred from two
//     endpoint readings, and
//   * history.pushState / replaceState are wrapped BEFORE the click, so the
//     navigation is attributed to a call site (stack frames) rather than to a
//     guess.
//
// Usage: LD_LIBRARY_PATH=/tmp/al2023/lib node pathwatch.mjs <route> <label> [seconds] [inMainOnly]
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 9000);
const route = process.argv[2] ?? "/replay";
const wanted = process.argv[3] ?? "AI Charts";
const seconds = Number(process.argv[4] ?? 15);
const inMainOnly = (process.argv[5] ?? "false") === "true";

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}
function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.tar.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  unpackIfNeeded();
  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
    env: { ...process.env, LD_LIBRARY_PATH: process.env.LD_LIBRARY_PATH ?? "/tmp/al2023/lib" },
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 900 });
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("#identifier", { timeout: 15000 });
  await page.type("#identifier", "superadmin@hopefx.io", { delay: 6 });
  await page.type("#password", envValue("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 6 });
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 });

  // Record every /api response so a navigation can be tied to the request that
  // preceded it (a 401 or a failed data fetch is a plausible trigger).
  const net = [];
  page.on("response", (r) => {
    const u = new URL(r.url());
    if (u.pathname.startsWith("/api")) net.push({ t: Date.now(), path: u.pathname, status: r.status() });
  });

  await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded" });
  await sleep(SETTLE_MS);
  const t0 = Date.now();

  // Wrap history BEFORE the click.
  await page.evaluate(() => {
    window.__navLog = [];
    const wrap = (name) => {
      const orig = history[name].bind(history);
      history[name] = function (state, title, url) {
        try {
          window.__navLog.push({
            kind: name, url: String(url), t: Date.now(),
            stack: (new Error().stack || "").split("\n").slice(1, 7).join(" | "),
          });
        } catch (e) { /* never break the app to measure it */ }
        return orig(state, title, url);
      };
    };
    wrap("pushState");
    wrap("replaceState");
    addEventListener("popstate", () => window.__navLog.push({ kind: "popstate", url: location.pathname + location.search, t: Date.now(), stack: "" }));
  });

  const before = await page.evaluate(() => {
    const root = document.querySelector("main") ?? document.body;
    return { path: location.pathname + location.search, chars: (root.innerText ?? "").replace(/\s+/g, " ").trim().length };
  });
  console.log("before:", JSON.stringify(before));

  const hit = await page.evaluate((label, mainOnly) => {
    const root = mainOnly ? (document.querySelector("main") ?? document.body) : document;
    const els = [...root.querySelectorAll("button, a[href], [role=button], [role=tab]")];
    const el = els.find((e) => ((e.innerText || e.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim() === label));
    if (!el) return null;
    el.scrollIntoView({ block: "center" });
    const info = { tag: el.tagName.toLowerCase(), href: el.getAttribute("href"), in_main: !!el.closest("main"), cls: (el.className ?? "").toString().slice(0, 70) };
    el.click();
    return info;
  }, wanted, inMainOnly);
  console.log("clicked:", JSON.stringify(hit));
  if (!hit) { await browser.close(); return; }

  const samples = Math.round((seconds * 1000) / 200);
  const timeline = [];
  for (let i = 0; i < samples; i++) {
    const s = await page.evaluate(() => {
      const root = document.querySelector("main") ?? document.body;
      return {
        path: location.pathname + location.search,
        chars: (root.innerText ?? "").replace(/\s+/g, " ").trim().length,
        h1: (document.querySelector("main h1")?.innerText ?? "").replace(/\s+/g, " ").trim().slice(0, 50),
      };
    });
    timeline.push({ ms: Date.now() - t0, ...s });
    await sleep(200);
  }
  const compact = [];
  for (const s of timeline) {
    const last = compact[compact.length - 1];
    if (!last || last.path !== s.path) compact.push({ ms: s.ms, path: s.path, chars: s.chars, h1: s.h1, last_ms: s.ms });
    else { last.chars = s.chars; last.h1 = s.h1; last.last_ms = s.ms; }
  }
  console.log("\npath timeline (transition points):");
  for (const c of compact) console.log(`  +${String(c.ms).padStart(5)}ms  ${c.path.padEnd(26)} chars=${String(c.chars).padStart(5)} h1="${c.h1}" .. +${c.last_ms}ms`);

  const navlog = await page.evaluate(() => (window.__navLog || []).map((n) => ({ ...n, t: n.t - window.__t0 })));
  console.log("\nnavigation log (history calls + popstate):");
  if (!navlog.length) console.log("  (none — the document navigated, or nothing moved the history)");
  for (const n of navlog) console.log(`  ${n.kind} -> ${n.url}\n     ${n.stack}`);

  const interesting = net.filter((r) => r.t - t0 > -2000);
  console.log("\napi responses in the window:", interesting.length ? "" : "(none)");
  for (const r of interesting.slice(-40)) console.log(`  +${String(r.t - t0).padStart(6)}ms  ${String(r.status)}  ${r.path}`);
  console.log("\nfinal:", JSON.stringify(timeline[timeline.length - 1]));
  console.log("ended on the page it started on:", timeline[timeline.length - 1].path === before.path);
  await browser.close();
}
main().catch((e) => { console.error("FATAL", e); process.exit(1); });
