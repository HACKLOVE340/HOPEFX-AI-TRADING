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
const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell", args: ["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage","--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 5 });
await Promise.all([ page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(()=>{}), page.click('button[type="submit"]') ]);
await sleep(2500);
for (const [route, name] of [["/nuclear", "nuclear-honest-feed"], ["/geopolitical", "geopolitical-world-monitor"]]) {
  await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await sleep(11000);
  writeFileSync(`${OUT}/${name}.png`, await page.screenshot({ type: "png" }));
  const line = await page.evaluate(() => {
    const t = Array.from(document.querySelectorAll('[role="status"]')).map(n => (n.textContent || "").trim());
    const nav = (document.querySelector("main")?.innerText || "").replace(/\s+/g, " ");
    const m = nav.match(/NUCLEAR WS: [^X]*|WORLD MONITOR [^R]*/);
    return { label: m ? m[0].trim() : null, statuses: t.slice(0, 3) };
  });
  console.log(route, JSON.stringify(line));
}
await browser.close();
