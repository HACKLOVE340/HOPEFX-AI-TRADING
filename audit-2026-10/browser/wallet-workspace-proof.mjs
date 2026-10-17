/**
 * /wallet — the statements, and the one claim the page refuses to make.
 *
 *   W1 the board draws, and its label repeats the payload's own figures
 *   W2 a balance with a silent ledger is stated as unreconciled — no edge is implied
 *   W3 wallet → Plan → Features → paper_trading → as recorded, five levels on /wallet
 *   W4 the balance record shows `sources agree —` with the reason, not a tick
 *   W5 Re-read is a read: it refetches and restamps, and moves no money
 *   W6 the figure on screen equals the payload's, to the cent
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node wallet-workspace-proof.mjs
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
page.on("dialog", (d) => d.accept());
let billingReads = 0;
page.on("response", (r) => { if (r.url().includes("/api/billing/balance")) billingReads += 1; });

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/wallet`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='wallet-workspace'] canvas[role='application']", { timeout: 25000 }).catch(() => {});
await sleep(1800);

const fetchJSON = (path) => page.evaluate(async (p) => (await fetch(p, { credentials: "include" })).json(), path);
const boardText = () => page.evaluate(() => document.querySelector("[data-testid='wallet-workspace']")?.innerText.replace(/\s+/g, " ") ?? "");
const sceneInfo = () => page.evaluate(() => {
  const board = document.querySelector("[data-testid='wallet-workspace']");
  const c = board?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
});
const waitForInk = async (min = 20, timeout = 10000) => {
  const started = Date.now();
  let info = await sceneInfo();
  while ((!info.found || info.ink < min) && Date.now() - started < timeout) { await sleep(300); info = await sceneInfo(); }
  return info;
};
const readLevel = () => page.evaluate(() => {
  const t = document.querySelector("[data-testid='wallet-workspace']")?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
});
const clickRow = (needle) => page.evaluate((m) => {
  const board = document.querySelector("[data-testid='wallet-workspace']");
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle);
const goUp = async (times = 1) => {
  for (let i = 0; i < times; i += 1) {
    await page.evaluate(() => {
      const btn = document.querySelector("[data-testid='wallet-workspace'] button[aria-label='Up one level']");
      if (btn && !btn.disabled) btn.click();
    });
    await sleep(350);
  }
};

// ── W1: the board draws and repeats the payload ─────────────────────────────
const balance = await fetchJSON("/api/billing/balance");
const txn = await fetchJSON("/api/billing/transactions");
const sub = await fetchJSON("/api/billing/subscription");
const cards = await fetchJSON("/api/billing/payment-methods");
const money = (v) => (typeof v === "number" ? `$${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : "no balance");
const firstScene = await waitForInk();
const label = firstScene.label || "";
check("W1 the board draws, and its label names the payload's own figures",
  firstScene.found && firstScene.ink > 20
    && label.includes(money(balance.balance))
    && label.includes(`${txn.total ?? txn.transactions.length} ledger entr`)
    && label.includes(`${(cards.methods ?? []).length} payment method`)
    && label.includes(sub.tier ?? sub.plan),
  `ink ${firstScene.ink}; balance ${money(balance.balance)}; ledger ${txn.total}; plan ${sub.tier}; label "${label.slice(0, 118)}"`);

// ── W2: the silence of the ledger is stated, and no edge claims agreement ───
const ledgerOpened = await clickRow("Ledger");
await sleep(800);
const atLedger = await boardText();
const sceneText = await page.evaluate(() => document.querySelector("[data-testid='wallet-workspace'] canvas[role='application']")?.getAttribute("aria-label") || "");
const footer = await boardText();
check("W2 a balance with a silent ledger is stated unreconciled, with no edge",
  ledgerOpened && /The ledger has no entries/.test(atLedger)
    && balance.sources_agree === null && balance.ledger_balance === null
    && /not reconciled/.test(footer) && !/broker = ledger/.test(sceneText),
  `ledger floor "${(atLedger.match(/The ledger has no entries[^.]*/) || ["(missing)"])[0]}"; payload sources_agree=${balance.sources_agree}, ledger_balance=${balance.ledger_balance}; chip says "${(footer.match(/not reconciled/) || ["(missing)"])[0]}"`);

