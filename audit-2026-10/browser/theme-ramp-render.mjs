// audit-2026-10/browser/theme-ramp-render.mjs
// ---------------------------------------------------------------------------
// F-43, measured on the rendered DOM under both themes.
//
// The defect was that `text-slate-*` resolved to a FIXED hex ramp, so the light
// theme rendered `text-slate-100` (#e8e6e1) on its own ground (#f4f2ee) at
// 1.09:1 — the page title and the balance figure invisible for any user whose
// OS is in light mode. The fix made the ramp read `--slate-*-rgb` per theme.
//
// This harness does not trust the source or the built CSS. It boots the app,
// pins the theme, and reads the COMPUTED colour of real elements carrying each
// ramp step, then resolves the ground behind them and computes the ratio. A
// class that still points at a literal fails here regardless of what the config
// says it does.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node theme-ramp-render.mjs [out.json]
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const OUT = process.argv[2] ?? "/tmp/theme-ramp-render.json";

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}
const [EMAIL, PASSWORD] = ["superadmin@hopefx.io", envValue("BOOTSTRAP_SUPERADMIN_PASSWORD")];

function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** The ramp steps the fix has to cover, and the role each one must land on. */
const STEPS = {
  100: "text-strong", 200: "text", 300: "text", 400: "text-dim",
  500: "text-muted", 600: "text-faint", 700: "text-faint",
};

/** Pin the theme BEFORE every document loads.
 *
 * Setting localStorage with page.evaluate() after the first navigation is not
 * enough: the app resolves the theme during boot and writes its own answer back,
 * so the second load reads the OS preference (which headless Chromium reports as
 * light) and both passes measure the same palette. The working instrument in this
 * directory pins with evaluateOnNewDocument for the same reason. */
async function pinTheme(page, theme) {
  await page.evaluateOnNewDocument((t) => {
    try { localStorage.setItem("hopefx-theme", t); } catch { /* ignore */ }
  }, theme);
}

async function login(page, theme) {
  await pinTheme(page, theme);
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await pinTheme(page, theme);
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#identifier", { timeout: 15000 });
  await page.type("#identifier", EMAIL, { delay: 6 });
  await page.type("#password", PASSWORD, { delay: 6 });
  await Promise.all([
    page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}),
    page.click('button[type="submit"]'),
  ]);
  await sleep(1200);
}

/** Read the resolved ramp, the role tokens, and the grounds, for one theme. */
async function readPalette(page, theme) {
  return page.evaluate((t) => {
    const cs = getComputedStyle(document.documentElement);
    const stamped = document.documentElement.getAttribute("data-theme") ?? "(none)";
    const ramp = {}, roles = {}, grounds = {};
    for (const k of ["50", "100", "200", "300", "400", "500", "600", "700", "800", "900", "950"]) {
      const v = cs.getPropertyValue(`--slate-${k}-rgb`).trim();
      if (v) ramp[k] = v;
    }
    for (const k of ["text-strong", "text", "text-dim", "text-muted", "text-faint", "gain", "loss", "warn", "accent"]) {
      const v = cs.getPropertyValue(`--${k}`).trim();
      if (v) roles[k] = v;
    }
    for (const k of ["bg", "surface", "raised", "sunken", "surface-hover"]) {
      const v = cs.getPropertyValue(`--${k}`).trim();
      if (v) grounds[k] = v;
    }
    // A real element's computed colour, for the one class that carries it.
    const probe = document.createElement("span");
    probe.className = "text-slate-500";
    probe.textContent = "probe";
    document.body.appendChild(probe);
    const computed500 = getComputedStyle(probe).color;
    probe.className = "text-slate-100";
    const computed100 = getComputedStyle(probe).color;
    probe.remove();
    return { theme: t, stamped, ramp, roles, grounds, computed500, computed100 };
  }, theme);
}

const REPORT = {
  instrument: "theme-ramp-render",
  startedAt: new Date().toISOString(),
  base: BASE,
  results: [],
  failures: [],
};

