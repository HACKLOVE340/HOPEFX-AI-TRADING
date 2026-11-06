// audit-2026-10/browser/latefill.mjs
// ---------------------------------------------------------------------------
// Re-measure the "fresh hard-load vs in-app navigation" divergence, on an IDLE
// machine, so late-filling hydration can be told apart from a durable defect.
//
// Why this exists: the 2026-10-12 morning run recorded large char-count gaps
// between a fresh `goto()` and an in-app click (e.g. /ai-core 370 vs 6 876
// chars). That run overlapped a ~90 % CPU probe, so its timing cannot support a
// defect claim. This probe samples the same page repeatedly over 30 s and
// reports the growth curve, which distinguishes:
//   * late fill       -> fresh curve climbs to meet the in-app curve
//   * durable defect  -> fresh curve plateaus well below the in-app curve
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node latefill.mjs <role> <out.json> [route ...]
//
// Sample times (s): 0.5 1 2 3 5 8 12 20 30   (after the load event)
// Output is written after every route, so an interrupted run keeps its data.
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SAMPLE_AT = [0.5, 1, 2, 3, 5, 8, 12, 20, 30];

const role = process.argv[2] ?? "trader";
const outPath = process.argv[3] ?? "latefill.json";
const routes =
  process.argv.length > 4
    ? process.argv.slice(4)
    : ["/ai-core", "/home", "/journal", "/orders", "/reliability", "/correlation", "/social-feed", "/dashboard"];

// --- credentials: read from .env the same way bootstrap_dev.py wrote them ---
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

// --- chromium: prefer the npm-shipped binary, fall back to a system chrome ---
async function chromiumPath() {
  const sys = process.env.CHROME_PATH;
  if (sys && existsSync(sys)) return sys;
  const { default: chromium } = await import("@sparticuz/chromium");
  return chromium.executablePath();
}
function unpackIfNeeded() {
  const tar = "/tmp/al2023.tar";
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  if (!existsSync(tar)) {
    const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.tar.br", import.meta.url);
    writeFileSync(tar, brotliDecompressSync(readFileSync(src)));
  }
  execSync(`mkdir -p /tmp/al2023 && tar -xf ${tar} -C /tmp/al2023`);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function login(page, [email, password]) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#identifier", { timeout: 15000 });
  await page.type("#identifier", email, { delay: 8 });
  await page.type("#password", password, { delay: 8 });
  await Promise.all([
    page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 }),
    page.keyboard.press("Enter"),
  ]).catch(async () => {
    // fall back to clicking the submit button if Enter is not wired
    const btn = await page.$('button[type="submit"]');
    if (btn) await Promise.all([page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 }), btn.click()]);
  });
  await page.waitForFunction(() => !!localStorage.getItem("hopefx-store"), { timeout: 15000 });
}

// Read the visible text length plus a small fingerprint, so "same length" can be
// told from "same content".
async function snapshot(page) {
  return page.evaluate(() => {
    const t = (document.body?.innerText ?? "").replace(/\s+/g, " ").trim();
    return {
      chars: t.length,
      fingerprint: t.slice(0, 200),
      nodes: document.querySelectorAll("*").length,
      hasLoading: /loading|starting up|please retry/i.test(t.slice(0, 400)),
    };
  });
}

async function sampleCurve(page, requests) {
  const curve = [];
  const t0 = Date.now();
  for (const at of SAMPLE_AT) {
    const wait = at * 1000 - (Date.now() - t0);
    if (wait > 0) await sleep(wait);
    const s = await snapshot(page);
    curve.push({ t: at, chars: s.chars, nodes: s.nodes, loading: s.hasLoading, reqs: requests.count });
  }
  return curve;
}

