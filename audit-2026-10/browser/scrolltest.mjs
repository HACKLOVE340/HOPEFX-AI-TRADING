// Is the landing page's blank middle a real rendering failure or an un-triggered
// scroll animation? Full-page screenshots do not scroll, so `whileInView` sections
// can stay at opacity 0 and look blank. Scroll through the page, then report what
// text is actually visible in the previously-blank bands.
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import { brotliDecompressSync } from "node:zlib";
import puppeteer from "puppeteer-core";
const BASE = "http://127.0.0.1:8000";
const envValue = (k) => { const m = readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp("^" + k + "=(.*)$", "m")); return m ? m[1].trim() : ""; };
if (!existsSync("/tmp/al2023/lib/libnss3.so")) {
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.tar.br", import.meta.url);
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

const before = await page.evaluate(() => {
  const out = [];
  document.querySelectorAll("section, [class*=section]").forEach((s, i) => {
    const r = s.getBoundingClientRect();
    const t = (s.innerText || "").replace(/\s+/g, " ").trim();
    out.push({ i, top: Math.round(r.top + window.scrollY), h: Math.round(r.height), chars: t.length, op: getComputedStyle(s).opacity, sample: t.slice(0, 50) });
  });
  return { height: document.documentElement.scrollHeight, sections: out };
});
console.log("page height:", before.height, "| sections:", before.sections.length);
for (const s of before.sections) console.log("  #%d top=%d h=%d opacity=%s chars=%d %r", s.i, s.top, s.h, s.op, s.chars, s.sample);

// scroll through the whole page so in-view animations fire
const h = before.height;
for (let y = 0; y < h; y += 600) { await page.evaluate((yy) => window.scrollTo(0, yy), y); await new Promise(r => setTimeout(r, 250)); }
await new Promise(r => setTimeout(r, 2500));
const after = await page.evaluate(() => {
  const out = [];
  document.querySelectorAll("section, [class*=section]").forEach((s, i) => {
    // the reveal animation is applied to INNER motion divs, not the <section>
    const inner = Array.from(s.querySelectorAll("div")).map((d) => parseFloat(getComputedStyle(d).opacity));
    const zero = inner.filter((o) => o < 0.05).length;
    out.push({ i, innerDivs: inner.length, stillHidden: zero,
               minOpacity: inner.length ? Math.min(...inner) : 1 });
  });
  return { height: document.documentElement.scrollHeight, sections: out };
});
console.log("\nAFTER scrolling:", after.height, "px");
for (const s of after.sections) console.log("  #%d innerDivs=%d stillHidden=%d minOpacity=%s", s.i, s.innerDivs, s.stillHidden, s.minOpacity);
await browser.close();
