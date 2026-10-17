/**
 * /superadmin — a figure no source measured must not reach the screen as a number.
 *
 * F-225. The Infrastructure and API panels printed `DB Connections 0`, `Redis Memory 0 MB`,
 * `Avg Response 0ms` and `Error Rate 0.0%` — all payload defaults — and `Uptime 99.9%`, a
 * literal constant. The payload could not express "not measured", so the only honest fix was to
 * give it the vocabulary: `null` plus a reason in `unmeasured`. This proof checks the screen
 * against the payload the page itself received, so it cannot pass by looking tidy.
 *
 *   A1  every figure the payload reports as unmeasured shows a reason on screen
 *   A2  none of those figures is rendered as a number (no `0ms`, `0.0%`, `0 MB`, `99.9%`)
 *   A3  the values that were measured are still shown (a real CPU/memory reading survives)
 *   A4  the health badge says `unknown` when a health input was unmeasured — never `healthy`
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node superadmin-no-phantom-zeros-proof.mjs
 */
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";

const BASE = "http://127.0.0.1:8000", OUT = "/home/user/live-evidence";
const env = (k) => (readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp(`^${k}=(.*)$`, "m")) || [])[1]?.trim() ?? "";
if (!existsSync("/tmp/al2023/lib/libnss3.so")) { for (const n of ["al2023.tar.br","al2023.br"]) { const s = new URL(`./node_modules/@sparticuz/chromium/bin/${n}`, import.meta.url); if (existsSync(s)) { writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(s))); execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023"); break; } } }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
mkdirSync(OUT, { recursive: true });

const results = [];
const check = (name, ok, detail) => { results.push({ name, ok, detail }); console.log(`${ok ? "PASS" : "FAIL"}  ${name} — ${detail}`); };

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage","--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 1200 });

let overview = null;
page.on("response", async (res) => {
  if (res.url().includes("/api/superadmin/overview")) overview = await res.json().catch(() => null);
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 5 });
await Promise.all([ page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(()=>{}), page.click('button[type="submit"]') ]);
await sleep(2000);

await page.goto(`${BASE}/superadmin`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(6000);

const readPanels = () => page.evaluate(() => {
  const pick = (title) => {
    const card = Array.from(document.querySelectorAll("div,section"))
      .find(n => (n.textContent || "").trim().startsWith(title) && (n.textContent || "").length < 900);
    return card ? (card.innerText || "").replace(/\s+/g, " ").trim() : "";
  };
  return {
    infra: pick("Infrastructure"),
    api: pick("API Performance"),
    body: (document.body.innerText || "").replace(/\s+/g, " "),
    badge: (Array.from(document.querySelectorAll("span"))
      .map(n => (n.textContent || "").trim())
      .find(t => /^(HEALTHY|DEGRADED|CRITICAL|UNKNOWN)$/i.test(t)) || null),
  };
});
let view = await readPanels();
if (!view.infra) { await sleep(4000); view = await readPanels(); }
writeFileSync(`${OUT}/superadmin-unmeasured-figures.png`, await page.screenshot({ type: "png" }));

const unmeasured = overview?.unmeasured ?? {};
const shown = `${view.infra} ${view.api} ${view.body}`;

// Only the figures this page renders. A reason for a field the page does not show is not a failure.
const RENDERED = ["db_connections", "redis_memory_mb", "avg_response_ms", "error_rate_pct", "uptime_pct"];
const missingReasons = RENDERED.filter(f => unmeasured[f] && !shown.includes(unmeasured[f].slice(0, 40)));
check("A1 every unmeasured figure shows the reason the server gave",
  Object.keys(unmeasured).length > 0 && missingReasons.length === 0,
  `${Object.keys(unmeasured).length} unmeasured in the payload; rendered reasons missing for: ${missingReasons.join(", ") || "none"}`);

const phantom = [];
if (unmeasured.avg_response_ms) phantom.push(/\b0ms\b/i);
if (unmeasured.error_rate_pct) phantom.push(/\b0\.0%\b/);
if (unmeasured.redis_memory_mb) phantom.push(/\b0 MB\b/);
if (unmeasured.uptime_pct) phantom.push(/\b99\.9%\b/);
const phantomHits = phantom.map(re => {
  const m = shown.match(re);
  if (!m) return null;
  const at = m.index ?? 0;
  return { pattern: String(re), context: shown.slice(Math.max(0, at - 60), at + 40) };
}).filter(Boolean);
check("A2 no unmeasured figure is rendered as a number", phantomHits.length === 0,
  phantomHits.length ? phantomHits.map(h => `${h.pattern} near "${h.context}"`).join(" | ")
                     : `checked ${phantom.length} phantom pattern(s) against the rendered panels`);

const measured = [];
if (overview?.cpu_pct != null) measured.push(`${overview.cpu_pct}%`);
if (overview?.memory_pct != null) measured.push(`${Math.round(overview.memory_pct)}%`);
check("A3 the values that were measured are still on screen",
  measured.length > 0 && measured.some(m => shown.includes(m)),
  `measured cpu/memory = ${JSON.stringify([overview?.cpu_pct, overview?.memory_pct])}; looked for ${measured.join(" or ")}`);

// A verdict must never be better than its evidence. `healthy` is forbidden when an input is
// missing; `degraded` is allowed because a measured bad reading (CPU at 100%) outranks not-knowing.
const healthInputs = ["error_rate_pct", "cpu_pct", "memory_pct"];
const anyUnmeasured = healthInputs.filter(f => overview?.[f] == null);
const badge = (view.badge || "").toUpperCase();
const verdictOk = anyUnmeasured.length ? badge !== "HEALTHY" && badge !== "" : badge === (overview?.system_health || "").toUpperCase();
check("A4 the health verdict is never better than its evidence",
  verdictOk,
  `badge "${view.badge}" · payload "${overview?.system_health}" · unmeasured inputs: ${anyUnmeasured.join(", ") || "none"} · measured cpu ${overview?.cpu_pct}%`);

const json = {
  route: "/superadmin", takenAt: new Date().toISOString(),
  payload: { system_health: overview?.system_health, unmeasured: Object.keys(unmeasured), cpu_pct: overview?.cpu_pct, memory_pct: overview?.memory_pct },
  rendered: { badge: view.badge, infra: view.infra.slice(0, 400), api: view.api.slice(0, 400) },
  results,
};
writeFileSync(`${OUT}/superadmin-no-phantom-zeros-proof.json`, JSON.stringify(json, null, 2));
console.log(`\n${results.filter(r => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every(r => r.ok) ? 0 : 1);
