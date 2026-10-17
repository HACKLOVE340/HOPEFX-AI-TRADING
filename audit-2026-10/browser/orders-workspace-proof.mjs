/**
 * /orders — the book and the decisions, drilled to the request.
 *
 * O1 the workspace draws, and the canvas names the payload's own counts
 * O2 a refusal opens from the book without leaving /orders
 * O3 it drills: decision → gate → the request that run was hashed over (4 levels)
 * O4 the gate's own words are shown, not a paraphrase
 * O5 the strip under the scene agrees with the decisions payload
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node orders-workspace-proof.mjs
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

let decisionsPayload = null, ordersPayload = null;
page.on("response", async (res) => {
  const u = res.url();
  if (u.includes("/api/trading/risk-decisions") && !/risk-decisions\/rd_/.test(u)) decisionsPayload = await res.json().catch(() => null);
  if (u.includes("/api/trading/orders") && !/orders\/.+/.test(u)) ordersPayload = await res.json().catch(() => null);
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/orders`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(6000);

const ink = await page.evaluate(() => {
  const c = document.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
});

const orders = ordersPayload?.orders ?? [];
const decisions = decisionsPayload?.decisions ?? [];
const label = `Spatial map of ${orders.length} orders and ${decisions.length} pre-trade decisions`;
check("O1 the workspace draws the book and names its own counts",
  Boolean(ink.found) && ink.ink > 50 && ink.label.startsWith(label),
  `canvas ${ink.found ? `ink ${ink.ink}` : "absent"}; aria-label "${(ink.label || "").slice(0, 80)}"`);

// Choose the record BEFORE clicking: the refusal whose run contains a kill_switch gate. The list is
// newest first and new refusals arrive every time any proof places an order, so "the first refusal"
// is a different record on every run — which is how a proof starts passing for the wrong reason.
// `kill_switch` runs on EVERY order (usually permitting), so "has a kill_switch gate" is true of every
// run. The record to read is the one killed BY it: refused_by is the refusing gate.
const target = (decisionsPayload?.decisions ?? []).find(
  (d) => String(d.outcome) === "refused" && String(d.refused_by) === "kill_switch",
);
const targetRefuser = "kill_switch";
const targetReason = ((target?.gates ?? []).find((g) => g.gate === "kill_switch")?.reason ?? "").slice(0, 60);

const firstRow = await page.evaluate((refuser) => {
  const section = document.querySelector("section[aria-label='Order book — spatial record view']");
  const btn = Array.from(section?.querySelectorAll("ul li > button") ?? []).find((b) =>
    (b.textContent || "").includes(`Refused by ${refuser}`),
  );
  const text = btn?.textContent?.trim() ?? null;
  btn?.click();
  return text;
}, targetRefuser);
await sleep(700);

const level = (await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "))).match(/L(\d+)\/(\d+)/);
check("O2 a refusal opens from the book without leaving /orders",
  page.url().includes("/orders") && Boolean(firstRow) && level?.[1] >= "2",
  `opened "${firstRow}" · L${level?.[1]}/${level?.[2]} · url ${page.url().slice(0, 60)}`);

// Two more hops: the gate that stopped it, then the request that run was hashed over.
const clickRow = (match) => page.evaluate((m) => {
  for (const ul of Array.from(document.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, match);

const gateClicked = await clickRow("kill_switch");
await sleep(600);
const requestClicked = await clickRow("Against this request");
await sleep(600);
// The record now ends in its own payload; the walk continues to the bytes, not to a summary.
const requestBody = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
const payloadClicked = await clickRow("as recorded");
await sleep(600);
// One more hop into the field itself: the walk ends at a value, not at a record of values.
const fieldClicked = await clickRow("inputs_hash");
await sleep(700);
const deepest = requestClicked && payloadClicked && fieldClicked;

const body = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
const deepLevel = body.match(/L(\d+)\/(\d+)/);
// The hash must be the one belonging to the record actually being read, not to whichever refusal
// happens to sort first.
const hash = (target?.inputs_hash ?? "").slice(0, 12);
check("O3 the drill reaches the request and the payload behind it",
  gateClicked && deepest && deepLevel?.[1] === deepLevel?.[2] && /as recorded|inputs_hash/.test(body),
  `kill_switch: ${gateClicked} · request: ${requestClicked} · payload: ${payloadClicked} · field: ${fieldClicked} · L${deepLevel?.[1]}/${deepLevel?.[2]}`);
check("O4 the deepest level carries the run's own hash, not a paraphrase", Boolean(hash) && body.includes(hash), `looking for ${hash}…`);
check("O5 the gate's own words survive the drill",
  Boolean(targetReason) && requestBody.includes(targetReason.slice(0, 40)),
  targetReason ? `the ledger's own sentence: "${targetReason}…"` : "no kill_switch refusal in the ledger to read");

const strip = await page.evaluate(() => {
  const s = document.querySelector("section[aria-label='Order book — spatial record view']");
  return s ? s.innerText.replace(/\s+/g, " ") : "";
});
check("O6 the strip under the scene agrees with the decisions payload",
  strip.includes(`${decisions.length} decisions`) && strip.includes(`${decisionsPayload?.refused ?? 0} refused`),
  `payload: ${decisions.length} decisions, ${decisionsPayload?.refused ?? 0} refused`);

await page.evaluate(() => document.querySelector("section[aria-label='Order book — spatial record view']")?.scrollIntoView({ block: "start" }));
await sleep(400);
writeFileSync(`${OUT}/orders-workspace.png`, await page.screenshot({ type: "png" }));
writeFileSync(`${OUT}/orders-workspace-proof.json`, JSON.stringify({
  route: "/orders", takenAt: new Date().toISOString(),
  payload: { orders: orders.length, decisions: decisions.length, refused: decisionsPayload?.refused ?? null },
  canvas: ink, opened: firstRow, level: deepLevel?.[0] ?? null, results,
}, null, 2));

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
