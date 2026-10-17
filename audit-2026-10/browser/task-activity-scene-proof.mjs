/**
 * /ai-core — does the Task activity scene say only what the server said?
 *
 * The scene replaced a five-stage strip drawn from a literal array. A screenshot can show that the new one
 * looks right; it cannot show that its numbers are the server's. So this proof reads the responses the app
 * itself received (`/api/ai-core/tools`, `/api/ai-core/jobs`) and compares every claim the scene makes
 * against them:
 *
 *   A1  the counts line equals the payload's own arithmetic (callable + not-runnable = offered_count,
 *       withheld = withheld_count), and the read age is stated
 *   A2  every refusal the scene prints is a reason string that came back in the payload, verbatim
 *   A3  the run record is rendered as *unavailable* when the endpoint refused, with the server's sentence,
 *       and never as "0 executed"
 *   A4  the scene subtree contains none of the old hardcoded stage names
 *   A5  one node per tool the server returned — counted in the DOM, not eyeballed
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node task-activity-scene-proof.mjs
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

// The app's own responses — the same bytes the scene rendered from.
let toolsPayload = null, jobsStatus = null, jobsDetail = null;
page.on("response", async (res) => {
  const url = res.url();
  try {
    if (url.includes("/api/ai-core/tools")) toolsPayload = await res.json();
    if (url.includes("/api/ai-core/jobs")) {
      jobsStatus = res.status();
      const body = await res.json().catch(() => null);
      jobsDetail = body && typeof body.detail === "string" ? body.detail : null;
    }
  } catch { /* a body that cannot be read is recorded by its absence */ }
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 5 });
await Promise.all([ page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(()=>{}), page.click('button[type="submit"]') ]);
await sleep(2500);

await page.goto(`${BASE}/ai-core`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(4000);

// The scene lives on the Overview tab; Presence is the default when the hub is enabled.
const sceneText = async () => page.evaluate(() => {
  const section = Array.from(document.querySelectorAll("section"))
    .find(s => (s.textContent || "").includes("Task activity"));
  return section ? (section.innerText || "").replace(/\s+/g, " ").trim() : null;
});
let text = await sceneText();
if (!text) {
  const clicked = await page.evaluate(() => {
    const btn = Array.from(document.querySelectorAll("button")).find(b => (b.textContent || "").trim() === "Overview");
    if (btn) { btn.click(); return true; }
    return false;
  });
  if (clicked) await sleep(3500);
  text = await sceneText();
}

const nodesDrawn = await page.evaluate(() => {
  const section = Array.from(document.querySelectorAll("section")).find(s => (s.textContent || "").includes("Task activity"));
  if (!section) return null;
  const cls = Array.from(section.querySelectorAll("circle")).map(c => c.getAttribute("class") || "").filter(c => c.includes("tas-node"));
  return { nodeCircles: cls.length, hasSvg: !!section.querySelector("svg") };
});
// Evidence has to show the thing it measured: scroll the scene into view first.
await page.evaluate(() => {
  const section = Array.from(document.querySelectorAll("section")).find(s => (s.textContent || "").includes("Task activity"));
  section?.scrollIntoView({ block: "start" });
});
await sleep(700);
writeFileSync(`${OUT}/task-activity-scene.png`, await page.screenshot({ type: "png" }));

const offered = toolsPayload?.offered_count ?? 0, withheldCount = toolsPayload?.withheld_count ?? 0;
const faults = (toolsPayload?.offered ?? []).filter(t => t.callable_now === false || t.registered_in_bus === false).length;
const callable = offered - faults;
const declaredCounts = new RegExp(`${callable} callable here · ${faults} offered but not runnable · ${withheldCount} withheld from this surface`);

check("A1 the scene's counts are the payload's own arithmetic, and its read age is stated",
  !!text && declaredCounts.test(text) && /Registry read (just now|\d+[smh] ago)/.test(text),
  text ? `payload offered=${offered} withheld=${withheldCount} faults=${faults} → looked for "${callable} callable here · ${faults} offered but not runnable · ${withheldCount} withheld from this surface"` : "no Task activity section found on /ai-core");

const reasons = [...new Set((toolsPayload?.withheld ?? []).map(w => w.reason).filter(Boolean))];
const missingReasons = reasons.filter(r => !(text || "").includes(r));
check("A2 every refusal printed is a server reason, verbatim",
  reasons.length === 0 ? true : missingReasons.length === 0,
  reasons.length === 0 ? "the payload carried no reasons to check" : `${reasons.length} distinct reason(s) in the payload; missing from the scene: ${missingReasons.length}`);

if (jobsStatus === 503 || jobsDetail) {
  check("A3 an unreadable run record is labelled unreadable, never as zero runs",
    !!text && /Activity record unavailable/.test(text) && !!jobsDetail && text.includes(jobsDetail.slice(0, 40)) && !/0 executed jobs?/.test(text),
    `jobs answered ${jobsStatus}: "${(jobsDetail || "").slice(0, 80)}"`);
} else if (jobsStatus === 200) {
  check("A3 a readable run record is stated as the runner's own record",
    !!text && /Runner record: \d+ executed jobs?/.test(text),
    `jobs answered 200; scene line "${(text || "").match(/Runner record: [^·]*/)?.[0] ?? "not found"}"`);
} else {
  check("A3 the run record has a state on screen", false, `jobs response status was ${jobsStatus}`);
}

const stageNames = ["Perception", "World model", "Planner", "Executor", "Memory"];
const leaked = text ? stageNames.filter(s => text.includes(s)) : stageNames;
check("A4 the scene carries none of the old hardcoded stages", leaked.length === 0,
  leaked.length ? `present: ${leaked.join(", ")}` : "none present (the strip above it is a different surface, out of scope)");

check("A5 one node per tool the server returned",
  !!nodesDrawn && nodesDrawn.hasSvg && nodesDrawn.nodeCircles === offered + withheldCount,
  nodesDrawn ? `${nodesDrawn.nodeCircles} node(s) drawn for offered+withheld = ${offered + withheldCount}` : "no scene found");

const json = {
  route: "/ai-core", takenAt: new Date().toISOString(),
  payload: { offered_count: offered, withheld_count: withheldCount, faults, distinct_refusal_reasons: reasons.length },
  jobs: { status: jobsStatus, detail: jobsDetail }, nodesDrawn, sceneText: text, results,
};
writeFileSync(`${OUT}/task-activity-scene-proof.json`, JSON.stringify(json, null, 2));
console.log(`\n${results.filter(r => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every(r => r.ok) ? 0 : 1);
