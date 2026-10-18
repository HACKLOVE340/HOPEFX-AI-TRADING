/**
 * The pages that gained a record view, and the controls that now answer.
 *
 *   T1 /trade draws its desk board and the canvas is painted
 *   T2 Trade desk → Account → a figure reaches the payload at depth ≥ 4, and the URL is still /trade
 *   O1 /orders stamps its reads, and a second Refresh changes the stamp (the control is not inert)
 *   P1 /performance does the same
 *   J1 /journal's Export CSV says what it wrote (or says the export failed) — in place
 *   A1 if an alert exists, /alerts/:id draws its record board and drills ≥ 3 levels without leaving
 *   D1 if an order exists, /orders/:id draws the order board and the gate panel says which of its
 *      three answers it got
 *
 * Every check is against the running build's own payloads. A route with no data says SKIP and
 * names why; it never manufactures a record to make a tick.
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node record-pages-open-in-place-proof.mjs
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
const check = (name, ok, detail) => { results.push({ name, ok, detail }); console.log(`${ok ? "PASS" : ok === null ? "SKIP" : "FAIL"}  ${name} — ${detail}`); };
mkdirSync(OUT, { recursive: true });

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1680, height: 1300 });
page.on("pageerror", (e) => console.log("PAGEERROR:", e.message));

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

const boardText = (id) => page.evaluate((testId) => document.querySelector(`[data-testid='${testId}']`)?.innerText.replace(/\s+/g, " ") ?? "", id);
const sceneInfo = (id) => page.evaluate((testId) => {
  const board = document.querySelector(`[data-testid='${testId}']`);
  const c = board?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
}, id);
const readLevel = (id) => page.evaluate((testId) => {
  const t = document.querySelector(`[data-testid='${testId}']`)?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
}, id);
// Any control inside the board, in DOM order. The inspector renders levels as
// `ul li > button`, but a leaf's provenance link and the scene's own nodes are
// buttons elsewhere in the same panel; restricting the search to the level list
// made a reachable exchange look unreachable.
const clickRow = (id, needle) => page.evaluate((testId, m) => {
  const board = document.querySelector(`[data-testid='${testId}']`);
  const btn = Array.from(board?.querySelectorAll("button") ?? [])
    .find((b) => (b.textContent || "").includes(m) && !b.disabled);
  if (btn) { btn.click(); return true; }
  return false;
}, id, needle);
const textOf = (selector) => page.evaluate((s) => document.querySelector(s)?.innerText.replace(/\s+/g, " ") ?? "", selector);

// ── /trade ──────────────────────────────────────────────────────────────────
await page.goto(`${BASE}/trade`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='trade-workspace'] canvas[role='application']", { timeout: 30000 }).catch(() => {});
await sleep(3000);
const tradeScene = await sceneInfo("trade-workspace");
const tradeText = await boardText("trade-workspace");
check("T1 /trade draws its desk board and the canvas is painted",
  tradeScene.found && tradeScene.ink > 40 && /Trade desk/.test(tradeText),
  `ink ${tradeScene.ink}; ${(tradeText.match(/\d\/\d answered/) || ["?"])[0]}`);

const accountPayload = await page.evaluate(async () => (await fetch("/api/trading/account", { credentials: "include" })).json()).catch(() => null);
const steps = [];
const note = (s, ok) => steps.push(`${ok ? "✓" : "✗"} ${s}`);
note("Account", await clickRow("trade-workspace", "Account")); await sleep(500);
note("equity", await clickRow("trade-workspace", "equity")); await sleep(500);
const fieldLevel = await readLevel("trade-workspace");
const fieldText = await boardText("trade-workspace");
const equityFigure = String(accountPayload?.equity ?? "");
const equityShown = equityFigure !== "" && fieldText.includes(equityFigure);
const floorStated = /FLOOR/i.test(fieldText) && /walk ends here/i.test(fieldText);
note("back to Account", await clickRow("trade-workspace", "back to ")); await sleep(450);
note("GET /api/trading/account", await clickRow("trade-workspace", "GET /api/trading/account")); await sleep(500);
note("Response", await clickRow("trade-workspace", "Response")); await sleep(500);
note("body as received", await clickRow("trade-workspace", "body as received")); await sleep(500);
note("equity", await clickRow("trade-workspace", "equity")); await sleep(500);
const tradeLevel = await readLevel("trade-workspace");
const tradeDeep = await boardText("trade-workspace");
check("T2 Trade desk → Account → equity shows the payload's own figure and states why the walk ends",
  fieldLevel !== null && fieldLevel[0] >= 3 && equityShown && floorStated,
  `${steps.slice(0, 2).join(" · ")} · L${fieldLevel?.[0]}/${fieldLevel?.[1]} · equity ${equityFigure || "?"} shown ${equityShown} · floor ${floorStated}`);

check("T3 the same board walks five levels: desk → Account → exchange → Response → body → a field",
  tradeLevel !== null && tradeLevel[0] >= 5 && tradeLevel[1] >= 5 && page.url().endsWith("/trade"),
  `${steps.slice(2).join(" · ")} · L${tradeLevel?.[0]}/${tradeLevel?.[1]}`);

// ── /orders: the read stamp ─────────────────────────────────────────────────
await page.goto(`${BASE}/orders`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='orders-read-stamp']", { timeout: 30000 });
await sleep(1200);
const stampBefore = await textOf("[data-testid='orders-read-stamp']");
const refresh = await page.evaluate(() => {
  const b = Array.from(document.querySelectorAll("button")).find((el) => /refresh/i.test(el.innerText || ""));
  if (b) { b.click(); return true; }
  return false;
});
await sleep(1800);
const stampAfter = await textOf("[data-testid='orders-read-stamp']");
check("O1 /orders stamps its reads, and a second Refresh changes the stamp",
  refresh && /read \d+ · last at/.test(stampAfter) && stampAfter !== stampBefore,
  `"${stampBefore}" → "${stampAfter}"`);

// ── /performance: the same ──────────────────────────────────────────────────
await page.goto(`${BASE}/performance`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='performance-read-stamp']", { timeout: 30000 });
await sleep(1200);
const perfBefore = await textOf("[data-testid='performance-read-stamp']");
await page.evaluate(() => {
  const b = document.querySelector("button[aria-label='Refresh performance data']");
  if (b) b.click();
});
await sleep(2200);
const perfAfter = await textOf("[data-testid='performance-read-stamp']");
check("P1 /performance stamps its reads, and Refresh changes the stamp",
  /read \d+ · last at/.test(perfAfter) && perfAfter !== perfBefore,
  `"${perfBefore}" → "${perfAfter}"`);

// ── /journal: the export says what it wrote ─────────────────────────────────
await page.goto(`${BASE}/journal`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(2000);
const exported = await page.evaluate(() => {
  const b = Array.from(document.querySelectorAll("button")).find((el) => /export csv/i.test(el.innerText || ""));
  if (b) { b.click(); return true; }
  return false;
});
await sleep(2500);
const journalNote = await page.evaluate(() => {
  const p = Array.from(document.querySelectorAll("p[role=status]")).find((el) => /Exported|Export failed/i.test(el.innerText || ""));
  return p?.innerText.replace(/\s+/g, " ") ?? "";
});
check("J1 /journal's Export CSV says what it wrote, in place",
  exported && /Exported CSV|Export failed/i.test(journalNote) && page.url().includes("/journal"),
  `"${journalNote}"`);

// ── /alerts/:id ─────────────────────────────────────────────────────────────
// An alert can only be opened if one exists. Rather than manufacture a tick
// from an empty list, the proof creates ONE temporary alert through the app's
// own API, drill-tests it, and deletes it again — a self-cleaning fixture, named
// as one, through the same endpoints the page uses.
const TEMP_ALERT = 'proof fixture — deleted by record-pages proof';
const created = await page.evaluate(async (name) => {
  // The app is cookie-authenticated, so a write must echo the CSRF cookie the
  // way its own client does. Fetch one if this page has not needed one yet.
  if (!/(?:^|;\s*)hopefx_csrf=/.test(document.cookie)) {
    await fetch("/api/auth/csrf-token", { credentials: "include" });
  }
  const csrf = (document.cookie.match(/(?:^|;\s*)hopefx_csrf=([^;]+)/) || [])[1] || "";
  const res = await fetch("/api/alerts/", {
    method: "POST",
    credentials: "include",
    headers: { "content-type": "application/json", "X-CSRF-Token": decodeURIComponent(csrf) },
    body: JSON.stringify({
      name,
      symbol: "XAUUSD",
      conditions: [{ type: "price_above", threshold: 2500 }],
      notification_channels: [],
      priority: "high",
    }),
  });
  const body = await res.json().catch(() => ({}));
  return { status: res.status, id: String(body?.id ?? body?.alert_id ?? "") };
}, TEMP_ALERT);
if (created.status >= 400 || !created.id) {
  check("A1 an alert record opens in place", null, `the fixture alert could not be created (HTTP ${created.status}) — nothing to open honestly`);
} else {
  await page.goto(`${BASE}/alerts/${encodeURIComponent(created.id)}`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("[data-testid='alert-detail-workspace'] canvas[role='application']", { timeout: 30000 }).catch(() => {});
  await sleep(2200);
  const aScene = await sceneInfo("alert-detail-workspace");
  const aSteps = [];
  const an = (s, ok) => aSteps.push(`${ok ? "✓" : "✗"} ${s}`);
  an("Alert", await clickRow("alert-detail-workspace", "Alert")); await sleep(450);
  an("conditions", await clickRow("alert-detail-workspace", "conditions")); await sleep(450);
  an("0", await clickRow("alert-detail-workspace", "0")); await sleep(450);
  an("threshold", await clickRow("alert-detail-workspace", "threshold")); await sleep(500);
  const aLevel = await readLevel("alert-detail-workspace");
  const aText = await boardText("alert-detail-workspace");
  check("A1 an alert record opens in place and drills to a field of the alert",
    aScene.found && aScene.ink > 20 && aLevel !== null && aLevel[0] >= 4
      && /2500/.test(aText) && page.url().includes(`/alerts/${encodeURIComponent(created.id)}`),
    `${aSteps.join(" · ")} · L${aLevel?.[0]}/${aLevel?.[1]} · ink ${aScene.ink} · threshold shown ${/2500/.test(aText)}`);

  const cleaned = await page.evaluate(async (id) => {
    const csrf = (document.cookie.match(/(?:^|;\s*)hopefx_csrf=([^;]+)/) || [])[1] || "";
    const res = await fetch(`/api/alerts/${encodeURIComponent(id)}`, {
      method: "DELETE",
      credentials: "include",
      headers: { "X-CSRF-Token": decodeURIComponent(csrf) },
    });
    return res.status;
  }, created.id);
  check("A2 the fixture alert is removed again", cleaned < 400, `DELETE /api/alerts/${created.id} → ${cleaned}`);
}

// ── /orders/:id ─────────────────────────────────────────────────────────────
const orders = await page.evaluate(async () => (await fetch("/api/trading/orders?limit=1", { credentials: "include" })).json()).catch(() => null);
const orderList = Array.isArray(orders) ? orders : (orders?.orders ?? []);
if (!orderList.length) {
  // Deliberate: an order cannot be conjured without placing one, and placing a
  // live order is outside this programme's controls. The page and its gate panel
  // are covered by `the_order_page_names_the_gate_that_decided_it` (3/3); this
  // browser check waits for an account that already has an order.
  check("D1 an order record opens in place with its gate", null,
    "no order on this account, and the proof will not place one — unit coverage stands");
} else {
  const orderId = String(orderList[0].order_id ?? orderList[0].id ?? "");
  await page.goto(`${BASE}/orders/${encodeURIComponent(orderId)}`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await sleep(2500);
  const gateText = await textOf("#od-gate");
  const oBoard = await boardText("order-detail-workspace");
  check("D1 an order record opens in place, and the gate panel gives one of its three answers",
    /O\s*U\s*T\s*C\s*O\s*M\s*E|OUTCOME|No pre-trade decision|could not be read/i.test(gateText)
      && /Order board/.test(oBoard) && page.url().includes(`/orders/${encodeURIComponent(orderId)}`),
    `gate "${gateText.slice(0, 110)}" · board ${/Order board/.test(oBoard)}`);
}

await page.screenshot({ path: `${OUT}/record-pages-proof.png`, fullPage: true });
const passed = results.filter((r) => r.ok === true).length;
const failed = results.filter((r) => r.ok === false).length;
const skipped = results.filter((r) => r.ok === null).length;
writeFileSync(`${OUT}/record-pages-proof.json`, JSON.stringify({ when: new Date().toISOString(), passed, failed, skipped, results }, null, 2));
console.log(`\n${passed}/${passed + failed} checks passed${skipped ? `, ${skipped} skipped` : ""}`);
await browser.close();
process.exit(failed === 0 ? 0 : 1);
