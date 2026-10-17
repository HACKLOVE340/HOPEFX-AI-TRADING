/**
 * /dashboard — the desk, in place.
 *
 * D1 the scene draws, and its label names the payload's own counts
 * D2 a figure opens from the scene's page and walks to its payload (a value, with a floor reason)
 * D3 a limit with an exact live reading shows the reading and its basis
 * D4 a limit with no reading says so — it does not render as zero
 * D5 the headroom check acts in place: over capacity breaches, under capacity fits
 * D6 the halt badge is the payload's answer, not the page's guess
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node desk-workspace-proof.mjs
 */
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";

const BASE = "http://127.0.0.1:8000", OUT = "/home/user/live-evidence";
const env = (k) => (readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp(`^${k}=(.*)$`, "m")) || [])[1]?.trim() ?? "";
if (!existsSync("/tmp/al2023/lib/libnss3.so")) {
  for (const n of ["al2023.tar.br", "al2023.br"]) {
    const s = new URL(`./node_modules/@sparticuz/chromium/bin/${n}`, import.meta.url);
    if (existsSync(s)) { writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(s))); execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023"); break; }
  }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const check = (n, ok, d) => { results.push({ name: n, ok, detail: d }); console.log(`${ok ? "PASS" : "FAIL"}  ${n} — ${d}`); };
mkdirSync(OUT, { recursive: true });

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1680, height: 1200 });

let limitsPayload = null, accountPayload = null;
page.on("response", async (res) => {
  const u = res.url();
  if (u.endsWith("/api/trading/risk-limits")) limitsPayload = await res.json().catch(() => null);
  if (u.endsWith("/api/trading/account")) accountPayload = await res.json().catch(() => null);
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/dashboard`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(7000);

const scene = await page.evaluate(() => {
  const section = document.querySelector("section[aria-label='Desk — account, limits and decisions']");
  const c = section?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
});

const limitCount = limitsPayload?.limits?.length ?? 0;
check("D1 the desk draws and names the payload's counts",
  Boolean(scene.found) && scene.ink > 50 && scene.label.includes(`${limitCount} limits`),
  `canvas ink ${scene.ink}; "${(scene.label || "").slice(0, 90)}"`);

const clickRow = (needle) => page.evaluate((m) => {
  for (const ul of Array.from(document.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").trim().startsWith(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle);

const sectionText = () => page.evaluate(() => {
  const s = document.querySelector("section[aria-label='Desk — account, limits and decisions']");
  return s ? s.innerText.replace(/\s+/g, " ") : "";
});

// ── D2: a figure, walked to the payload ──────────────────────────────────────
const openedEquity = await clickRow("Equity");
await sleep(500);
const asRecorded = await clickRow("as recorded");
await sleep(500);
const leaf = await clickRow("balance");
await sleep(500);
const d2 = await sectionText();
const d2Level = d2.match(/L(\d+)\/(\d+)/);
check("D2 a figure walks to its payload and stops at a value",
  openedEquity && asRecorded && leaf && /this is a value, not a collection/.test(d2) && Number(d2Level?.[1]) >= 4,
  `opened equity: ${openedEquity} · as recorded: ${asRecorded} · balance: ${leaf} · L${d2Level?.[1]}/${d2Level?.[2]}`);

// ── D3: a paired limit shows its live reading ────────────────────────────────
const backToRoot = async () => { await page.evaluate(() => { for (let i = 0; i < 8; i += 1) { const b = document.querySelector("button[aria-label='Up one level']"); if (b && !b.disabled) b.click(); } }); await sleep(500); };
await backToRoot();
const openedLimit = await clickRow("Max position size");
await sleep(500);
const openedUsage = await clickRow("Usage");
await sleep(500);
const d3 = await sectionText();
const paired = limitsPayload?.limits?.find((l) => l.key === "max_position_size_pct");
const liveReading = limitsPayload?.used?.largest_position_pct;
check("D3 a paired limit opens its live reading and its basis",
  openedLimit && openedUsage && d3.includes(String(liveReading)) && /largest single position/.test(d3),
  `limit ${paired?.value}% · live ${liveReading}% · basis shown: ${/largest single position/.test(d3)}`);

// ── D4: an unpaired limit states the absence ─────────────────────────────────
await backToRoot();
const openedUnpaired = await clickRow("Hard risk per trade");
await sleep(500);
const d4 = await sectionText();
check("D4 a limit with no usage reading says so instead of showing zero",
  openedUnpaired && /as recorded/.test(d4) && !/Unmeasured · 0/.test(d4),
  `opened: ${openedUnpaired} · shows "as recorded": ${/as recorded/.test(d4)}`);

// ── D5: the headroom check acts in place ────────────────────────────────────
const typeNotional = async (value) => {
  await page.click("#desk-notional", { clickCount: 3 });
  await page.type("#desk-notional", String(value));
  await sleep(350);
  const line = await page.evaluate(() => document.getElementById("desk-headroom")?.textContent?.replace(/\s+/g, " ") ?? "");
  return line;
};
const capacity = (accountPayload?.equity ?? 0) * ((limitsPayload?.limits?.find((l) => l.key === "max_position_size_pct")?.value ?? 0) / 100);
const over = await typeNotional(Math.ceil(capacity * 2));
const under = await typeNotional(Math.floor(capacity / 2));
check("D5 the check computes a verdict in place, from the server's own limits",
  /would breach a limit/.test(over) && /fits the stated limits/.test(under),
  `capacity ${capacity}: over → "${over.slice(0, 46)}…" · under → "${under.slice(0, 46)}…"`);

// ── D6: the halt badge is the payload's answer ──────────────────────────────
const body = await sectionText();
const halted = limitsPayload?.used?.halted === true;
check("D6 the halt badge is the payload's answer",
  halted ? /halted ·/.test(body) : /trading not halted/.test(body),
  `payload halted=${halted}; badge ${/trading not halted/.test(body) ? "not halted" : "halted"}`);

await page.evaluate(() => document.querySelector("section[aria-label='Desk — account, limits and decisions']")?.scrollIntoView({ block: "start" }));
await sleep(400);
writeFileSync(`${OUT}/desk-workspace.png`, await page.screenshot({ type: "png" }));
writeFileSync(`${OUT}/desk-workspace-proof.json`, JSON.stringify({
  route: "/dashboard", takenAt: new Date().toISOString(),
  payload: { equity: accountPayload?.equity ?? null, limits: limitCount, halted },
  canvas: scene, level: d2Level?.[0] ?? null, headroom: { over, under }, results,
}, null, 2));

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
