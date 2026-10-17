/**
 * pixel-probe.mjs — does a control the census called "dead" actually do nothing?
 *
 * The census (drilldown.mjs) decides "the result appeared in place" from coarse DOM
 * signals: text, row count, dialog count, canvas count, aria-expanded. A zoom button that
 * redraws a canvas, or a range switch that re-plots a chart, changes none of those, so it
 * is scored `dead` although it visibly worked. This probe takes the honest measurement —
 * a screenshot of the main region before and after the click — on the controls the census
 * called dead, so the census's blind spot is measured rather than assumed.
 *
 * It also measures whether the region animates by itself: where it does, a pixel change
 * proves nothing about the click and the verdict says so instead of claiming a result.
 *
 * Usage:  LD_LIBRARY_PATH=/tmp/al2023/lib node pixel-probe.mjs
 */
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import { createHash } from "node:crypto";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";

const TARGETS = [
  { route: "/performance", label: "Weekly" },
  { route: "/performance", label: "Monthly" },
  { route: "/watchlist", label: "+" },
  { route: "/watchlist", label: "−" },
  { route: "/sub-accounts", label: "+ Sub-Account" },
  { route: "/sub-accounts", label: "+ Team" },
  { route: "/walk-forward", label: "+" },
  { route: "/nuclear", label: "Geopolitical" },
];

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}
const CREDS = ["superadmin@hopefx.io", envValue("BOOTSTRAP_SUPERADMIN_PASSWORD")];

function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.tar.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const hash = (buf) => createHash("sha256").update(buf).digest("hex").slice(0, 16);

async function login(page, [email, password]) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#identifier", { timeout: 15000 });
  await page.type("#identifier", email, { delay: 6 });
  await page.type("#password", password, { delay: 6 });
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 });
}

async function main() {
  unpackIfNeeded();
  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
    env: { ...process.env, LD_LIBRARY_PATH: process.env.LD_LIBRARY_PATH ?? "/tmp/al2023/lib" },
  });
  const seed = await browser.newPage();
  await seed.setViewport({ width: 1440, height: 900 });
  await login(seed, CREDS);
  await seed.close();

  const problems = [];
  const rows = [];
  for (const t of TARGETS) {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    try {
      await page.goto(`${BASE}${t.route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await sleep(3000);
      const main = await page.$("main");
      const box = main ? await main.boundingBox() : null;
      const clip = box
        ? {
            x: Math.max(0, box.x),
            y: Math.max(0, box.y),
            width: Math.max(1, Math.min(box.width, 1200)),
            height: Math.max(1, Math.min(box.height, 900)),
          }
        : undefined;
      const shot = async () => hash(await page.screenshot({ clip, type: "png" }));

      // Does the region move on its own? Two shots, no click.
      const idleA = await shot();
      await sleep(700);
      const idleB = await shot();
      const animated = idleA !== idleB;

      const clicked = await page.evaluate((label) => {
        const nodes = [...document.querySelectorAll("main button, main a[href], main [role=button]")];
        const el = nodes.find(
          (n) => (n.innerText || n.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim() === label
            && n.getBoundingClientRect().width > 0,
        );
        if (!el) return false;
        el.scrollIntoView({ block: "center" });
        el.click();
        return true;
      }, t.label);
      await sleep(1500);
      const after = await shot();
      const path = await page.evaluate(() => location.pathname);

      const drew = after !== idleB;
      const verdict = !clicked ? "NO-CONTROL" : path !== t.route ? "LEFT" : animated ? "ANIMATED" : drew ? "DREW" : "NOTHING-DREW";
      rows.push({ route: t.route, label: t.label, verdict, animated, drew, path });
      console.log(
        `${verdict.padEnd(12)} ${t.route.padEnd(15)} ${JSON.stringify(t.label).padEnd(16)} `
        + `idle=${animated ? "moves" : "static"} px=${drew ? "changed" : "same"}`
        + (path !== t.route ? ` -> ${path}` : ""),
      );
      if (!clicked) problems.push(`${t.route} ${t.label}: control not found`);
    } catch (err) {
      problems.push(`${t.route} ${t.label}: ${String(err).slice(0, 120)}`);
    } finally {
      await page.close().catch(() => {});
    }
  }
  await browser.close();

  const drawn = rows.filter((r) => r.verdict === "DREW").length;
  console.log(`\n${drawn}/${rows.length} of the census's "dead" controls visibly drew a result in place.`);
  writeFileSync(new URL("./pixel-probe-2026-10-17.json", import.meta.url), JSON.stringify({ at: new Date().toISOString(), rows }, null, 1));
  if (problems.length) {
    console.log("\n" + problems.join("\n"));
    process.exit(1);
  }
  process.exit(0);
}

main().catch((err) => {
  console.error("PROBE FAILED:", err.message || err);
  process.exit(2);
});
