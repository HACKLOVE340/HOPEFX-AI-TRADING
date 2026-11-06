import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import { brotliDecompressSync } from "node:zlib";
import puppeteer from "puppeteer-core";
const BASE = "http://127.0.0.1:8000";
const envValue = (k) => { const m = readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp("^" + k + "=(.*)$", "m")); return m ? m[1].trim() : ""; };
if (!existsSync("/tmp/al2023/lib/libnss3.so")) {
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.tar.bz", import.meta.url).pathname.replace("tar.bz","tar.br");
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
const { default: chromium } = await import("@sparticuz/chromium");
const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell",
  args: ["--no-sandbox","--disable-setuid-sandbox","--disable-dev-shm-usage","--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
await page.waitForSelector("#identifier"); await page.type("#identifier", "superadmin@hopefx.io");
await page.type("#password", envValue("BOOTSTRAP_SUPERADMIN_PASSWORD")); await page.keyboard.press("Enter");
await page.waitForFunction(() => !location.pathname.startsWith("/login"));
await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded" });
await new Promise(r => setTimeout(r, 10000));
const out = await page.evaluate(() => {
  const res = [];
  const secs = document.querySelectorAll("section, [class*=section]");
  [1, 2, 3, 4].forEach((i) => {
    const s = secs[i]; if (!s) return;
    const h2 = s.querySelector("h2, h3, [class*=title], [class*=heading]");
    const p = s.querySelector("p, [class*=desc], [class*=sub]");
    const card = s.querySelector("[class*=card], [class*=Card]");
    const info = (el) => el ? { tag: el.tagName.toLowerCase(), cls: (el.className||"").toString().slice(0,70),
      color: getComputedStyle(el).color, bg: getComputedStyle(el).backgroundColor,
      opacity: getComputedStyle(el).opacity, text: (el.innerText||"").replace(/\s+/g," ").trim().slice(0,60) } : null;
    // look for the mechanism: animation state, opacity, and paint-affecting props
    const deep = [];
    s.querySelectorAll("*").forEach((el) => {
      const cs = getComputedStyle(el);
      const t = (el.innerText || "").trim();
      const o = parseFloat(cs.opacity);
      if ((t && o < 0.9) || cs.animationName !== "none" || cs.contentVisibility !== "visible" || cs.filter !== "none") {
        deep.push({ tag: el.tagName.toLowerCase(), cls: (el.className||"").toString().slice(0,60),
          opacity: cs.opacity, anim: cs.animationName, animFill: cs.animationFillMode,
          animState: cs.animationPlayState, contentVisibility: cs.contentVisibility,
          filter: cs.filter.slice(0,40), hasText: t.length > 0, text: t.replace(/\s+/g," ").slice(0,30) });
      }
    });
    res.push({ section: i, heading: info(h2), para: info(p),
               anomalies: deep.slice(0, 6), anomalyCount: deep.length,
               sectionColor: getComputedStyle(s).color, sectionBg: getComputedStyle(s).backgroundColor });
  });
  return res;
});
console.log(JSON.stringify(out, null, 1));
await browser.close();
