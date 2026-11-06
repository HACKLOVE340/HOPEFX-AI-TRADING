// audit-2026-10/browser/verify-banner.mjs
// Targeted verification: find elements whose computed colour equals their own
// background colour (invisible text). Run from this directory so node resolves
// the local node_modules.
//   LD_LIBRARY_PATH=/tmp/al2023/lib node verify-banner.mjs /ai-strategy
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import { brotliDecompressSync } from "node:zlib";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const routes = process.argv.slice(2);
const envValue = (k) => {
  const m = readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp("^" + k + "=(.*)$", "m"));
  return m ? m[1].trim() : "";
};
if (!existsSync("/tmp/al2023/lib/libnss3.so")) {
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.tar.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
const { default: chromium } = await import("@sparticuz/chromium");
const browser = await puppeteer.launch({ executablePath: await chromium.executablePath(), headless: "shell",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded" });
await page.waitForSelector("#identifier");
await page.type("#identifier", "superadmin@hopefx.io");
await page.type("#password", envValue("BOOTSTRAP_SUPERADMIN_PASSWORD"));
await page.keyboard.press("Enter");
await page.waitForFunction(() => !location.pathname.startsWith("/login"));

for (const route of routes) {
  await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded" });
  await new Promise((r) => setTimeout(r, 9000));
  const out = await page.evaluate(() => {
    const res = [];
    document.querySelectorAll("main *, [class*=support]").forEach((el) => {
      const t = (el.innerText || "").replace(/\s+/g, " ").trim();
      if (!t || t.length > 90) return;
      const cs = getComputedStyle(el);
      const themed = /rgb\(19[0-9], |rgb\(198, 55, 60\)|rgb\(154, 112, 16\)/.test(cs.color);
      if ((cs.color === cs.backgroundColor && cs.backgroundColor !== "rgba(0, 0, 0, 0)") || themed) {
        res.push({ tag: el.tagName.toLowerCase(), cls: (el.className || "").toString().slice(0, 80), same: cs.color === cs.backgroundColor,
                   text: t.slice(0, 60), color: cs.color, bg: cs.backgroundColor,
                   bgImage: cs.backgroundImage.slice(0, 50), role: el.getAttribute("role") || "",
                   parentCls: (el.parentElement?.className || "").toString().slice(0, 60) });
      }
    });
    return res.slice(0, 10);
  });
  const hasMsg = await page.evaluate(() => /not configured|Couldn't load|No AI model/i.test(document.body.innerText));
  console.log("### " + route + " — error text present on page: " + hasMsg + ", themed/invisible elements: " + out.length);
  for (const o of out) {
    console.log(`   <${o.tag}>${o.same ? " SAME-COLOR" : ""} color=${o.color} bg=${o.bg} bgImage=${o.bgImage}`);
    console.log(`      text: "${o.text}"`);
    console.log(`      class: ${o.cls}`);
  }
}
await browser.close();
