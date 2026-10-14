// audit-2026-10/browser/contrast-rendered.mjs
// ---------------------------------------------------------------------------
// Rendered colour combinations, measured on the DOM instead of on pixels.
//
// For every text-bearing element inside <main> it resolves the ACTUAL pair the
// reader sees:
//   foreground = computed color of the element (walking up if inherited)
//   background = nearest ancestor with a non-transparent background-color,
//                composited over the next one if the colour has alpha
// and computes the WCAG 2.1 ratio for that pair, applying the large-text
// exemption (>= 24px, or >= 18.66px bold -> floor 3.0, otherwise 4.5).
//
// Why not pixels: page-contrast.py sampled screenshots and "found" failures on
// pairs no reader ever sees (a dark chart block made --text land on #101828 at
// 1.10:1). Pixels do not carry the text-to-ground pairing. This does.
//
// Reported per route: how many text elements were measured (denominator) and how
// many fall below the floor, with examples. Elements with no text, hidden
// elements and text inside <canvas> (drawn, not styled) are excluded and the
// exclusions are counted so the denominator is auditable.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node contrast-rendered.mjs <role> <routes.txt> <out.json>
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import path from "node:path";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 8000);
const shotDir = process.env.SHOT_DIR ?? "";
if (shotDir) { mkdirSync(shotDir, { recursive: true }); }
// FORCE_THEME=dark|light pins the theme before the app boots, so the SAME pages can
// be measured under both palettes. Without it the theme is whatever ThemeContext
// resolves (stored preference -> OS preference -> dark), and headless Chromium
// reports a light OS preference, which is why every capture in this audit is light.
const FORCE_THEME = process.env.FORCE_THEME ?? "";
const role = process.argv[2] ?? "superadmin";
const routesFile = process.argv[3] ?? "routes.txt";
const outPath = process.argv[4] ?? "contrast-rendered.json";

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

async function login(page, [email, password]) {
  if (FORCE_THEME) {
    await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.evaluate((t) => localStorage.setItem("hopefx-theme", t), FORCE_THEME);
  }
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#identifier", { timeout: 15000 });
  await page.type("#identifier", email, { delay: 6 });
  await page.type("#password", password, { delay: 6 });
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 });
}

