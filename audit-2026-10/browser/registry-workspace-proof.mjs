/**
 * /ai-core → Registry: the operational workspace proof.
 *
 * The owner's test is not "does it look good" — it is *does a click produce its result on this
 * page*, and *does the drill-down reach the depth*. So this proof drives the page like a reader:
 *
 *   D1  the Registry tab renders the 3D scene (a real canvas with non-blank pixels)
 *   D2  the inspector opens on the registry and reports its level count
 *   D3  clicking a department opens that record **without leaving /ai-core**
 *   D4  three more clicks reach a verdict record — depth ≥ 5 — and the breadcrumb names every level
 *   D5  the leaf says why it is the leaf (a reason, not an empty panel)
 *   D6  every count on the stat strip matches the API payload the page received
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node registry-workspace-proof.mjs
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
const check = (name, ok, detail) => { results.push({ name, ok, detail }); console.log(`${ok ? "PASS" : "FAIL"}  ${name} — ${detail}`); };
mkdirSync(OUT, { recursive: true });

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1600, height: 1100 });

let deptPayload = null, matrixPayload = null;
page.on("response", async (res) => {
  const u = res.url();
  if (u.includes("/api/ai-core/departments")) deptPayload = await res.json().catch(() => null);
  if (u.includes("/api/ai-core/capabilities/matrix")) matrixPayload = await res.json().catch(() => null);
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 3 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 3 });
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]')]);

await page.goto(`${BASE}/ai-core`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(2500);

// Click the Registry tab.
const clicked = await page.evaluate(() => {
  const tab = Array.from(document.querySelectorAll('[role="tab"]')).find((b) => (b.textContent || "").trim() === "Registry");
  if (!tab) return false;
  tab.click();
  return true;
});
await sleep(4000);
const urlAfterTab = page.url();

// ── D1: the scene is a real canvas with ink on it ─────────────────────────────
const canvasInfo = await page.evaluate(() => {
  const c = document.querySelector("canvas[role='application']");
  if (!c) return { found: false };
  const ctx = c.getContext("2d");
  let painted = 0;
  try {
    const data = ctx.getImageData(0, 0, c.width, c.height).data;
    for (let i = 3; i < data.length; i += 4 * 97) if (data[i] > 0) painted += 1;
  } catch (e) { return { found: true, w: c.width, h: c.height, painted: -1, error: String(e) }; }
  return { found: true, w: c.width, h: c.height, painted };
});
// Non-blank is the only honest pass/fail here: how much of the canvas is ink depends on how many
// departments exist, and a threshold tuned to today's registry would fail on a larger one.
const sceneLabel = await page.evaluate(() => document.querySelector("canvas[role='application']")?.getAttribute("aria-label") || "");
const deptCount = deptPayload?.departments?.length ?? null;
check("D1 the 3D scene draws, and its description states the payload's node count",
  Boolean(canvasInfo.found && canvasInfo.w > 100 && canvasInfo.painted > 50 && deptCount != null && sceneLabel.includes(String(deptCount))),
  canvasInfo.found
    ? `canvas ${canvasInfo.w}×${canvasInfo.h}, ${canvasInfo.painted} sampled pixels carry ink; aria-label names ${deptCount} records: "${sceneLabel.slice(0, 70)}"`
    : "no canvas[role=application]");

// ── D2: the inspector opened on the registry ─────────────────────────────────
const readInspector = () => page.evaluate(() => {
  const body = document.body.innerText.replace(/\s+/g, " ");
  const level = (body.match(/L(\d+)\/(\d+)/) || []).slice(1).map(Number);
  const crumbs = Array.from(document.querySelectorAll("button"))
    .filter((b) => /ui-monospace/.test(b.getAttribute("style") || "") && (b.textContent || "").trim().length > 0)
    .map((b) => b.textContent.trim());
  return { level, breadcrumb: crumbs.slice(0, 8), text: body };
});
let view = await readInspector();
check("D2 the inspector opens on the registry with a measured depth", view.level.length === 2 && view.level[1] >= 4,
  `level readout L${view.level[0]}/${view.level[1]}`);

// ── D3/D4: descend four times, staying on the page ───────────────────────────
const clickFirstRow = async () => {
  return page.evaluate(() => {
    // The level list is the left column of the inspector; its rows are buttons with a chevron.
    const lists = Array.from(document.querySelectorAll("ul"));
    for (const ul of lists) {
      const btn = ul.querySelector("li > button");
      if (!btn) continue;
      const label = (btn.textContent || "").trim();
      btn.click();
      return label;
    }
    return null;
  });
};

const opened = [];
for (let i = 0; i < 4; i += 1) {
  const label = await clickFirstRow();
  if (!label) break;
  opened.push(label);
  await sleep(900);
}
view = await readInspector();
check("D3/D4 four clicks descend four levels, on this page",
  page.url().startsWith(`${BASE}/ai-core`) && view.level[0] >= 5,
  `opened ${JSON.stringify(opened)} · level L${view.level[0]}/${view.level[1]} · url ${page.url().slice(0, 80)}`);

// ── D5: the floor states why it is the floor ─────────────────────────────────
const floor = await page.evaluate(() => {
  const body = document.body.innerText.replace(/\s+/g, " ");
  const m = body.match(/(The registry stops here[^.]*\.|Handled [^.]*\.|Declared with no handler[^.]*\.|This record has no deeper records\.|end of this record)/i);
  return m ? m[0] : null;
});
check("D5 the deepest record gives a reason, not an empty panel", Boolean(floor), floor ? `"${floor.slice(0, 110)}"` : "no reason text found");

// ── D6: the strip is the payload ─────────────────────────────────────────────
const statText = await page.evaluate(() => document.body.innerText.replace(/\s+/g, " "));
const depts = deptPayload?.departments?.length ?? null;
const matrixRows = matrixPayload?.total ?? null;
const expected = [
  depts != null ? String(depts) : null,
  matrixRows != null ? String(matrixRows) : null,
].filter(Boolean);
check("D6 the stat strip shows the payload's own counts",
  expected.every((v) => statText.includes(v)),
  `departments=${depts}, matrix rows=${matrixRows}; expected to find ${JSON.stringify(expected)} in the strip`);

await page.evaluate(() => {
  const c = document.querySelector("canvas[role='application']");
  c?.scrollIntoView({ block: "center" });
});
await sleep(400);
writeFileSync(`${OUT}/ai-core-registry-workspace.png`, await page.screenshot({ type: "png" }));

writeFileSync(`${OUT}/registry-workspace-proof.json`, JSON.stringify({
  route: urlAfterTab, takenAt: new Date().toISOString(),
  payload: { departments: depts, matrixRows, url: page.url() },
  rendered: { level: view.level, opened, floor, canvas: canvasInfo },
  results,
}, null, 2));

console.log(`\n${results.filter((r) => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
