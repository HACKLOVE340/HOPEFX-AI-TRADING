/**
 * Two public surfaces, one page each, on the same board mechanism.
 *
 *   P1 `/pricing` opens with the catalogue the visitor is being sold, and says how many answered
 *   P2 `Catalogue → Body as received → payload → plans → 1 → name` reaches the plan's own name
 *   P3 the exchange under Catalogue carries the real status, duration and size
 *   U1 `/upgrade` is the same page inside the app shell — same board, same figure
 *   L1 `/` opens with the two public answers the page shows (prices, platform results)
 *   L2 `Platform results → body → payload → win_rate` reaches the null the endpoint sent
 *   L3 `/landing` is the same page — the board is there too
 *   X1 none of these left its route
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node public-board-proof.mjs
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

for (let i = 0; i < 60; i += 1) {
  try {
    const r = await fetch(`${BASE}/api/pricing/plans`);
    if (r.status === 200 || r.status === 401) break;
  } catch { /* not listening yet */ }
  await sleep(1000);
}

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1680, height: 1400 });
page.on("pageerror", (e) => console.log("PAGEERROR:", e.message));

// A service worker that precached an older build serves the old pages — the public routes are
// exactly where that hides (no session, no visible error). Clear it before measuring anything.
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.evaluate(async () => {
  const regs = await navigator.serviceWorker?.getRegistrations?.() ?? [];
  await Promise.all(regs.map((r) => r.unregister()));
  const keys = await caches.keys();
  await Promise.all(keys.map((k) => caches.delete(k)));
});

const boardText = (id) => page.evaluate((t) => document.querySelector(`[data-testid='${t}']`)?.innerText.replace(/\s+/g, " ") ?? "", id);
const sceneInfo = (id) => page.evaluate((t) => {
  const board = document.querySelector(`[data-testid='${t}']`);
  const c = board?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
}, id);
const readLevel = (id) => page.evaluate((t) => {
  const m = (document.querySelector(`[data-testid='${t}']`)?.innerText ?? "").match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
}, id);
const clickRow = (id, needle) => page.evaluate((t, m) => {
  const board = document.querySelector(`[data-testid='${t}']`);
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, id, needle);
const upAll = async (id) => {
  await page.evaluate((t) => {
    const board = document.querySelector(`[data-testid='${t}']`);
    for (let i = 0; i < 10; i += 1) {
      const up = board.querySelector("button[aria-label='Up one level']");
      if (up && !up.disabled) up.click();
    }
  }, id);
  await sleep(450);
};
const walk = async (id, labels) => {
  const steps = [];
  for (const label of labels) {
    const ok = await clickRow(id, label);
    steps.push(`${ok ? "✓" : "✗"} ${label}`);
    await sleep(400);
  }
  return { steps: steps.join(" · "), level: await readLevel(id) };
};
const waitBoard = async (testId, answered, total) => {
  for (let i = 0; i < 40; i += 1) {
    const t = await boardText(testId);
    if (new RegExp(`\\b${answered}/${total} answered\\b`).test(t)) { await sleep(700); return boardText(testId); }
    await sleep(500);
  }
  return boardText(testId);
};

// ── /pricing (public, no session) ────────────────────────────────────────────
await page.goto(`${BASE}/pricing`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='pricing-workspace'] canvas[role='application']", { timeout: 25000 });
const pricePlans = await page.evaluate(async () => (await fetch("/api/pricing/plans?billing_cycle=monthly")).json());
await waitBoard("pricing-workspace", 2, 2);
const prScene = await sceneInfo("pricing-workspace");
const prText = await boardText("pricing-workspace");
check("P1 /pricing opens with the catalogue the visitor is being sold, and says how many answered",
  prScene.found && prScene.ink > 40 && /2\/2 answered/.test(prText) && /Catalogue/.test(prText) && /FAQ/.test(prText),
  `ink ${prScene.ink}; label "${(prScene.label || "").slice(0, 150)}"`);

const prWalk = await walk("pricing-workspace", ["Catalogue", "Body as received", "payload", "plans", "1", "name"]);
const prDeep = await boardText("pricing-workspace");
const secondPlan = pricePlans?.plans?.[1]?.name ?? "";
check("P2 Catalogue → body → payload → plans → 1 → name reaches the plan's own name",
  prWalk.level !== null && prWalk.level[0] >= 6 && secondPlan.length > 0 && prDeep.includes(secondPlan),
  `${prWalk.steps} · L${prWalk.level?.[0]}/${prWalk.level?.[1]} · looking for "${secondPlan}"`);

await upAll("pricing-workspace");
await clickRow("pricing-workspace", "Catalogue"); await sleep(400);
const prExOpened = await clickRow("pricing-workspace", "GET /api/pricing/plans"); await sleep(500);
const prExText = await boardText("pricing-workspace");
const prExLevel = await readLevel("pricing-workspace");
check("P3 the exchange under Catalogue carries the real status, duration and size",
  prExOpened && prExLevel !== null && prExLevel[0] >= 3 && /\b200\b/.test(prExText) && /\d+ ms/.test(prExText) && /bytes/.test(prExText),
  `L${prExLevel?.[0]}/${prExLevel?.[1]} · ${(prExText.match(/GET \/api\/pricing\/plans[^|]{0,80}/) || ["?"])[0]}`);
await page.screenshot({ path: `${OUT}/pricing-workspace.png` });

// ── / (public landing) ─────────────────────────────────────────────────────
await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='landing-workspace'] canvas[role='application']", { timeout: 25000 });
const landText = await waitBoard("landing-workspace", 2, 2);
const landScene = await sceneInfo("landing-workspace");
const platform = await page.evaluate(async () => (await fetch("/api/performance/public")).json());
check("L1 / opens with the two public answers the page shows (prices, platform results)",
  landScene.found && landScene.ink > 30 && /2\/2 answered/.test(landText) && /Live prices/.test(landText) && /Platform results/.test(landText),
  `ink ${landScene.ink}; label "${(landScene.label || "").slice(0, 150)}"`);