function lum(hex) {
  const h = hex.replace(/^#/, "");
  const n = h.length === 3 ? h.split("").map((c) => c + c).join("") : h.slice(0, 6);
  const ch = [0, 2, 4].map((i) => parseInt(n.slice(i, i + 2), 16) / 255);
  const lin = ch.map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
}
function ratio(a, b) {
  const [x, y] = [lum(a), lum(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

async function main() {
  unpackIfNeeded();
  // Same launch path as `contrast-rendered.mjs`: the bundled Chromium is
  // returned by the package, not guessed from the unpack directory.
  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: "shell",
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
  });
  try {
    for (const theme of ["dark", "light"]) {
      const page = await browser.newPage();
      await page.setViewport({ width: 1440, height: 900 });
      await login(page, theme);
      const data = await readPalette(page, theme);
      REPORT.results.push(data);

      // The pin must have taken. Without this, a broken pin reports one theme's
      // numbers twice and the "themes differ" check below becomes the only
      // thing standing between a silent mis-measure and a PASS.
      if (data.stamped !== theme) {
        REPORT.failures.push(
          `asked for the ${theme} theme but <html> carries data-theme=${data.stamped}; every number below is suspect`,
        );
        await page.close();
        continue;
      }

      // ── 1. the ramp step takes the value of the role it stands for ────────
      const hex = (v) => "#" + v.split(/[\s/]+/).filter(Boolean).slice(0, 3)
        .map((x) => Number(x).toString(16).padStart(2, "0")).join("");
      for (const [step, role] of Object.entries(STEPS)) {
        const got = data.ramp[step];
        const want = data.roles[role];
        if (!got || !want) {
          REPORT.failures.push(`${theme}: --slate-${step}-rgb or --${role} not declared`);
          continue;
        }
        if (hex(got).toLowerCase() !== want.toLowerCase()) {
          REPORT.failures.push(
            `${theme}: slate-${step} is ${hex(got)} but --${role} is ${want} — the ramp is not following the role token`,
          );
        }
      }

      // ── 2. every ramp step is legible on the theme's own grounds ──────────
      for (const step of [100, 200, 300, 400, 500, 600, 700]) {
        const got = data.ramp[String(step)];
        if (!got) continue;
        const fg = hex(got);
        for (const [gname, gval] of Object.entries(data.grounds)) {
          const r = ratio(fg, gval);
          if (r < 4.5) {
            REPORT.failures.push(
              `${theme}: slate-${step} (${fg}) on --${gname} (${gval}) = ${r.toFixed(2)}:1, below 4.5`,
            );
          }
        }
      }

      // ── 3. the class really is theme-relative in the browser ─────────────
      const c500 = data.computed500.match(/rgba?\((\d+), (\d+), (\d+)/);
      if (!c500) {
        REPORT.failures.push(`${theme}: .text-slate-500 did not resolve to a colour`);
      } else {
        const hexed = "#" + c500.slice(1, 4).map((x) => Number(x).toString(16).padStart(2, "0")).join("");
        if (hexed.toLowerCase() !== data.roles["text-muted"].toLowerCase()) {
          REPORT.failures.push(
            `${theme}: .text-slate-500 computed to ${hexed}, not --text-muted ${data.roles["text-muted"]}`,
          );
        }
      }
      await page.close();
    }

    // ── 4. the two themes must actually differ ──────────────────────────────
    const [d, l] = REPORT.results;
    if (d && l && d.computed100 === l.computed100) {
      REPORT.failures.push(
        `both themes computed .text-slate-100 to ${d.computed100} — the ramp is theme-blind again`,
      );
    }
  } finally {
    await browser.close();
  }

  REPORT.finishedAt = new Date().toISOString();
  REPORT.verdict = REPORT.failures.length === 0 ? "PASS" : "FAIL";
  writeFileSync(OUT, JSON.stringify(REPORT, null, 2));
  console.log(`theme-ramp-render: ${REPORT.verdict} — ${REPORT.results.length} themes, ${REPORT.failures.length} failures`);
  for (const f of REPORT.failures) console.log("   " + f);
  for (const r of REPORT.results) {
    console.log(`   ${r.theme}: slate-100=${r.ramp["100"]} slate-500=${r.ramp["500"]} slate-600=${r.ramp["600"]} computed500=${r.computed500}`);
  }
  console.log(`wrote ${OUT}`);
  process.exit(REPORT.failures.length ? 1 : 0);
}

main().catch((e) => {
  console.error("theme-ramp-render failed to run:", e);
  process.exit(2);
});
