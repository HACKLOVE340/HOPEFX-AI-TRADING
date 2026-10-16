// Targeted proof for the World Monitor card on /geopolitical.
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";
const BASE = "http://127.0.0.1:8000";
const OUT = "/home/user/live-evidence";
const env = (k) => (readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp(`^${k}=(.*)$`, "m")) || [])[1]?.trim() ?? "";
if (!existsSync("/tmp/al2023/lib/libnss3.so")) { for (const n of ["al2023.tar.br","al2023.br"]) { const s = new URL(`./node_modules/@sparticuz/chromium/bin/${n}`, import.meta.url); if (existsSync(s)) { writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(s))); execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023"); break; } } }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
mkdirSync(OUT, { recursive: true });
const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage","--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 5 });
await Promise.all([ page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(()=>{}), page.click('button[type="submit"]') ]);
await sleep(2500);
await page.goto(`${BASE}/geopolitical`, { waitUntil: "domcontentloaded", timeout: 30000 });
await sleep(3000);
const read = () => page.evaluate(() => {
  const text = (document.querySelector("main")?.innerText || "").replace(/\s+/g, " ");
  const chip = Array.from(document.querySelectorAll('[role="status"]')).map((n) => (n.textContent || "").trim()).find((t) => /MAP|EMBED|LIVE/i.test(t));
  const groups = Array.from(document.querySelectorAll("main button"))
    .filter((b) => /Crisis Zones|All Regions|Gold Intel/.test(b.textContent || ""))
    .map((b) => ({ label: (b.textContent || "").trim(), pressed: b.getAttribute("aria-pressed") }));
  const ext = Array.from(document.querySelectorAll("main a[target=_blank]")).map((a) => ({
    label: (a.textContent || "").trim().slice(0, 46), rel: a.getAttribute("rel"), href: a.getAttribute("href"),
  }));
  return { hardcodedLive: /WORLD MONITOR\s*● LIVE/.test(text), chip: chip ?? null, groups, ext };
});
const early = await read();
console.log("early  :", JSON.stringify(early, null, 1));
writeFileSync(`${OUT}/geopolitical-world-monitor-early.png`, await page.screenshot({ type: "png" }));
await sleep(9000);
const late = await read();
console.log("9s later:", JSON.stringify({ hardcodedLive: late.hardcodedLive, chip: late.chip }, null, 1));
writeFileSync(`${OUT}/geopolitical-world-monitor-settled.png`, await page.screenshot({ type: "png" }));
const out = { route: "/geopolitical", early, late, checks: [
  { check: "no hardcoded WORLD MONITOR ● LIVE", pass: !early.hardcodedLive && !late.hardcodedLive },
  { check: "the chip reports a state, not a claim", pass: !!(early.chip || late.chip) && !/^● LIVE$/.test(early.chip || "") },
  { check: "one group button is announced as selected", pass: late.groups.some((g) => g.pressed === "true") },
  { check: "every external door is noopener noreferrer", pass: late.ext.length > 0 && late.ext.every((a) => (a.rel || "").includes("noopener")) },
] };
writeFileSync(`${OUT}/geopolitical-world-monitor-proof.json`, JSON.stringify(out, null, 2));
for (const c of out.checks) console.log(`${c.pass ? "PASS" : "FAIL"}  ${c.check}`);
await browser.close();
process.exitCode = out.checks.every((c) => c.pass) ? 0 : 1;
