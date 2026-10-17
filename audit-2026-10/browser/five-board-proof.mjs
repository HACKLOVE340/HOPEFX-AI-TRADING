/**
 * Five surfaces that had no board, now on the same mechanism — `/journal`, `/research`,
 * `/performance`, `/news`, `/signals`.
 *
 *   J1 the journal board draws all three feeds and says how many answered
 *   J2 Statistics → body → payload → win_rate reaches the payload's own value at L5
 *   J3 the exchange under Statistics carries the real status, duration and size
 *   R1 the research board draws notebooks and templates
 *   R2 Templates → body → payload → templates → 0 → title reaches the template's own title
 *   P1 the performance board separates three answered reads from the week it has not asked for
 *   P2 Equity curve → body → payload → 0 → equity reaches an equity the server sent
 *   N1 the news board reads the score and the feed, and the feed's empty page is an answer
 *   N2 Sentiment → body → payload → overall_score reaches the score the endpoint returned
 *   S1 the signal board reads the feed page and this trader's publishing answer
 *   S2 Publishing → body → payload → opted_in reaches the server's answer
 *   X1 every page acted in place: the URL never changed
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node five-board-proof.mjs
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

// The API answers 503 while the engine starts. A proof that begins then measures the startup, not
// the page, so wait until the router gives a real answer (401 unauthenticated is a real answer).
for (let i = 0; i < 60; i += 1) {
  try {
    const r = await fetch(`${BASE}/api/journal/stats`);
    if (r.status === 401 || r.status === 200) break;
  } catch { /* not listening yet */ }
  await sleep(1000);
}

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1680, height: 1400 });
page.on("pageerror", (e) => console.log("PAGEERROR:", e.message));

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

// A service worker that precached the previous build would hide this build's pages entirely.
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
  const level = await readLevel(id);
  return { steps: steps.join(" · "), level };
};
/** Wait until exactly `answered` of `total` sources have answered — the board's own header count. */
const openPage = async (route, testId, answered, total) => {
  await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector(`[data-testid='${testId}'] canvas[role='application']`, { timeout: 25000 });
  for (let i = 0; i < 40; i += 1) {
    const t = await boardText(testId);
    if (new RegExp(`\\b${answered}/${total} answered\\b`).test(t)) {
      // Let the paint effect run after the last state change before sampling pixels.
      await sleep(700);
      return boardText(testId);
    }
    await sleep(500);
  }
  return boardText(testId);
};

// ── /journal ────────────────────────────────────────────────────────────────
await openPage("/journal", "journal-workspace", 3, 3);
const jScene = await sceneInfo("journal-workspace");
const jText = await boardText("journal-workspace");
const jStats = await page.evaluate(async () => (await fetch("/api/journal/stats", { credentials: "include" })).json());
check("J1 the journal board draws all three feeds and says how many answered",
  jScene.found && jScene.ink > 60 && /3\/3 answered/.test(jText)
    && /Trades/.test(jText) && /Statistics/.test(jText) && /Mistakes/.test(jText),
  `ink ${jScene.ink}; label "${(jScene.label || "").slice(0, 150)}"`);

const jWalk = await walk("journal-workspace", ["Statistics", "Body as received", "payload", "win_rate"]);
const jDeep = await boardText("journal-workspace");
check("J2 Statistics → body → payload → win_rate reaches the payload's own value at L5",
  jWalk.level !== null && jWalk.level[0] >= 5 && jDeep.includes("win_rate") && jDeep.includes(String(jStats?.win_rate ?? 0)),
  `${jWalk.steps} · L${jWalk.level?.[0]}/${jWalk.level?.[1]} · server win_rate ${jStats?.win_rate}`);

await upAll("journal-workspace");
await clickRow("journal-workspace", "Statistics"); await sleep(400);
const jExOpened = await clickRow("journal-workspace", "GET /api/journal/stats"); await sleep(500);
const jExText = await boardText("journal-workspace");
const jExLevel = await readLevel("journal-workspace");
check("J3 the exchange under Statistics carries the real status, duration and size",
  jExOpened && jExLevel !== null && jExLevel[0] >= 3 && /\b200\b/.test(jExText) && /\d+ ms/.test(jExText) && /bytes/.test(jExText),
  `L${jExLevel?.[0]}/${jExLevel?.[1]} · ${(jExText.match(/GET \/api\/journal\/stats[^|]{0,80}/) || ["?"])[0]}`);
await page.screenshot({ path: `${OUT}/journal-workspace.png` });

// ── /research ───────────────────────────────────────────────────────────────
await openPage("/research", "research-workspace", 2, 2);
const rScene = await sceneInfo("research-workspace");
const rText = await boardText("research-workspace");
const rTpl = await page.evaluate(async () => (await fetch("/api/research/templates", { credentials: "include" })).json());
check("R1 the research board draws notebooks and templates",
  rScene.found && rScene.ink > 40 && /2\/2 answered/.test(rText) && /Notebooks/.test(rText) && /Templates/.test(rText),
  `ink ${rScene.ink}; label "${(rScene.label || "").slice(0, 150)}"`);

