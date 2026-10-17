/**
 * /intelligence — the console opens on its sources, and every source is a record.
 *
 *   I1 the mesh draws, and its label counts the slices the console actually polled
 *   I2 the walk reaches a measured payload value — Command center → Ready → ML health → as recorded
 *   I3 a degraded slice ends on the refusal; if none is degraded, the proof says so instead
 *   I4 Re-read all refetches the slices
 *   I5 no relation is drawn between sources, and the record says why
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node intelligence-mesh-proof.mjs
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
let priceReads = 0;
page.on("response", (r) => { if (r.url().includes("/api/trading/prices")) priceReads += 1; });

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/intelligence`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("[data-testid='source-mesh'] canvas[role='application']", { timeout: 25000 }).catch(() => {});
await sleep(2200);

const sceneInfo = () => page.evaluate(() => {
  const board = document.querySelector("[data-testid='source-mesh']");
  const c = board?.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  let painted = 0;
  try {
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < d.length; i += 4 * 97) if (d[i] > 0) painted += 1;
  } catch { return { found: true, ink: -1 }; }
  return { found: true, ink: painted, label: c.getAttribute("aria-label") || "" };
});
const waitForInk = async (min = 20, timeout = 12000) => {
  const started = Date.now();
  let info = await sceneInfo();
  while ((!info.found || info.ink < min) && Date.now() - started < timeout) { await sleep(300); info = await sceneInfo(); }
  return info;
};
const boardText = () => page.evaluate(() => document.querySelector("[data-testid='source-mesh']")?.innerText.replace(/\s+/g, " ") ?? "");
const readLevel = () => page.evaluate(() => {
  const t = document.querySelector("[data-testid='source-mesh']")?.innerText ?? "";
  const m = t.match(/L(\d+)\/(\d+)/);
  return m ? [Number(m[1]), Number(m[2])] : null;
});
const clickRow = (needle) => page.evaluate((m) => {
  const board = document.querySelector("[data-testid='source-mesh']");
  for (const ul of Array.from(board.querySelectorAll("ul"))) {
    const btn = Array.from(ul.querySelectorAll("li > button")).find((b) => (b.textContent || "").includes(m));
    if (btn) { btn.click(); return true; }
  }
  return false;
}, needle);
const goUp = async (times = 1) => {
  for (let i = 0; i < times; i += 1) {
    await page.evaluate(() => {
      const btn = document.querySelector("[data-testid='source-mesh'] button[aria-label='Up one level']");
      if (btn && !btn.disabled) btn.click();
    });
    await sleep(350);
  }
};

// ── I1: the mesh draws and its label counts what the console polled ─────────
const firstScene = await waitForInk();
const label = firstScene.label || "";
const counts = await page.evaluate(() => {
  const t = document.querySelector("[data-testid='source-mesh']")?.innerText.replace(/\s+/g, " ") ?? "";
  return {
    text: t,
    sources: (t.match(/(\d+) sources/) || [])[1] ?? "",
    ready: (t.match(/(\d+) ready/) || [])[1] ?? "",
    degraded: (t.match(/(\d+) degraded/) || [])[1] ?? "",
  };
});
check("I1 the mesh draws, and its label counts the slices the console polled",
  firstScene.found && firstScene.ink > 20
    && /\d+ sources polled, \d+ ready, \d+ degraded/.test(label)
    && Number(counts.sources) === 9,
  `ink ${firstScene.ink}; strip "${counts.text.slice(0, 90)}"; label "${label.slice(0, 104)}"`);

// ── I2: five levels to a measured value ────────────────────────────────────
const opened = [];
const note = (step, ok) => opened.push(`${ok ? "✓" : "✗"} ${step}`);
await goUp(1);
note("Ready", await clickRow("Ready")); await sleep(500);
note("ML health", await clickRow("ML health")); await sleep(500);
note("as recorded", await clickRow("as recorded")); await sleep(500);
const hasOos = await clickRow("oos_accuracy"); await sleep(500);
const level = await readLevel();
const deepText = await boardText();
const mlHealth = await page.evaluate(async () => (await fetch("/api/ml/health", { credentials: "include" })).json());
const oos = mlHealth?.oos_accuracy ?? null;
check("I2 the walk reaches the model's measured OOS value, on /intelligence",
  hasOos && page.url().startsWith(`${BASE}/intelligence`) && level && level[0] >= 5
    && (oos === null ? /null — the source returned no value/.test(deepText) : deepText.includes(String(oos))),
  `${opened.join(" · ")} · L${level?.[0]}/${level?.[1]} · payload oos_accuracy=${oos} · shown ${oos === null ? (/(null — the source returned no value)/.test(deepText) ? "the null reason" : "NO") : deepText.includes(String(oos)) ? "yes" : "NO"}`);

// Photograph the surface at its deepest value.
await page.evaluate(() => document.querySelector("[data-testid='source-mesh']")?.scrollIntoView({ block: "start" }));
await sleep(400);
await page.screenshot({ path: `${OUT}/intelligence-mesh.png` });

// ── I3: a degraded slice ends on the refusal, or the proof records none ────
const states = await page.evaluate(async () => {
  const paths = ["/api/trading/prices", "/api/trading/brain-state", "/api/trading/risk", "/api/ml/health", "/api/data-layer/health", "/api/trading/symbols", "/api/accounts/teams", "/api/backtesting/list", "/api/backtesting/walk-forward"];
  const out = {};
  for (const p of paths) {
    try { const r = await fetch(p, { credentials: "include" }); out[p] = r.status; } catch { out[p] = "ERR"; }
  }
  return out;
});
const failed = Object.entries(states).filter(([, status]) => status !== 200);
const degradedCount = await page.evaluate(() => {
  const t = document.querySelector("[data-testid='source-mesh']")?.innerText.replace(/\s+/g, " ") ?? "";
  return Number((t.match(/(\d+) degraded/) || [])[1] ?? 0);
});
await goUp(4);
if (degradedCount > 0) {
  const groupOpened = await clickRow("Degraded");
  await sleep(400);
  const firstRow = await page.evaluate(() => {
    const board = document.querySelector("[data-testid='source-mesh']");
    const btn = Array.from(board.querySelectorAll("ul li > button")).find((b) => (b.textContent || "").trim().length > 0);
    if (btn) { btn.click(); return (btn.textContent || "").trim().slice(0, 30); }
    return "";
  });
  await sleep(700);
  const floor = await boardText();
  check("I3 a slice the console could not read ends on the refusal",
    groupOpened && Boolean(firstRow) && /could not read GET \/api\//.test(floor),
    `Degraded opened ${groupOpened}; source "${firstRow}"; floor "${(floor.match(/could not read[^.]*/) || ["(missing)"])[0].slice(0, 104)}"`);
} else {
  const text = await boardText();
  check("I3 every slice answered, so there is no Degraded group to open",
    !/Degraded/.test(text) && failed.length === 0,
    `strip reports 0 degraded and ${Object.keys(states).length} probed endpoints answered 200; the refusal path is pinned in the unit suite`);
}