async function measureFresh(page, route) {
  const reqs = { count: 0, statuses: [] };
  const onReq = (r) => {
    reqs.count++;
    if (reqs.statuses.length < 40) reqs.statuses.push(`${r.method()} ${new URL(r.url()).pathname}`);
  };
  const onRes = (r) => {
    if (r.status() >= 500 && reqs.statuses.length < 40) reqs.statuses.push(`<${r.status()}> ${new URL(r.url()).pathname}`);
  };
  page.on("request", onReq);
  page.on("response", onRes);
  try {
    await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
    const curve = await sampleCurve(page, reqs);
    return { mode: "fresh", finalPath: new URL(page.url()).pathname, curve, reqs: reqs.statuses };
  } finally {
    page.off("request", onReq);
    page.off("response", onRes);
  }
}

async function measureInApp(page, route, sidebarRoute) {
  const reqs = { count: 0, statuses: [] };
  const onReq = (r) => {
    reqs.count++;
    if (reqs.statuses.length < 40) reqs.statuses.push(`${r.method()} ${new URL(r.url()).pathname}`);
  };
  page.on("request", onReq);
  try {
    await page.goto(`${BASE}${sidebarRoute}`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await sleep(1200);
    // Prefer a real sidebar click; fall back to an in-app history push.
    const clicked = await page.evaluate((target) => {
      const a = document.querySelector(`a[href="${target}"]`);
      if (a) {
        a.click();
        return "click";
      }
      return null;
    }, route);
    if (!clicked) {
      await page.evaluate((target) => {
        history.pushState({}, "", target);
        window.dispatchEvent(new PopStateEvent("popstate"));
      }, route);
    }
    await page.waitForFunction((t) => location.pathname === t, { timeout: 15000 }, route).catch(() => {});
    const curve = await sampleCurve(page, reqs);
    return { mode: "in-app", via: clicked ?? "pushState", finalPath: new URL(page.url()).pathname, curve, reqs: reqs.statuses };
  } finally {
    page.off("request", onReq);
  }
}

async function main() {
  unpackIfNeeded();
  const [email, password] = CREDS[role] ?? [];
  if (!email || !password) throw new Error(`no credentials for role ${role}`);

  const execPath = await chromiumPath();
  const browser = await puppeteer.launch({
    executablePath: execPath,
    headless: true,
    args: [
      "--no-sandbox",
      "--disable-setuid-sandbox",
      "--disable-dev-shm-usage",
      "--disable-gpu",
      "--font-render-hinting=none",
    ],
    env: { ...process.env, LD_LIBRARY_PATH: process.env.LD_LIBRARY_PATH ?? "/tmp/al2023/lib" },
  });

  const results = { role, base: BASE, startedAt: new Date().toISOString(), route: [], measure: [] };

  // One context per role; fresh and in-app measurements share it so the session
  // is identical between the two arms.
  const context = await browser.createBrowserContext();
  const page = await context.newPage();
  await page.setViewport({ width: 1440, height: 900 });
  await login(page, [email, password]);
  results.loginOk = true;

  for (const route of routes) {
    process.stdout.write(`  ${route} `);
    try {
      const inApp = await measureInApp(page, route, "/dashboard");
      const fresh = await measureFresh(page, route);
      const row = { route, inApp, fresh };
      results.measure.push(row);
      const f = fresh.curve.at(-1);
      const i = inApp.curve.at(-1);
      const gap = i.chars - f.chars;
      console.log(
        `fresh ${String(f.chars).padStart(6)}  in-app ${String(i.chars).padStart(6)}  gap ${String(gap).padStart(6)}` +
          `  ${f.finalPath !== route ? `(fresh landed on ${f.finalPath})` : ""}`,
      );
    } catch (err) {
      results.measure.push({ route, error: String(err).slice(0, 200) });
      console.log(`ERROR ${String(err).slice(0, 120)}`);
    }
    writeFileSync(outPath, JSON.stringify(results, null, 2));
  }

  await browser.close();
  writeFileSync(outPath, JSON.stringify(results, null, 2));
  console.log(`\nwrote ${outPath}  (${results.measure.length} routes)`);
}

main().catch((e) => {
  console.error("FATAL", e);
  process.exit(1);
});