// ── W3: five levels to the granted feature ─────────────────────────────────
await goUp(1);
const opened = [];
const note = (step, ok) => opened.push(`${ok ? "✓" : "✗"} ${step}`);
note("Plan", await clickRow("Plan")); await sleep(600);
note("Features", await clickRow("Features")); await sleep(600);
note("paper_trading", await clickRow("paper_trading")); await sleep(600);
note("as recorded", await clickRow("as recorded")); await sleep(600);
const level = await readLevel();
const deepText = await boardText();
check("W3 wallet → Plan → Features → paper_trading → as recorded, on /wallet",
  page.url().startsWith(`${BASE}/wallet`) && level && level[0] >= 5
    && /paper_trading/.test(deepText) && (sub.features ?? []).includes("paper_trading"),
  `${opened.join(" · ")} · L${level?.[0]}/${level?.[1]} · url ${page.url().slice(0, 46)}`);

// Photograph the surface with the record open at its deepest value.
await page.evaluate(() => document.querySelector("[data-testid='wallet-workspace']")?.scrollIntoView({ block: "start" }));
await sleep(500);
await page.screenshot({ path: `${OUT}/wallet-workspace.png` });

// ── W4: the balance record refuses to tick "sources agree" ─────────────────
await goUp(4);
const balanceOpened = await clickRow("Balance");
await sleep(700);
const reason = await page.evaluate(() => {
  const board = document.querySelector("[data-testid='wallet-workspace']");
  const cell = Array.from(board.querySelectorAll("td[title]")).find((td) => /nothing was compared/i.test(td.getAttribute("title") || ""));
  return cell ? cell.getAttribute("title") : "";
});
const agreeRow = await page.evaluate(() => {
  const board = document.querySelector("[data-testid='wallet-workspace']");
  const row = Array.from(board.querySelectorAll("tr")).find((tr) => /sources agree/i.test(tr.textContent || ""));
  return row ? row.innerText.replace(/\s+/g, " ").trim() : "";
});
check("W4 the balance record says 'not compared' and why — never a tick",
  balanceOpened && /nothing was compared/i.test(reason) && /—/.test(agreeRow) && balance.sources_agree === null,
  `row "${agreeRow}"; reason "${reason.slice(0, 96)}"`);

// ── W5: Re-read is a read ──────────────────────────────────────────────────
const stamp = () => page.evaluate(() => (document.querySelector("[data-testid='wallet-workspace']")?.innerText.match(/read (\d\d:\d\d:\d\d)/) || [])[1] ?? "");
const stampBefore = await stamp();
const readsBefore = billingReads;
await sleep(1200);
const pressed = await page.evaluate(() => {
  const btn = Array.from(document.querySelectorAll("[data-testid='wallet-workspace'] button")).find((b) => /Re-read/.test(b.textContent || ""));
  if (btn) { btn.click(); return true; }
  return false;
});
await sleep(2600);
const stampAfter = await stamp();
const readsAfter = billingReads;
check("W5 Re-read refetches and restamps — it moves no money",
  pressed && readsAfter > readsBefore && Boolean(stampAfter) && stampAfter !== stampBefore,
  `${pressed ? "pressed" : "NOT FOUND"} · /billing/balance reads ${readsBefore} → ${readsAfter} · stamp ${stampBefore || "—"} → ${stampAfter || "—"}`);

// ── W6: the figure equals the payload, and the page is still /wallet ───────
const body = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
const shown = money(balance.balance ?? null);
const count = (body.match(new RegExp(shown.replace(/[$.,]/g, "\\$&"), "g")) || []).length;
check("W6 the figure on screen equals the payload's, on /wallet",
  count >= 1 && page.url().startsWith(`${BASE}/wallet`) && /Wallet|Balance/i.test(body),
  `"${shown}" appears ${count}×; url ${page.url().slice(0, 46)}`);

const passed = results.filter((r) => r.ok).length;
writeFileSync(`${OUT}/wallet-workspace.json`, JSON.stringify({ passed, total: results.length, at: new Date().toISOString(), depth: level, payload: { balance, subscription: sub, entries: txn.total, methods: (cards.methods ?? []).length }, results }, null, 2));
console.log(`\n${passed}/${results.length} checks passed · ${OUT}/wallet-workspace.png`);
await browser.close();
process.exit(passed === results.length ? 0 : 1);
