// Disposable probe (delete after use): which ancestor of the 1m/5m/1h buttons
// still paints the LIGHT sunken, and does the button sit inside data-surface="ai"?
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";

const chromium = (await import("@sparticuz/chromium")).default;
const BASE = "http://127.0.0.1:8000";
if (!existsSync("/tmp/al2023/lib/libnss3.so")) {
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(new URL("./node_modules/@sparticuz/chromium/bin/al2023.br", import.meta.url))));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
const env = (k) => {
  const m = readFileSync(new URL("../../.env", import.meta.url), "utf8").match(new RegExp(`^${k}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
};
const browser = await puppeteer.launch({
  executablePath: await chromium.executablePath(), headless: "shell",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
});
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.evaluate(() => { try { localStorage.setItem("hopefx-theme", "light"); } catch {} });
await page.reload({ waitUntil: "domcontentloaded" });
await page.waitForSelector("#identifier", { timeout: 20000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
await page.type("#password", env("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 5 });
await page.keyboard.press("Enter");
await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 30000 });
await page.goto(`${BASE}/nuclear`, { waitUntil: "domcontentloaded", timeout: 30000 });
await new Promise((r) => setTimeout(r, 7000));

const out = await page.evaluate(() => {
  const btns = [...document.querySelectorAll("button")].filter((b) => /^(1m|5m|1h)$/.test(b.textContent.trim()));
  const chain = (el) => {
    const rows = [];
    for (let n = el; n && n !== document.documentElement; n = n.parentElement) {
      const cs = getComputedStyle(n);
      rows.push({
        tag: n.tagName.toLowerCase(), cls: (n.className || "").toString().slice(0, 34),
        bg: cs.backgroundColor, sunken: cs.getPropertyValue("--sunken").trim(),
        accentEdge: cs.getPropertyValue("--accent-edge").trim(),
        link: cs.getPropertyValue("--link").trim(),
        surface: n.getAttribute("data-surface") || undefined,
      });
    }
    return rows.slice(-7);
  };
  const linked = [...document.querySelectorAll('a[href="/link"], *')].length;
  return {
    count: btns.length,
    scopedAncestors: document.querySelectorAll('[data-surface="ai"]').length,
    first: btns[0] ? { text: btns[0].textContent.trim(), self: getComputedStyle(btns[0]).backgroundColor, color: getComputedStyle(btns[0]).color, chain: chain(btns[0]) } : null,
    others: btns.slice(1).map((b) => ({ text: b.textContent.trim(), bg: getComputedStyle(b).backgroundColor, color: getComputedStyle(b).color })),
  };
});
console.log(JSON.stringify(out, null, 1));
await browser.close();
