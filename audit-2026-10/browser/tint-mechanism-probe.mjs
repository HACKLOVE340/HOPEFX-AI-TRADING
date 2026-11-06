// audit-2026-10/browser/tint-mechanism-probe.mjs
// ---------------------------------------------------------------------------
// A translucent Tailwind colour written as `bg-[var(--token)]/N` compiles to
// `background-color: rgb(var(--token-rgb) / N)`. That is only valid if the
// `--token-rgb` triplet exists AT THAT ELEMENT. If it does not, the declaration
// is invalid at computed-value time and is dropped -- the element paints nothing,
// the page still builds, and a rendered contrast pass reports the ink against the
// parent ground and finds nothing wrong. The tint is not weak; it is absent.
//
// This probe answers three things per token:
//   1. is the triplet declared at the document root in this theme?
//   2. does `rgb(var(--X-rgb) / .1)` actually survive as a computed background?
//   3. what does an element using `bg-[var(--X)]/10` really paint, on a real page?
//
// usage: FORCE_THEME=light node tint-mechanism-probe.mjs superadmin tint-routes.txt /tmp/tint.json
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import { brotliDecompressSync } from "node:zlib";
import path from "node:path";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 7000);
const FORCE_THEME = process.env.FORCE_THEME ?? "light";
const role = process.argv[2] ?? "superadmin";
const routesFile = process.argv[3] ?? "tint-routes.txt";
const outPath = process.argv[4] ?? "/tmp/tint.json";

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}
const CREDS = {
  trader: ["trader@hopefx.io", envValue("BOOTSTRAP_TRADER_PASSWORD")],
  admin: ["admin@hopefx.io", envValue("BOOTSTRAP_ADMIN_PASSWORD")],
  superadmin: ["superadmin@hopefx.io", envValue("BOOTSTRAP_SUPERADMIN_PASSWORD")],
};
function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// The tokens this audit has seen used with an alpha modifier in the front end.
const TOKENS = [
  "--bg", "--surface", "--raised", "--sunken",
  "--border", "--border-strong",
  "--text", "--text-muted", "--text-faint", "--text-dim",
  "--gain", "--loss", "--warn", "--info", "--accent", "--link",
  "--bull", "--bear", "--ai-model", "--ok", "--degraded", "--failed",
];

const PROBE = (tokens) => {
  const root = getComputedStyle(document.documentElement);
  const body = document.body;
  const out = [];
  const stage = document.createElement("div");
  stage.style.cssText = "position:fixed;left:-9999px;top:0;";
  document.body.appendChild(stage);
  for (const t of tokens) {
    const triplet = root.getPropertyValue(`${t}-rgb`).trim();
    // 2. does the mechanism survive? write the exact declaration Tailwind writes
    const el = document.createElement("div");
    el.style.background = `rgb(var(${t}-rgb) / 0.1)`;
    stage.appendChild(el);
    const computed = getComputedStyle(el).backgroundColor;
    // and the literal fallback, so a dropped declaration is unmistakable
    const el2 = document.createElement("div");
    el2.style.background = "rgb(34 197 94 / 0.1)";
    stage.appendChild(el2);
    const known = getComputedStyle(el2).backgroundColor;
    out.push({
      token: t,
      triplet_declared: triplet !== "",
      triplet,
      alpha_background: computed,
      mechanism_works: computed !== "rgba(0, 0, 0, 0)" && computed !== "transparent",
      control_literal: known,
    });
  }
  stage.remove();
  // 3. what do real elements that use the tint idiom paint?
  const uses = [];
  for (const el of document.querySelectorAll("*")) {
    const cls = typeof el.className === "string" ? el.className : "";
    if (!/bg-\[var\(--[\w-]+\)\]\/\d/.test(cls)) continue;
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    uses.push({
      cls: cls.slice(0, 160),
      tag: el.tagName.toLowerCase(),
      text: (el.textContent || "").trim().slice(0, 40),
      painted: cs.backgroundColor,
      paints_nothing: cs.backgroundColor === "rgba(0, 0, 0, 0)",
      w: Math.round(r.width),
      h: Math.round(r.height),
    });
  }
  return { theme: document.documentElement.getAttribute("data-theme") || "(none)", body_bg: getComputedStyle(body).backgroundColor, tokens: out, uses };
};

async function main() {
  unpackIfNeeded();
  const routes = readFileSync(routesFile, "utf8").split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
  mkdirSync(path.dirname(outPath), { recursive: true });
  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    args: [...chromium.args, "--no-sandbox", "--disable-dev-shm-usage"],
    headless: true,
    env: { ...process.env, LD_LIBRARY_PATH: "/tmp/al2023/lib" },
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 1000 });
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.evaluate((t) => localStorage.setItem("hopefx-theme", t), FORCE_THEME);
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#identifier", { timeout: 15000 });
  const [email, password] = CREDS[role];
  await page.type("#identifier", email, { delay: 6 });
  await page.type("#password", password, { delay: 6 });
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 });

  const results = { base: BASE, forced_theme: FORCE_THEME, finishedAt: null, root: null, pages: [] };
  for (const route of routes) {
    try {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await page.evaluate((t) => { try { localStorage.setItem("hopefx-theme", t); } catch {} }, FORCE_THEME);
      await sleep(SETTLE_MS);
      const data = await page.evaluate(PROBE, TOKENS);
      if (!results.root) results.root = data.tokens.filter((t) => t.token === "--gain" || t.token === "--bull" || t.token === "--accent");
      results.pages.push({ route, ...data });
      const dead = data.uses.filter((u) => u.paints_nothing).length;
      console.log(`  ${route.padEnd(22)} theme=${data.theme.padEnd(5)} tint-classes=${String(data.uses.length).padStart(3)} paint-nothing=${dead}`);
    } catch (err) {
      results.pages.push({ route, error: String(err).slice(0, 200) });
      console.log(`  ${route.padEnd(22)} ERROR ${String(err).slice(0, 120)}`);
    }
  }
  results.finishedAt = new Date().toISOString();
  writeFileSync(outPath, JSON.stringify(results, null, 2));
  const bad = results.root ? results.root.filter((t) => !t.mechanism_works) : [];
  console.log(`\nroot: ${bad.length} of ${results.root.length} sampled tokens have a dead alpha mechanism` +
    (bad.length ? ` -> ${bad.map((t) => t.token).join(", ")}` : ""));
  const allUses = results.pages.flatMap((p) => p.uses || []);
  console.log(`tint-class elements seen: ${allUses.length}; painting nothing: ${allUses.filter((u) => u.paints_nothing).length}`);
  await browser.close();
}
main().catch((e) => { console.error("FATAL", e); process.exit(1); });
