// audit-2026-10/browser/theme-legibility.mjs
// ---------------------------------------------------------------------------
// The page title and the money figures on the operating pages, measured in BOTH
// themes, before and after WP-06(a).
//
// Why a second instrument when `contrast-rendered.mjs` already sweeps 96 routes:
// that sweep is a census (denominator: every text element on the page). This one
// is a *longitudinal* probe — the same small set of elements, in the light theme
// and the dark one, so a change to those elements can be shown to move the
// numbers rather than merely to have been written down.
//
// What it measures, per element:
//   fg    = computed `color` (in-page, from the live DOM)
//   bg    = the effective ground: body background, then every ancestor with a
//           non-transparent background composited in order
//   ratio = computed HERE, in Node, by this file's own WCAG 2.1 implementation.
//           The in-page helper in contrast-rendered.mjs is not imported and its
//           number is not read, so the two instruments cannot share a defect.
//   token = the ground is then matched against the values declared in
//           frontend/src/index.css for that theme's --bg/--surface. `ground_src`
//           names which one it matched, or "(no token match)" — a mis-resolved
//           ground shows up as a flag instead of a quietly wrong ratio.
//
// Selection, so the same query works before and after the fix: any h1/h2/h3, or
// any leaf element whose text looks like money/price, whose class list contains
// one of `text-slate-50`, `text-slate-100`, `text-white`, `text-strong`.
// Pre-fix those are the fixed palette classes; post-fix `text-strong`.
//
// Usage:
//   cd audit-2026-10/browser
//   LD_LIBRARY_PATH=/tmp/al2023/lib node theme-legibility.mjs <role> <theme> <out.json> [routes...]
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import path from "node:path";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 7000);
const role = process.argv[2] ?? "superadmin";
const THEME = process.argv[3] ?? "light";
const outPath = process.argv[4] ?? `theme-legibility-${THEME}.json`;
const DEFAULT_ROUTES = ["/dashboard", "/portfolio", "/pnl", "/trade", "/watchlist", "/master-control"];
const routes = process.argv.length > 5 ? process.argv.slice(5) : DEFAULT_ROUTES;
const shotDir = process.env.SHOT_DIR ?? "";
if (shotDir) mkdirSync(shotDir, { recursive: true });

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
  // The package ships the AL2023 shared-library bundle as `al2023.tar.br`
  // (contrast-rendered.mjs names it `al2023.br`, which is not what the tarball
  // contains — this probe accepts either so a fresh `npm install` works).
  const candidates = ["./node_modules/@sparticuz/chromium/bin/al2023.br",
                      "./node_modules/@sparticuz/chromium/bin/al2023.tar.br"];
  const found = candidates.map((c) => new URL(c, import.meta.url)).find((u) => existsSync(u));
  if (!found) throw new Error("no al2023 tarball in @sparticuz/chromium/bin — run npm install in audit-2026-10/browser");
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(found)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}