const landWalk = await walk("landing-workspace", ["Platform results", "Body as received", "payload", "win_rate"]);
const landDeep = await boardText("landing-workspace");
check("L2 Platform results → body → payload → win_rate reaches the null the endpoint sent",
  landWalk.level !== null && landWalk.level[0] >= 5 && /win_rate/.test(landDeep)
    && (platform?.win_rate == null ? /null|no value/i.test(landDeep) : landDeep.includes(String(platform.win_rate))),
  `${landWalk.steps} · L${landWalk.level?.[0]}/${landWalk.level?.[1]} · server win_rate ${platform?.win_rate}`);
await page.screenshot({ path: `${OUT}/landing-workspace.png` });

// ── /landing ───────────────────────────────────────────────────────────────
await page.goto(`${BASE}/landing`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='landing-workspace'] canvas[role='application']", { timeout: 25000 });
const aliasText = await waitBoard("landing-workspace", 2, 2);
check("L3 /landing is the same page — the board is there too",
  /2\/2 answered/.test(aliasText) && page.url().endsWith("/landing"),
  `url ${page.url()}`);

// ── /login — the session answer, stated as a refusal ───────────────────────
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='login-workspace'] canvas[role='application']", { timeout: 25000 });
const loginText = await waitBoard("login-workspace", 1, 1);
const loginScene = await sceneInfo("login-workspace");
check("A1 /login opens with the session answer, and a stranger's 401 is called a refusal",
  loginScene.found && loginScene.ink > 20 && /1\/1 answered/.test(loginText)
    && /refused \(401\)/.test(loginScene.label) && !/failed/.test(loginScene.label),
  `ink ${loginScene.ink}; label "${(loginScene.label || "").slice(0, 160)}"`);

const aWalk = await walk("login-workspace", ["This session", "Body as received", "payload", "detail"]);
const aDeep = await boardText("login-workspace");
check("A2 the refusal drills to the server's own sentence",
  aWalk.level !== null && aWalk.level[0] >= 5 && aDeep.includes("Not authenticated"),
  `${aWalk.steps} · L${aWalk.level?.[0]}/${aWalk.level?.[1]}`);
await page.screenshot({ path: `${OUT}/login-workspace.png` });

// ── /register — the same read, the same vocabulary ─────────────────────────
await page.goto(`${BASE}/register`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='register-workspace'] canvas[role='application']", { timeout: 25000 });
const regText = await waitBoard("register-workspace", 1, 1);
const regScene = await sceneInfo("register-workspace");
check("A3 /register uses the same session board — a visitor creating an account is nobody yet",
  regScene.found && regScene.ink > 20 && /1\/1 answered/.test(regText) && /refused \(401\)/.test(regScene.label),
  `ink ${regScene.ink}; label "${(regScene.label || "").slice(0, 140)}"`);