// ── I4: Re-read all is a read ──────────────────────────────────────────────
const readsBefore = priceReads;
const pressed = await page.evaluate(() => {
  const btn = Array.from(document.querySelectorAll("[data-testid='source-mesh'] button")).find((b) => /Re-read all/.test(b.textContent || ""));
  if (btn) { btn.click(); return true; }
  return false;
});
await sleep(2500);
check("I4 Re-read all refetches the console's slices",
  pressed && priceReads > readsBefore,
  `${pressed ? "pressed" : "NOT FOUND"} · /trading/prices reads ${readsBefore} → ${priceReads}`);

// ── I5: no relation is asserted between sources ────────────────────────────
await goUp(4);
const rootText = await boardText();
const scene = await sceneInfo();
check("I5 the mesh draws no relation between sources, and says why",
  /no relation is drawn between sources/.test(rootText)
    && /no relation is drawn between sources/.test(scene.label || "")
    && /relations drawn 0/.test(rootText.replace(/\s+/g, " ")),
  `strip states it; record field "relations drawn 0" ${/relations drawn 0/.test(rootText) ? "present" : "MISSING"}`);

const passed = results.filter((r) => r.ok).length;
writeFileSync(`${OUT}/intelligence-mesh.json`, JSON.stringify({ passed, total: results.length, at: new Date().toISOString(), depth: level, endpoints: states, results }, null, 2));
console.log(`\n${passed}/${results.length} checks passed · ${OUT}/intelligence-mesh.png`);
await browser.close();
process.exit(passed === results.length ? 0 : 1);
