/**
 * /ai-core — the Defensive-intelligence strip must draw its claims from the payload.
 *
 * Two claims on this strip were drawn from constants rather than from what the server said:
 *   * `External execution: Refused` — a string literal in the component, painted green; it would
 *     still have said "Refused" on the day the boundary changed.
 *   * `0 / 0 registry checks resolved` — the backend fell back to zeros when the capability
 *     registry could not be read, so a question nobody answered looked like a measured zero.
 *
 *   A1  the strip's execution label matches the payload's `agent.external_execution`
 *   A2  the capability counts on screen equal the payload's, and are `—` if the payload is null
 *   A3  no "0 / 0" and no hardcoded "Refused" when the payload says anything else
 *
 * Run from audit-2026-10/browser:  LD_LIBRARY_PATH=/tmp/al2023/lib node ai-core-defensive-derivation-proof.mjs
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

const results = [];
const check = (name, ok, detail) => { results.push({ name, ok, detail }); console.log(`${ok ? "PASS" : "FAIL"}  ${name} — ${detail}`); };

const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage","--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 1300 });

let payload = null;
page.on("response", async (res) => {
  if (res.url().includes("/api/ai-core/defensive-intelligence")) payload = await res.json().catch(() => null);
});

await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 5 });
await Promise.all([ page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}), page.click('button[type="submit"]') ]);

await page.goto(`${BASE}/ai-core`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(7000);

const readStrip = () => page.evaluate(() => {
  // The strip is the section whose heading says "Defensive intelligence".
  const sections = Array.from(document.querySelectorAll("section"));
  const strip = sections.find(s => /Defensive intelligence/i.test(s.textContent || ""));
  const text = (strip?.innerText || "").replace(/\s+/g, " ").trim();
  const grab = (label) => {
    if (!strip) return "";
    const node = Array.from(strip.querySelectorAll("div")).find(d => (d.textContent || "").trim().replace(/\s+/g, " ") === label);
    return node?.parentElement?.innerText?.replace(/\s+/g, " ").trim() || "";
  };
  return {
    found: Boolean(strip),
    text,
    execution: grab("External execution"),
    verified: grab("Capabilities verified"),
    readiness: grab("Readiness measured"),
  };
});
let view = await readStrip();
if (!view.found) { await sleep(5000); view = await readStrip(); }
if (view.found) await page.evaluate(() => {
  const s = Array.from(document.querySelectorAll("section")).find(n => /Defensive intelligence/i.test(n.textContent || ""));
  s?.scrollIntoView({ block: "center" });
});
await sleep(500);
writeFileSync(`${OUT}/ai-core-defensive-strip.png`, await page.screenshot({ type: "png" }));

const execValue = payload?.agent?.external_execution ?? null;
const expectedLabel = execValue ? ({ refused: "Refused", permitted: "Permitted", gated: "Gated" }[execValue] ?? execValue) : "—";

check("A1 the execution label is the payload's value",
  view.found && view.execution.includes(expectedLabel),
  `payload external_execution=${JSON.stringify(execValue)} -> expected "${expectedLabel}"; strip shows "${view.execution || "(section not found)"}"`);

const ver = payload?.capabilities?.verified, chk = payload?.capabilities?.checked;
const expectedCounts = `${ver == null ? "—" : ver} / ${chk == null ? "—" : chk}`;
check("A2 the capability counts are the payload's",
  view.found && view.verified.includes(expectedCounts),
  `payload verified/checked = ${JSON.stringify([ver, chk])} -> expected "${expectedCounts}"; strip shows "${view.verified}"`);

const forbidden = ["0 / 0"];
if (execValue && execValue !== "refused") forbidden.push("Refused");
const hits = forbidden.filter(f => view.text.includes(f));
check("A3 no claim from a constant", view.found && hits.length === 0,
  hits.length ? `strip still prints: ${hits.join(", ")}` : `checked ${forbidden.length} constant(s) against the rendered strip`);

writeFileSync(`${OUT}/ai-core-defensive-derivation-proof.json`, JSON.stringify({
  route: "/ai-core", takenAt: new Date().toISOString(),
  payload: { status: payload?.status, external_execution: execValue, verified: ver, checked: chk, readiness_measured: payload?.capabilities?.readiness_measured },
  rendered: { execution: view.execution, verified: view.verified, readiness: view.readiness, excerpt: view.text.slice(0, 600) },
  results,
}, null, 2));
console.log(`\n${results.filter(r => r.ok).length}/${results.length} PASS`);
await browser.close();
process.exit(results.every(r => r.ok) ? 0 : 1);