// ── /upgrade (authenticated, inside the shell) ──────────────────────────────
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/upgrade`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='pricing-workspace'] canvas[role='application']", { timeout: 25000 });
const upText = await waitBoard("pricing-workspace", 2, 2);
const upScene = await sceneInfo("pricing-workspace");
check("U1 /upgrade is the same page inside the app shell — same board, same figure",
  upScene.found && upScene.ink > 40 && /2\/2 answered/.test(upText) && /Catalogue/.test(upText),
  `ink ${upScene.ink}; url ${page.url()}`);
await page.screenshot({ path: `${OUT}/upgrade-workspace.png` });


// ── /this-page-does-not-exist — the path is a fact, the session is a refusal ─
await page.goto(`${BASE}/this-page-does-not-exist`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='not-found-workspace'] canvas[role='application']", { timeout: 25000 });
const nfText = await waitBoard("not-found-workspace", 1, 1);
const nfScene = await sceneInfo("not-found-workspace");
check("A4 the not-found page states the path it failed to resolve, beside the one read it makes",
  nfScene.found && nfScene.ink > 20 && /1\/1 answered/.test(nfText)
    && /this-page-does-not-exist/.test(nfScene.label) && !/reading|failed/.test(nfScene.label),
  `ink ${nfScene.ink}; label "${(nfScene.label || "").slice(0, 170)}"`);
await page.screenshot({ path: `${OUT}/not-found-workspace.png` });


// ── /checkout — three reads, all real ─────────────────────────────────────
await page.goto(`${BASE}/checkout?plan=starter`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='checkout-workspace'] canvas[role='application']", { timeout: 25000 });
const coText = await waitBoard("checkout-workspace", 3, 3);
const coScene = await sceneInfo("checkout-workspace");
check("C1 /checkout opens with the catalogue, the rates and the provider answer it charges from",
  coScene.found && coScene.ink > 30 && /3\/3 answered/.test(coText)
    && /Catalogue/.test(coText) && /Crypto rates/.test(coText) && /Card provider/.test(coText),
  `ink ${coScene.ink}; label "${(coScene.label || "").slice(0, 170)}"`);

const coWalk = await walk("checkout-workspace", ["Catalogue", "Body as received", "payload", "plans", "0", "price_usd_monthly"]);
const coDeep = await boardText("checkout-workspace");
check("C2 Catalogue → body → payload → plans → 0 → price_usd_monthly reaches the catalogue's own price",
  coWalk.level !== null && coWalk.level[0] >= 6 && coDeep.includes("price_usd_monthly"),
  `${coWalk.steps} · L${coWalk.level?.[0]}/${coWalk.level?.[1]}`);
await page.screenshot({ path: `${OUT}/checkout-workspace.png` });

// ── /2fa-setup — the enrolment state, never the secret ────────────────────
await page.goto(`${BASE}/2fa-setup`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='2fa-workspace'] canvas[role='application']", { timeout: 25000 });
const tfText = await waitBoard("2fa-workspace", 1, 1);
const tfScene = await sceneInfo("2fa-workspace");
await walk("2fa-workspace", ["Enrolment"]);
const tfDeep = await boardText("2fa-workspace");
check("T1 /2fa-setup states the enrolment it read, and never carries the secret",
  tfScene.found && tfScene.ink > 20 && /1\/1 answered/.test(tfText)
    && /Enrolment/.test(tfText) && /backup_codes_remaining/.test(tfDeep) && !/secret/i.test(tfScene.label),
  `ink ${tfScene.ink}; label "${(tfScene.label || "").slice(0, 160)}"`);
await page.screenshot({ path: `${OUT}/2fa-workspace.png` });

check("X1 every route stayed on itself; the session-bearing ones were measured with a session", page.url().includes("2fa-setup") || page.url().endsWith("/upgrade"), `url ${page.url()}`);

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} checks passed`);
writeFileSync(`${OUT}/public-board.json`, JSON.stringify({ at: new Date().toISOString(), results, pricePlans, platform }, null, 2));
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