// ── this file's own WCAG 2.1 maths, applied to the hex strings the page returns ──
const parseHex = (h) => {
  const m = (h || "").match(/^#?([0-9a-f]{6})$/i);
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
};
const channel = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
const luminance = (c) => 0.2126 * channel(c.r) + 0.7152 * channel(c.g) + 0.0722 * channel(c.b);
const contrast = (a, b) => {
  const l1 = luminance(a), l2 = luminance(b);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
};

// ── the theme's declared grounds, read from the stylesheet ───────────────────
function declaredGrounds() {
  const css = readFileSync(new URL("../../frontend/src/index.css", import.meta.url), "utf8");
  const grab = (block) => {
    const out = {};
    for (const name of ["bg", "surface", "sunken"]) {
      const m = block.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`));
      if (m) out[name] = m[1].toLowerCase();
    }
    return out;
  };
  // Match the RULE, not the first mention of the selector: `index.css` discusses
  // `:root[data-theme="light"]` in a comment far above the block that defines it,
  // and `indexOf` lands in the comment — which is why the first run of this probe
  // reported every light-theme ground as "(no token match)".
  const pick = (marker) => {
    const re = new RegExp(marker.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s*\\{", "g");
    let m = null, last = null;
    while ((m = re.exec(css)) !== null) last = m;
    if (!last) return {};
    const start = last.index + last[0].length;
    let depth = 1, i = start;
    while (i < css.length && depth > 0) {
      if (css[i] === "{") depth++;
      else if (css[i] === "}") depth--;
      i++;
    }
    return grab(css.slice(start, i - 1));
  };
  return {
    dark: { ...pick(":root,"), ...pick('[data-theme="dark"]') },
    light: pick(':root[data-theme="light"]'),
  };
}

const MEASURE = (theme) => {
  const parse = (c) => {
    const m = (c || "").match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(",").map((v) => parseFloat(v));
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const over = (fg, bg) => ({
    r: fg.r * fg.a + bg.r * (1 - fg.a),
    g: fg.g * fg.a + bg.g * (1 - fg.a),
    b: fg.b * fg.a + bg.b * (1 - fg.a),
    a: 1,
  });
  const hex = (c) => "#" + [c.r, c.g, c.b].map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");

  // Selection is deliberately independent of which colour mechanism an element
  // uses: a page title is any h1 in <main> (plus h2/h3 that carry one of the
  // classes this probe is about), and a money figure is a leaf whose text looks
  // numeric and whose class says `tabular-nums` (the format every money figure
  // in this codebase uses) — so the SAME elements are found before and after a
  // class is swapped, and a page that already uses a token shows up as passing
  // rather than disappearing from the set.
  const wanted = ["text-slate-50", "text-slate-100", "text-white", "text-strong"];
  const looksLikeMoney = (t) => /\d/.test(t) && !/[A-Za-z]/.test(t) && /[$€£,.%]|\d{4,}/.test(t);
  const hasWanted = (cls) => wanted.some((w) => cls.split(/\s+/).includes(w));
  const isTitleEl = (el, cls) => el.tagName === "H1" || ((el.tagName === "H2" || el.tagName === "H3") && hasWanted(cls));
  const isFigureEl = (el, cls, text) => {
    if (el.children.length !== 0 || !looksLikeMoney(text)) return false;
    return cls.split(/\s+/).includes("tabular-nums") || hasWanted(cls);
  };

  const root = document.querySelector("main") ?? document.body;
  const bodyBg = (() => {
    const c = parse(getComputedStyle(document.body).backgroundColor);
    return c && c.a > 0 ? c : { r: 255, g: 255, b: 255, a: 1 };
  })();

  const chainOf = (el) => {
    const chain = [];
    let n = el;
    while (n && n !== document.documentElement) { chain.push(n); n = n.parentElement; }
    return chain.reverse();
  };
  const ground = (el) => {
    let acc = bodyBg;
    let opaque = { r: 255, g: 255, b: 255, a: 1 };
    let opacityAncestor = null;
    for (const node of chainOf(el)) {
      const cs = getComputedStyle(node);
      const bg = parse(cs.backgroundColor);
      const op = parseFloat(cs.opacity);
      if (isFinite(op) && op < 1 && opacityAncestor === null) opacityAncestor = op;
      if (bg && bg.a > 0) acc = over({ ...bg, a: bg.a * (isFinite(op) ? op : 1) }, acc);
      if (acc.a >= 0.999) { opaque = acc; break; }
    }
    return { ground: acc.a >= 0.999 ? acc : over(acc, { r: 255, g: 255, b: 255, a: 1 }), opacityAncestor };
  };

  const hits = [];
  const candidates = Array.from(root.querySelectorAll("h1, h2, h3, span, div, td, strong, b, p"));
  for (const el of candidates) {
    const cls = typeof el.className === "string" ? el.className : "";
    const text = (el.textContent || "").trim();
    if (!text) continue;
    if (!isTitleEl(el, cls) && !isFigureEl(el, cls, text)) continue;
    const cs = getComputedStyle(el);
    const fg = parse(cs.color);
    if (!fg) continue;
    const g = ground(el);
    const size = parseFloat(cs.fontSize);
    const weight = parseInt(cs.fontWeight, 10) || 400;
    const large = size >= 24 || (size >= 18.66 && weight >= 700);
    hits.push({
      tag: el.tagName.toLowerCase(),
      text: text.slice(0, 40),
      cls,
      fg: hex(fg),
      bg: hex(g.ground),
      font_px: Math.round(size * 10) / 10,
      weight,
      large,
      ancestor_opacity_lt_1: g.opacityAncestor,
      in_main: root.contains(el),
    });
  }
  return { theme, hits };
};

async function login(page, [email, password]) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.evaluate((t) => localStorage.setItem("hopefx-theme", t), THEME);
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#identifier", { timeout: 15000 });
  await page.type("#identifier", email, { delay: 6 });
  await page.type("#password", password, { delay: 6 });
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  unpackIfNeeded();
  const declared = declaredGrounds();
  const grounds = declared[THEME] ?? {};
  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: "shell",
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"],
  });
  const seed = await browser.newPage();
  await seed.setViewport({ width: 1440, height: 900 });
  await login(seed, CREDS[role]);
  await seed.close();

  const out = { role, base: BASE, theme: THEME, settle_ms: SETTLE_MS, routes: [], declared_grounds: grounds };
  for (const route of routes) {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await page.evaluateOnNewDocument((t) => { try { localStorage.setItem("hopefx-theme", t); } catch { /* ignore */ } }, THEME);
    let err = null;
    try {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await sleep(SETTLE_MS);
      const { hits } = await page.evaluate(MEASURE, THEME);
      const html = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
      const measured = hits.map((h) => {
        const fg = parseHex(h.fg), bg = parseHex(h.bg);
        const ratio = fg && bg ? Math.round(contrast(fg, bg) * 100) / 100 : null;
        const floor = h.large ? 3.0 : 4.5;
        const tokenHit = Object.entries(grounds).find(([, v]) => v === h.bg)?.[0] ?? "(no token match)";
        return { ...h, ratio, floor, pass: ratio !== null && ratio >= floor, ground_src: tokenHit };
      });
      if (shotDir) await page.screenshot({ path: path.join(shotDir, `${route.replace(/\//g, "_") || "_root"}-${THEME}.png`), fullPage: false });
      out.routes.push({ route, theme: html, hits: measured });
      const worst = measured.length ? Math.min(...measured.map((m) => (m.ratio ?? 99))) : null;
      console.log(`${route.padEnd(12)} theme=${String(html).padEnd(5)} targets=${measured.length} worst=${worst} ${measured.length ? (measured.every((m) => m.pass) ? "ALL PASS" : "FAIL") : ""}`);
    } catch (e) {
      err = String(e).slice(0, 200);
      out.routes.push({ route, error: err });
      console.log(`${route.padEnd(12)} ERROR ${err}`);
    }
    await page.close();
  }
  await browser.close();
  writeFileSync(outPath, JSON.stringify(out, null, 2));
  const all = out.routes.flatMap((r) => r.hits ?? []);
  const failing = all.filter((h) => !h.pass);
  console.log(`\n${all.length} targeted elements · ${all.length - failing.length} pass · ${failing.length} below floor`);
  for (const f of failing) console.log(`  FAIL ${f.ratio}:1 <${f.tag}> ${f.cls.slice(0, 70)} :: ${f.text}`);
  console.log(`wrote ${outPath}`);
}

main().catch((e) => { console.error(e); process.exit(1); });
