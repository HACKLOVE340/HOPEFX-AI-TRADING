// audit-2026-10/browser/alpha-token-probe.mjs
// ---------------------------------------------------------------------------
// Does `bg-[var(--bull)]/10` paint anything?
//
// Tailwind compiles an arbitrary colour with an alpha modifier to
// `background-color: rgb(var(--bull-rgb) / 0.1)`. If `--bull-rgb` is not
// declared, `var()` is invalid at computed-value time, the declaration is
// dropped and the property takes its initial value — `transparent`. The class
// is still in the bundle, the build still succeeds, and the chip silently has
// no ground. Nothing in the source can tell you which of the two happened, so
// this asks the browser, on the running app, for the computed value.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node alpha-token-probe.mjs [routes.txt] [out.json]
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const FORCE_THEME = process.env.FORCE_THEME ?? "light";
const routesFile = process.argv[2] ?? "alpha-probe-routes.txt";
const outPath = process.argv[3] ?? "alpha-token-probe.json";

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}
function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const SCAN = () => {
  const root = document.documentElement;
  const tokens = {};
  for (const name of ["--bull-rgb", "--bear-rgb", "--gain-rgb", "--loss-rgb", "--warn-rgb",
                      "--accent-rgb", "--border-strong-rgb", "--text-muted-rgb", "--link-rgb"]) {
    const v = getComputedStyle(root).getPropertyValue(name).trim();
    tokens[name] = v || null;
  }

  // The mechanism itself, asked directly rather than inferred.
  const probe = document.createElement("div");
  document.body.appendChild(probe);
  const mechanism = {};
  for (const [label, value] of [
    ["rgb(var(--bull-rgb) / 0.1)", "rgb(var(--bull-rgb) / 0.1)"],
    ["rgb(var(--gain-rgb) / 0.1)", "rgb(var(--gain-rgb) / 0.1)"],
    ["rgb(var(--bear-rgb) / 0.15)", "rgb(var(--bear-rgb) / 0.15)"],
  ]) {
    probe.style.backgroundColor = "";
    probe.style.backgroundColor = value;
    mechanism[label] = getComputedStyle(probe).backgroundColor;
  }
  probe.remove();

  // Which classes carry an alpha modifier, what do they paint, and what is
  // the ground behind them?
  const seen = new Map();
  const els = document.querySelectorAll('main [class*="]/"]');
  for (const el of els) {
    const cls = el.getAttribute("class") ?? "";
    for (const m of cls.matchAll(/\b(bg|border|text|ring|shadow|from|to)-\[var\((--[a-z-]+)\)\]\/(\d+)/g)) {
      const [, prop, token, alpha] = m;
      if (prop !== "bg") continue;
      const key = `${token}/${alpha}`;
      if (seen.has(key)) { seen.get(key).count++; continue; }
      const cs = getComputedStyle(el);
      let ground = null;
      let n = el.parentElement;
      let acc = null;
      while (n) {
        const c = getComputedStyle(n).backgroundColor;
        if (c && c !== "rgba(0, 0, 0, 0)" && c !== "transparent") { acc = c; ground = n.tagName.toLowerCase() + "." + (n.className || "").toString().slice(0, 40); break; }
        n = n.parentElement;
      }
      seen.set(key, {
        token, alpha: Number(alpha),
        paint: cs.backgroundColor,
        paints: cs.backgroundColor !== "rgba(0, 0, 0, 0)",
        ground, groundColour: acc,
        sample: cls.slice(0, 70), count: 1,
      });
    }
  }
  return { tokens, mechanism, classes: [...seen.values()].sort((a, b) => b.count - a.count) };
};

(async () => {
  unpackIfNeeded();
  const routes = readFileSync(new URL(routesFile, import.meta.url), "utf8")
    .split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 900 });
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.evaluate((t) => localStorage.setItem("hopefx-theme", t), FORCE_THEME);
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#identifier", { timeout: 15000 });
  await page.type("#identifier", "superadmin@hopefx.io", { delay: 6 });
  await page.type("#password", envValue("BOOTSTRAP_SUPERADMIN_PASSWORD"), { delay: 6 });
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 });

  const out = { theme: FORCE_THEME, base: BASE, when: new Date().toISOString(), pages: {} };
  for (const route of routes) {
    await page.goto(`${BASE}/#${route}`, { waitUntil: "domcontentloaded", timeout: 30000 }).catch(() => {});
    await sleep(Number(process.env.SETTLE_MS ?? 6000));
    out.pages[route] = await page.evaluate(SCAN);
    const p = out.pages[route];
    console.log(`\n=== ${route}  (theme=${FORCE_THEME})`);
    console.log("   tokens:", Object.entries(p.tokens).map(([k, v]) => `${k}=${v ?? "MISSING"}`).join("  "));
    console.log("   mechanism:", Object.entries(p.mechanism).map(([k, v]) => `${k} -> ${v}`).join(" | "));
    for (const c of p.classes) {
      console.log(`   ${c.paints ? "PAINTS " : "NO-OP  "} bg-[var(${c.token})]/${c.alpha} x${c.count}  computed=${c.paint}  ground=${c.groundColour ?? "?"} (${c.ground ?? "-"})`);
    }
  }
  await browser.close();
  writeFileSync(new URL(outPath, import.meta.url), JSON.stringify(out, null, 1));
  console.log(`\nwritten: ${outPath}`);
})();