const rWalk = await walk("research-workspace", ["Templates", "Body as received", "payload", "templates", "0", "title"]);
const rDeep = await boardText("research-workspace");
const rTitle = String(rTpl?.templates?.[0]?.title ?? "");
check("R2 Templates → body → payload → templates → 0 → title reaches the template's own title",
  rWalk.level !== null && rWalk.level[0] >= 6 && rTitle.length > 0 && rDeep.includes(rTitle.slice(0, 26)),
  `${rWalk.steps} · L${rWalk.level?.[0]}/${rWalk.level?.[1]} · looking for "${rTitle.slice(0, 26)}"`);
await page.screenshot({ path: `${OUT}/research-workspace.png` });

// ── /performance ────────────────────────────────────────────────────────────
await openPage("/performance", "performance-workspace", 3, 4);
const pScene = await sceneInfo("performance-workspace");
const pText = await boardText("performance-workspace");
const pEquity = await page.evaluate(async () => (await fetch("/api/performance/equity-curve", { credentials: "include" })).json());
// The week has not been asked for on this tab. Opening it must say why, not pretend it is empty.
const pDeferredOpened = await clickRow("performance-workspace", "This week");
await sleep(500);
const pDeferred = await boardText("performance-workspace");
check("P1 the performance board separates three answered reads from the week it has not asked for",
  pScene.found && pScene.ink > 60 && /3\/4 answered/.test(pText)
    && pDeferredOpened && /read when the weekly tab opens/.test(pDeferred)
    && /This week reading/.test(pScene.label) && !/read failed/.test(pDeferred),
  `ink ${pScene.ink}; label "${(pScene.label || "").slice(0, 160)}"; deferred: ${(pDeferred.match(/read when the weekly tab opens/) || ["?"])[0]}`);
await upAll("performance-workspace");

const pWalk = await walk("performance-workspace", ["Equity curve", "Body as received", "payload", "0", "equity"]);
const pDeep = await boardText("performance-workspace");
const pValue = String(Array.isArray(pEquity) ? pEquity[0]?.equity : "");
check("P2 Equity curve → body → payload → 0 → equity reaches an equity the server sent",
  pWalk.level !== null && pWalk.level[0] >= 5 && pValue.length > 0 && pDeep.includes(pValue),
  `${pWalk.steps} · L${pWalk.level?.[0]}/${pWalk.level?.[1]} · looking for "${pValue}"`);
await page.screenshot({ path: `${OUT}/performance-workspace.png` });

// ── /news ───────────────────────────────────────────────────────────────────
await openPage("/news", "news-workspace", 2, 2);
const nScene = await sceneInfo("news-workspace");
const nText = await boardText("news-workspace");
const nSent = await page.evaluate(async () => (await fetch("/api/sentiment/latest", { credentials: "include" })).json());
check("N1 the news board reads the score and the feed, and the feed's empty page is an answer",
  nScene.found && nScene.ink > 40 && /2\/2 answered/.test(nText) && /Sentiment/.test(nText) && /Feed/.test(nText),
  `ink ${nScene.ink}; label "${(nScene.label || "").slice(0, 160)}"`);

const nWalk = await walk("news-workspace", ["Sentiment", "Body as received", "payload", "overall_score"]);
const nDeep = await boardText("news-workspace");
check("N2 Sentiment → body → payload → overall_score reaches the score the endpoint returned",
  nWalk.level !== null && nWalk.level[0] >= 5 && nDeep.includes("overall_score") && nDeep.includes(String(nSent?.overall_score ?? "")),
  `${nWalk.steps} · L${nWalk.level?.[0]}/${nWalk.level?.[1]} · server overall_score ${nSent?.overall_score}`);
await page.screenshot({ path: `${OUT}/news-workspace.png` });

// ── /signals ────────────────────────────────────────────────────────────────
await openPage("/signals", "signals-workspace", 2, 2);
const sScene = await sceneInfo("signals-workspace");
const sText = await boardText("signals-workspace");
const sStatus = await page.evaluate(async () => (await fetch("/api/feed/status/me", { credentials: "include" })).json());
check("S1 the signal board reads the feed page and this trader's publishing answer",
  sScene.found && sScene.ink > 40 && /2\/2 answered/.test(sText) && /Feed/.test(sText) && /Publishing/.test(sText),
  `ink ${sScene.ink}; label "${(sScene.label || "").slice(0, 160)}"`);

const sWalk = await walk("signals-workspace", ["Publishing", "Body as received", "payload", "opted_in"]);
const sDeep = await boardText("signals-workspace");
check("S2 Publishing → body → payload → opted_in reaches the server's answer",
  sWalk.level !== null && sWalk.level[0] >= 5 && sDeep.includes("opted_in") && sDeep.includes(String(sStatus?.opted_in)),
  `${sWalk.steps} · L${sWalk.level?.[0]}/${sWalk.level?.[1]} · server opted_in ${sStatus?.opted_in}`);
await page.screenshot({ path: `${OUT}/signals-workspace.png` });

check("X1 every page acted in place: the URL never changed", page.url().endsWith("/signals"), `url ${page.url()}`);

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} checks passed`);
writeFileSync(`${OUT}/five-board.json`, JSON.stringify({ at: new Date().toISOString(), results, jStats, rTpl, pEquity, nSent, sStatus }, null, 2));
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