const MEASURE = () => {
  const parse = (c) => {
    const m = (c || "").match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(",").map((v) => parseFloat(v));
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const lin = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
  const lum = (c) => 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b);
  const ratio = (a, b) => {
    const l1 = lum(a), l2 = lum(b);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  };
  const over = (fg, bg) => ({
    r: fg.r * fg.a + bg.r * (1 - fg.a),
    g: fg.g * fg.a + bg.g * (1 - fg.a),
    b: fg.b * fg.a + bg.b * (1 - fg.a),
    a: 1,
  });
  const hex = (c) => "#" + [c.r, c.g, c.b].map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");

  const root = document.querySelector("main") ?? document.body;
  const pageBg = (() => {
    let el = document.body;
    const white = { r: 255, g: 255, b: 255, a: 1 };
    return parse(getComputedStyle(el).backgroundColor) ?? white;
  })();

  // Composite the whole ancestor chain, outermost first, so that an element's
  // `opacity` fades what is behind it as well as what is inside it. The first
  // version of this function walked upwards and ignored `opacity` entirely: on
  // /login, whose card is a translucent panel, it returned the card's raw
  // background (#101928 dark navy) instead of the light grey the reader actually
  // sees, and reported dark-on-dark pairs at 1.07:1 that are not what is
  // rendered. Ancestor opacity now scales both the background it overlays and
  // the foreground inside it.
  const chainOf = (el) => {
    const chain = [];
    let n = el;
    while (n && n !== document.documentElement) { chain.push(n); n = n.parentElement; }
    return chain.reverse();                      // outermost -> innermost
  };
  // MC-20, re-applied 2026-10-14 after a recycle reverted it: this walked
  // outermost -> innermost and returned as soon as what it had accumulated was
  // opaque — which is always `body`, the first node in the chain. So the
  // composite never reached the element it was measuring: every pair in the pass
  // was "ink vs the page ground", never "ink vs the card, dialog, cell or button
  // it actually sits on". Measured over a full 97-route pass: 305 below-floor
  // examples, ONE distinct background among them. It reported white ink on a
  // dark button as 1.12:1 (false positive) and could not see dark ink on a dark
  // card at all (false negative). An opaque ancestor hides what is BEHIND the
  // element and says nothing about what is painted in front of it.
  const effectiveBg = (el) => {
    let acc = pageBg;
    for (const node of chainOf(el)) {
      const cs = getComputedStyle(node);
      const bg = parse(cs.backgroundColor);
      const op = parseFloat(cs.opacity);
      const opacity = isFinite(op) ? op : 1;
      if (bg && bg.a > 0) acc = over({ ...bg, a: bg.a * opacity }, acc);
    }
    return acc;
  };
  const effectiveAlpha = (el) => {
    let a = 1;
    for (const node of chainOf(el)) {
      const op = parseFloat(getComputedStyle(node).opacity);
      if (isFinite(op)) a *= op;
    }
    return a;
  };

  // WCAG 1.4.3 exempts inactive controls, and text over a background-image is
  // not resolvable from background-color alone. Both are classified rather than
  // silently counted, so the published number can exclude what the standard
  // excludes and flag what this instrument cannot resolve.
  const isDisabled = (el) => {
    let n = el;
    while (n && n !== document.documentElement) {
      if (n.disabled === true || n.getAttribute("aria-disabled") === "true") return true;
      n = n.parentElement;
    }
    return false;
  };
  const hasBgImage = (el) => {
    let n = el;
    while (n && n !== document.documentElement) {
      const bi = getComputedStyle(n).backgroundImage;
      if (bi && bi !== "none") return true;
      n = n.parentElement;
    }
    return false;
  };
  // Text sitting over a <canvas> is drawn on chart pixels, not on a CSS background,
  // so the computed background is not the ground the reader sees. Collected once and
  // tested by rectangle overlap.
  const canvasRects = Array.from(root.querySelectorAll("canvas")).map((c) => c.getBoundingClientRect())
    .filter((r) => r.width > 0 && r.height > 0);
  const overlapsCanvas = (r) => canvasRects.some((c) =>
    Math.min(r.right, c.right) - Math.max(r.left, c.left) > 1 &&
    Math.min(r.bottom, c.bottom) - Math.max(r.top, c.top) > 1);
  const measured = [], skipped = { noText: 0, hidden: 0, canvasText: 0, overCanvas: 0 };
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  let node;
  while ((node = walk.nextNode())) {
    const txt = (node.nodeValue || "").replace(/\s+/g, " ").trim();
    if (!txt) { skipped.noText++; continue; }
    const el = node.parentElement;
    if (!el || seen.has(el)) continue;
    seen.add(el);
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden" || parseFloat(cs.opacity) < 0.1) { skipped.hidden++; continue; }
    if (el.closest("canvas")) { skipped.canvasText++; continue; }
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) { skipped.hidden++; continue; }
    const fg = parse(cs.color);
    if (!fg) continue;
    const bg = effectiveBg(el);
    // fade the glyph by its own alpha and by every ancestor's opacity, then
    // composite it over the ground it is drawn on
    const alpha = fg.a * effectiveAlpha(el);
    const fgSolid = alpha < 1 ? over({ ...fg, a: alpha }, bg) : fg;
    const size = parseFloat(cs.fontSize) || 14;
    const weight = parseInt(cs.fontWeight, 10) || 400;
    const large = size >= 24 || (size >= 18.66 && weight >= 700);
    const floor = large ? 3.0 : 4.5;
    // Which ancestor actually painted the ground. Without this a failing row
    // says "#147745 on #667e71" and nothing in the source contains #667e71: a
    // composited ground belongs to a chain, and the fix belongs to the specific
    // link that painted it. Only recorded for rows that fail, so the pass does
    // not grow for the 1,300 that pass.
    const groundChain = () => chainOf(el).map((node) => {
      const cs2 = getComputedStyle(node);
      const bg2 = parse(cs2.backgroundColor);
      const op2 = parseFloat(cs2.opacity);
      if (!bg2 || bg2.a === 0) return null;
      return `${node.tagName.toLowerCase()}.${(node.className || "").toString().trim().split(/\s+/).slice(0, 3).join(".")}` +
             `[${hex({ ...bg2, a: bg2.a })}${bg2.a < 1 ? `/${bg2.a}` : ""}${isFinite(op2) && op2 < 1 ? ` op${op2}` : ""}]`;
    }).filter(Boolean).slice(-4);
    measured.push({
      rect: { x: Math.round(r.left + window.scrollX), y: Math.round(r.top + window.scrollY),
              w: Math.round(r.width), h: Math.round(r.height) },
      text: txt.slice(0, 60),
      tag: el.tagName.toLowerCase(),
      cls: (el.className || "").toString().slice(0, 60),
      chain: ratio(fgSolid, bg) < floor ? groundChain() : undefined,
      fg: hex(fgSolid), bg: hex(bg),
      size, weight, large,
      ratio: Math.round(ratio(fgSolid, bg) * 100) / 100,
      floor,
      below: ratio(fgSolid, bg) < floor,
      disabled: isDisabled(el),
      overImage: hasBgImage(el),
      overCanvas: overlapsCanvas(r),
    });
  }
  const below = measured.filter((m) => m.below);
  const belowExempt = below.filter((m) => m.disabled);          // WCAG-exempt: inactive controls
  // A gradient/image background cannot be resolved from background-color, so those
  // elements are counted separately instead of being reported as failures. The
  // "Sign In" button is the case that forced this: it is white on a blue gradient,
  // which computed styles cannot see, and the first corrected pass called it 1.12:1.
  const belowUnresolved = below.filter((m) => !m.disabled && (m.overImage || m.overCanvas));
  const belowLive = below.filter((m) => !m.disabled && !m.overImage && !m.overCanvas);  // resolvable
  return {
    theme: document.documentElement.getAttribute("data-theme") || "(none)",
    surface: root.getAttribute("data-surface") || "(none)",
    measured: measured.length,
    below: below.length,
    below_live: belowLive.length,
    below_disabled_exempt: belowExempt.length,
    below_over_image_unresolved: belowUnresolved.length,
    unresolved_examples: belowUnresolved.slice(0, 5),
    skipped,
    examples: belowLive.sort((a, b) => a.ratio - b.ratio).slice(0, 12),
    // every below-floor element with its rect, so the painted ground behind it can be
    // sampled from the screenshot offline (descendant layers, gradients, canvas pixels)
    below_all: belowLive.sort((a, b) => a.ratio - b.ratio).slice(0, 150),
    exempt_examples: belowExempt.slice(0, 4),
  };
};

