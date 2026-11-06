// One-off DOM probe: is the `main` element really the content root, and where do
// the "Pin to favorites" buttons live? Written to settle why content-scoped
// button labels still looked like sidebar chrome.
// Run: LD_LIBRARY_PATH=/tmp/al2023/lib node domcheck.mjs /trade
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import { brotliDecompressSync } from "node:zlib";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const route = process.argv[2] ?? "/trade";

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}

if (!existsSync("/tmp/al2023/lib/libnss3.so")) {
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.tar.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}

const { default: chromium } = await import("@sparticuz/chromium");
const puppeteer = (await import("puppeteer-core")).default;
const browser = await puppeteer.launch({
  executablePath: await chromium.executablePath(),
  headless: "shell",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"],
});

const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900 });
await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#identifier", { timeout: 15000 });
await page.type("#identifier", "superadmin@hopefx.io", { delay: 6 });
await page.type("#password", envValue("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 6 });
await page.keyboard.press("Enter");
await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 });
await page.waitForFunction(() => !!localStorage.getItem("hopefx-store"), { timeout: 15000 });
await page.goto(`${BASE}${route}`, { waitUntil: "networkidle2", timeout: 40000 });
await new Promise((r) => setTimeout(r, 9000));

const report = await page.evaluate(() => {
  const q = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const label = (b) => (b.innerText || b.value || b.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim().slice(0, 40);
  const mains = q("main");
  const els = q("[class*=card], [class*=Card], [class*=panel], [class*=Panel], [class*=sidebar], [class*=Sidebar], nav, aside, section");
  const rows = els.map((e) => {
    const r = e.getBoundingClientRect();
    return {
      tag: e.tagName.toLowerCase(),
      cls: (e.className || "").toString().slice(0, 70),
      insideMain: !!e.closest("main"),
      isMain: e.tagName.toLowerCase() === "main",
      buttons: q("button, [role=button], input[type=submit]", e).length,
      buttonsOwn: q(":scope > button, :scope > * > button", e).length,
      top: Math.round(r.top), left: Math.round(r.left), w: Math.round(r.width), h: Math.round(r.height),
    };
  });
  const main = mains[0] ?? null;
  const allButtons = q("button, [role=button], input[type=submit]");
  return {
    mainCount: mains.length,
    mainClass: main ? main.className : null,
    mainRect: main ? (() => { const r = main.getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height), left: Math.round(r.left) }; })() : null,
    mainButtons: main ? q("button, [role=button], input[type=submit]", main).map(label) : [],
    bodyButtons: allButtons.map(label),
    sidebarish: rows.filter((r) => /sidebar|nav|aside/i.test(r.cls) || r.tag === "nav" || r.tag === "aside"),
    cards: rows.filter((r) => /card|panel/i.test(r.cls)).slice(0, 12),
  };
});
console.log(JSON.stringify(report, null, 1));
await browser.close();
