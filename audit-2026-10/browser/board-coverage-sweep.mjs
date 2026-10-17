/**
 * board-coverage-sweep.mjs — every route, asked one question: does it open a record of what it read?
 *
 * The board sweep so far proved individual surfaces. This measures the whole application: for each
 * route in `src/generated/pageReads.ts` (the table derived from the pages' own calls) plus the
 * curated routes, open it as a signed-in superadmin and record
 *
 *   · whether a board mounted — `page-reads` or a `*-workspace` — and whether it painted;
 *   · how many of its sources answered, and the first source's name;
 *   · whether the route stayed put.
 *
 * A route with no board is not automatically a failure: a static page (terms, docs) reads nothing,
 * and the table says so. The failure this looks for is a route that *declares reads* and still
 * shows no record of them — the exact shape of the defect this work exists to remove.
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node board-coverage-sweep.mjs
 * Writes /home/user/board-coverage.json and prints a route table.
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
mkdirSync(OUT, { recursive: true });

// The table the pages generate — read as text so the sweep cannot disagree with the app about
// which routes declare reads.
const tableSrc = readFileSync(new URL("../../frontend/src/generated/pageReads.ts", import.meta.url), "utf8");
const TABLE = JSON.parse(tableSrc.slice(tableSrc.indexOf("{"), tableSrc.lastIndexOf("}") + 1));

// Curated surfaces: their own boards, which the sweep must find instead of `page-reads`.
const CURATED = {
  "/security": "security-workspace", "/notifications": "notifications-workspace", "/kyc": "kyc-workspace",
  "/audit": "audit-workspace", "/leaderboard": "leaderboard-workspace", "/ml-ops": "mlops-workspace",
  "/support": "support-workspace", "/backtest": "backtest-workspace", "/walk-forward": "walk-forward-workspace",
  "/transparency": "transparency-workspace", "/observability": "observability-workspace",
  "/tca": "tca-workspace", "/copy-trading": "copy-trading-workspace", "/academy": "academy-workspace",
  "/prop-firm": "prop-firm-workspace", "/admin": "admin-workspace", "/sub-accounts": "sub-accounts-workspace",
  "/privacy": "privacy-workspace", "/mobile": "mobile-workspace", "/journal": "journal-workspace",
  "/positions": "positions-workspace", "/settings": "settings-workspace", "/replay": "replay-workspace",
  "/pnl": "pnl-workspace", "/analytics": "analytics-workspace",
};

let ready = false;
for (let i = 0; i < 90; i += 1) {
  try {
    const r = await fetch(`${BASE}/api/journal/stats`);
    if (r.status === 401 || r.status === 200) { ready = true; break; }
  } catch { /* not listening yet */ }
  await sleep(1000);
}
if (!ready) { console.error("the API never left startup"); process.exit(2); }

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1680, height: 1200 });
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 2 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 2 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);
await page.evaluate(async () => {
  const regs = await navigator.serviceWorker?.getRegistrations?.() ?? [];
  await Promise.all(regs.map((r) => r.unregister()));
  await Promise.all((await caches.keys()).map((k) => caches.delete(k)));
});

/**
 * Board presence, ink and its own summary.
 *
 * A board is identified by its accessible name — every workspace section ends in
 * `— spatial record view`, and the dashboard's desk names itself `Desk — …` — rather than by a
 * `*-workspace` test id, because the test id is a convention a page can opt out of while the
 * section's name is what a screen reader is told.
 */
const boardState = () => page.evaluate(() => {
  const sections = [...document.querySelectorAll("section[aria-label]")];
  const board = sections.find((b) => /— spatial record view$/.test(b.getAttribute("aria-label") || ""))
    ?? sections.find((b) => /^Desk — /.test(b.getAttribute("aria-label") || ""));
  if (!board) return { found: false };
  const c = board.querySelector("canvas[role='application']");
  let ink = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) ink += 1;
  } catch { ink = -1; }
  const text = board.innerText.replace(/\s+/g, " ");
  const answered = (text.match(/(\d+)\/(\d+) answered/) ?? [])[1] ?? null;
  return { found: true, testid: board.getAttribute("data-testid"), label: board.getAttribute("aria-label"), ink, answered, summary: text.slice(0, 150) };
});

// A `:id` key is a shape, not a URL. Opening it lands on the 404 page — whose own board would be
// counted as the route's — so dynamic routes are counted separately and never swept blind.
const dynamic = Object.keys(TABLE).filter((k) => k.includes(':'));
const routes = [...new Set([...Object.keys(TABLE), ...Object.keys(CURATED)])]
  .filter((k) => !k.includes(':'))
  .sort();
const rows = [];
for (const [i, route] of routes.entries()) {
  const opened = `${BASE}${route}`;
  const row = { route, curated: CURATED[route] ?? null, declares: (TABLE[route] ?? []).length, found: false, answered: null, ink: 0, stayed: true, note: "" };
  try {
    await page.goto(opened, { waitUntil: "domcontentloaded", timeout: 25000 });
    // Up to ~7 s for the board to mount and answer; a page whose reads are slow still gets counted
    // with whatever it had, and the note says so.
    let state = { found: false };
    for (let t = 0; t < 24; t += 1) {
      state = await boardState();
      if (state.found && (state.ink > 0 || Number(state.answered) > 0)) break;
      await sleep(500);
    }
    if (state.found) { await sleep(700); state = { ...state, ...(await boardState()) }; }
    Object.assign(row, { found: state.found, ink: state.ink ?? 0, answered: state.answered, testid: state.testid, summary: state.summary ?? "" });
    row.stayed = new URL(page.url()).pathname === new URL(opened).pathname;
    if (!row.stayed) row.note = `moved to ${new URL(page.url()).pathname}`;
  } catch (err) {
    row.note = String(err).slice(0, 120);
  }
  rows.push(row);
  const mark = row.found ? (Number(row.answered) > 0 ? "✓" : "·") : (row.declares ? "✗" : "–");
  console.log(`${mark} ${route.padEnd(30)} board=${String(row.found).padEnd(5)} answered=${String(row.answered ?? "–").padEnd(5)} ink=${String(row.ink).padEnd(4)} ${row.note}`);
  if (i % 10 === 9) await sleep(300);
}

const declared = rows.filter((r) => r.declares > 0);
const declaredWithoutBoard = declared.filter((r) => !r.found);
const withBoard = rows.filter((r) => r.found);
const answered = rows.filter((r) => Number(r.answered) > 0);
const moved = rows.filter((r) => !r.stayed);

writeFileSync("/home/user/board-coverage.json", JSON.stringify({ at: new Date().toISOString(), routes: rows }, null, 2));
console.log(`\n${rows.length} routes · ${withBoard.length} show a board · ${answered.length} show at least one answered source`);
console.log(`${declared.length} routes declare reads · ${declaredWithoutBoard.length} of them show no board`);
console.log(`${moved.length} routes left their own URL`);
console.log(`${dynamic.length} dynamic routes (a shape, not a URL) not swept: ${dynamic.join(", ")}`);
if (declaredWithoutBoard.length) {
  console.log("DECLARED BUT BLIND:");
  for (const r of declaredWithoutBoard) console.log(` - ${r.route} (${r.declares} reads) ${r.note}`);
}
await browser.close();
process.exit(declaredWithoutBoard.length ? 1 : 0);