async function main() {
  unpackIfNeeded();
  const routes = readFileSync(routesFile, "utf8").split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
  mkdirSync(path.dirname(outPath), { recursive: true });
  const results = existsSync(outPath)
    ? JSON.parse(readFileSync(outPath, "utf8"))
    : { role, base: BASE, settle_ms: SETTLE_MS, forced_theme: FORCE_THEME || "(none)",
        instrument: "computed styles, content-scoped, WCAG 2.1", pages: [] };
  const done = new Set(results.pages.map((p) => p.route));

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

  // Every page re-pins the theme: the seed page's localStorage is per-origin and
  // shared, but a fresh page context is created per route below.
  const pinTheme = async (p) => {
    if (!FORCE_THEME) return;
    await p.evaluateOnNewDocument((t) => {
      try { localStorage.setItem("hopefx-theme", t); } catch { /* ignore */ }
    }, FORCE_THEME);
  };

  for (const route of routes) {
    if (done.has(route)) continue;
    if (results.forced_theme !== (FORCE_THEME || "(none)")) {
      console.error("refusing to append: this file was captured with forced_theme=" +
        results.forced_theme + " and this run forces " + (FORCE_THEME || "(none)") +
        " -- deleting the file is safer than mixing two themes in one dataset");
      process.exit(2);
    }
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await pinTheme(page);
    let row;
    try {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await sleep(SETTLE_MS);
      const data = await page.evaluate(MEASURE);
      // full-page screenshot with the SAME viewport the rects were measured in, so
      // offline sampling can map a rect to the pixels that were painted there
      const shot = path.join(shotDir, route.replace(/[^\w-]/g, "_") + ".jpg");
      await page.screenshot({ path: shot, fullPage: true, type: "jpeg", quality: 80 });
      data.screenshot = path.basename(shot);
      row = { route, ...data };
      console.log(`  ${route.padEnd(24)} theme=${String(data.theme).padEnd(6)} measured=${String(data.measured).padStart(4)} below_live=${String(data.below_live).padStart(3)} exempt=${String(data.below_disabled_exempt).padStart(3)}` +
        (data.examples.length ? `  worst=${data.examples[0].ratio} (${data.examples[0].fg} on ${data.examples[0].bg})` : ""));
    } catch (err) {
      row = { route, error: String(err).slice(0, 300) };
      console.log(`  ${route.padEnd(24)} ERROR ${row.error}`);
    } finally {
      await page.close().catch(() => {});
    }
    results.pages.push(row);
    writeFileSync(outPath, JSON.stringify(results, null, 2));
  }
  results.finishedAt = new Date().toISOString();
  writeFileSync(outPath, JSON.stringify(results, null, 2));
  // MC-20's control: the bug's signature was every pair resolving to one ground.
  // A run cannot be quiet about that -- one distinct ground across a platform is
  // not a palette, it is a broken walk.
  const grounds = new Map();
  for (const p of results.pages) {
    for (const r of [...(p.examples || []), ...(p.below_all || [])]) {
      if (r.bg) grounds.set(r.bg, (grounds.get(r.bg) || 0) + 1);
    }
  }
  results.ground_distribution = Object.fromEntries([...grounds].sort((a, b) => b[1] - a[1]).slice(0, 12));
  results.distinct_grounds = grounds.size;
  console.log(`  grounds used: ${grounds.size} distinct` +
    (grounds.size ? ` — ${[...grounds].sort((a, b) => b[1] - a[1]).slice(0, 5).map(([c, n]) => `${c} x${n}`).join(", ")}` : ""));

  const tot = results.pages.reduce((n, p) => n + (p.measured || 0), 0);
  const bad = results.pages.reduce((n, p) => n + (p.below_live ?? p.below ?? 0), 0);
  const exm = results.pages.reduce((n, p) => n + (p.below_disabled_exempt || 0), 0);
  const img = results.pages.reduce((n, p) => n + (p.below_over_image_unresolved || 0), 0);
  if (tot > 40 && grounds.size === 1) {
    console.error(`\nREFUSING TO REPORT: ${tot} text elements measured and every one of them resolved to the same ` +
      `ground (${[...grounds.keys()][0]}). That is the signature of the ancestor composite returning early at body ` +
      `(MC-20) -- a run in this state is not measuring what ink sits on.`);
    process.exitCode = 2;
  }
  console.log(`\nwrote ${outPath} — ${results.pages.length} pages, ${tot} text elements measured`);
  console.log(`  below floor: ${bad} live + ${exm} disabled-exempt = ${bad + exm}`);
  console.log(`  unresolved by this method: ${img} (gradient/image background or over a <canvas>)`);
  await browser.close();
}

main().catch((e) => { console.error("FATAL", e); process.exit(1); });
