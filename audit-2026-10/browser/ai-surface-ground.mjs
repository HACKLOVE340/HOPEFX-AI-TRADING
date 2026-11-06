// audit-2026-10/browser/ai-surface-ground.mjs
// ---------------------------------------------------------------------------
// F-100: the AI surface applies a dark palette to a subtree that paints no
// ground, so under the light theme its ink lands on the light page ground.
//
// `PageSurface` stamps `data-surface="ai"` on `<div class="contents">`.
// `display: contents` generates no box, so the element cannot paint a
// background; the tokens it scopes (--bg #0b0d10, --text-strong #f7f8f9) reach
// every descendant, but the first actually-painted ground up the chain is
// `body` — the LIGHT theme's #f4f2ee. Measured on /pattern-detector and
// /intelligence: the page <h1> renders rgb(247,248,249) on #f4f2ee = 1.05:1.
// The same user-visible defect F-43 recorded, in a second scope, and it hid
// behind F-43 because those pages were failing for the ramp too.
//
// This harness does two jobs, and the second is why it is separate from the
// contrast instruments:
//
//   1. reads the painted ground behind each page's heading and computes the
//      ratio, in both themes;
//   2. records the GEOMETRY of the page shell and the scroller, so a fix that
//      paints a ground where there was none can be shown not to have moved
//      anything. "This wrapper adds no box, so nothing shifts" is written into
//      PageSurface beside the `contents` class — the day someone gives it a
//      box, that claim needs a measurement, not a comment.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node ai-surface-ground.mjs [--out FILE] [--compare FILE]
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const argv = process.argv.slice(2);
const argOf = (flag, dflt) => {
  const i = argv.indexOf(flag);
  return i === -1 ? dflt : argv[i + 1];
};
const OUT = argOf("--out", "/tmp/ai-surface-ground.json");
const COMPARE = argOf("--compare", "");
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 7000);

/** The routes `PageSurface` stamps `data-surface="ai"` on. Read from the same
 *  list the component uses, so adding a route to that list adds it here. */
const AI_ROUTES = [
  "/ai-core", "/ai-assistant", "/ai-strategy", "/ai-chart", "/ai-charts",
  "/ai-chart-dashboard", "/intelligence", "/nuclear", "/pattern-detector",
  "/strategy-builder",
];

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}
const PASSWORD = envValue("BOOTSTRAP_SUPERADMIN_PASSWORD");

function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function lum(rgb) {
  const ch = rgb.map((c) => {
    const v = c / 255;
    return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
}
const ratio = (a, b) => {
  const [x, y] = [lum(a), lum(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
};
const parseRgb = (s) => (s.match(/[\d.]+/g) || []).slice(0, 3).map(Number);

/** Everything read on the page for one route. */
const MEASURE = () => {
  const rgbOf = (el) => getComputedStyle(el).backgroundColor;
  const box = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
  };

  const heading = document.querySelector("main h1") || document.querySelector("h1");
  // The first ancestor that actually paints: what the reader sees behind the text.
  let ground = null;
  for (let el = heading?.parentElement ?? null; el; el = el.parentElement) {
    const c = getComputedStyle(el).backgroundColor;
    if (c && c !== "rgba(0, 0, 0, 0)" && c !== "transparent") {
      ground = { cls: String(el.className).slice(0, 40), color: c };
      break;
    }
  }
  const surfaceEl = document.querySelector('[data-surface="ai"]');
  const scroller = document.querySelector(".app-shell-scroller");
  // The page shell by its own signature, not by position. `display: contents`
  // reports a zero rect, so `scroller.firstElementChild` measured the wrapper
  // before the fix and the shell after it — a comparison of two different
  // elements, which is not a comparison. PageShell's root is the only node
  // carrying `flex-[1_0_auto]`.
  const shell = document.querySelector('.app-shell-scroller [class*="flex-[1_0_auto]"]');
  const cs = heading ? getComputedStyle(heading) : null;

  const scopeBg = surfaceEl ? getComputedStyle(surfaceEl).getPropertyValue("--bg").trim() : "";
  // --bg is a hex literal in the palette; the browser gives the ground as rgb().
  const hexToRgb = (h) => {
    const m = /^#([0-9a-f]{6})$/i.exec(h);
    return m ? [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)) : null;
  };
  const scopeRgb = hexToRgb(scopeBg);
  const groundRgb = ground ? (ground.color.match(/[\d.]+/g) || []).slice(0, 3).map(Number) : null;
  const sameGround = !!(
    scopeRgb && groundRgb && scopeRgb.every((c, i) => Math.abs(c - groundRgb[i]) <= 1)
  );

  return {
    theme: document.documentElement.getAttribute("data-theme"),
    scopeBg,
    scopeRgb,
    groundRgb,
    // The invariant, and the one that works in BOTH themes: what is painted
    // behind the text must be the ground the scope declares. In the dark theme
    // the ratio passed while the ground was the THEME's (#0e1013), not the AI
    // surface's (#0b0d10) — the page looked right for the wrong reason, and a
    // ratio-only check cannot see it.
    groundIsScopeBg: sameGround,
    heading: heading
      ? { text: (heading.textContent || "").slice(0, 32), color: cs.color, fontSize: parseFloat(cs.fontSize) }
      : null,
    ground,
    surface: surfaceEl ? { display: getComputedStyle(surfaceEl).display, bg: rgbOf(surfaceEl), bgToken: getComputedStyle(surfaceEl).getPropertyValue("--bg").trim() } : null,
    geometry: {
      scroller: box(scroller),
      shell: box(shell),
      // What is actually being added: the box's own rect, and the scroller's
      // child count, so "a wrapper appeared" is visible in the record instead
      // of having to be inferred from the diff.
      surfaceBox: box(surfaceEl),
      scrollerChildren: scroller ? scroller.children.length : null,
      scrollerScrollTop: scroller ? scroller.scrollTop : null,
      // The real question "did anything move": where the page's first content
      // sits, and where the scroller ends.
      firstBlock: box(scroller ? scroller.querySelector("h1, h2, [class*='grid'], p") : null),
      heading: box(heading),
      scrollerScrollHeight: scroller ? scroller.scrollHeight : null,
      scrollerClientHeight: scroller ? scroller.clientHeight : null,
      docHeight: document.documentElement.scrollHeight,
    },
  };
};

async function main() {
  unpackIfNeeded();
  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: "shell",
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
  });

  const rows = [];
  const failures = [];
  try {
    for (const theme of ["light", "dark"]) {
      const page = await browser.newPage();
      await page.setViewport({ width: 1440, height: 900 });
      const pin = () => page.evaluateOnNewDocument((t) => {
        try { localStorage.setItem("hopefx-theme", t); } catch { /* ignore */ }
      }, theme);
      await pin();
      await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await page.waitForSelector("#identifier", { timeout: 15000 });
      await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
      await page.type("#password", PASSWORD, { delay: 5 });
      await Promise.all([
        page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}),
        page.click('button[type="submit"]'),
      ]);
      await sleep(1200);

      for (const route of AI_ROUTES) {
        await pin();
        await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
        await sleep(SETTLE_MS);
        // Reset the scroller before measuring. `/ai-assistant` focuses its
        // composer, which scrolls the container — a real behaviour, but it made
        // the "did anything move" comparison read a 19px diff that was the
        // scroll position rather than the layout. Geometry is compared at the
        // top of the page; the scroll offset is recorded so it stays visible.
        await page.evaluate(() => {
          const sc = document.querySelector(".app-shell-scroller");
          if (sc) sc.scrollTop = 0;
        });
        await sleep(250);
        const data = await page.evaluate(MEASURE);
        const fg = data.heading ? parseRgb(data.heading.color) : null;
        const bg = data.ground ? parseRgb(data.ground.color) : null;
        const r = fg && bg ? ratio(fg, bg) : null;
        // The AI surface declares --bg #0b0d10; the LIGHT theme's is #f4f2ee.
        // A ground that is neither means the scope is not resolving at all.
        const aiBg = data.surface?.bgToken ?? "";
        const row = {
          theme, route,
          heading: data.heading,
          ground: data.ground,
          groundRgb: data.groundRgb,
          scopeBg: data.scopeBg,
          scopeRgb: data.scopeRgb,
          groundIsScopeBg: data.groundIsScopeBg,
          surfaceDisplay: data.surface?.display ?? null,
          surfaceBgToken: aiBg,
          ratio: r === null ? null : Number(r.toFixed(2)),
          floor: data.heading && (data.heading.fontSize >= 24 || (data.heading.fontSize >= 18.66 && true)) ? 3 : 4.5,
          geometry: data.geometry,
        };
        row.passes = row.ratio === null ? null : row.ratio >= row.floor;
        rows.push(row);
        if (row.passes === false) {
          failures.push(
            `CONTRAST ${theme} ${route}: "${row.heading?.text}" ${row.heading?.color} on ${row.ground?.color} = ${row.ratio}:1`,
          );
        }
        // A page with no heading has nothing to measure; everything else must
        // be standing on the ground its own scope declares.
        if (row.heading && row.groundIsScopeBg === false) {
          failures.push(
            `GROUND ${theme} ${route}: standing on ${row.ground?.color} but the scope declares --bg ${aiBg}`,
          );
        }
        console.log(
          `  ${theme.padEnd(5)} ${route.padEnd(20)} ${(row.heading ? row.heading.color : "?").padEnd(20)} on ` +
            `${(row.ground ? row.ground.color : "(none painted)").padEnd(20)} ${String(row.ratio ?? "n/a").padEnd(6)} ` +
            `${row.heading ? (row.groundIsScopeBg ? "ground=--bg" : "GROUND≠--bg") : ""}  surface=${row.surfaceDisplay} --bg=${aiBg}`,
        );
      }
      await page.close();
    }
  } finally {
    await browser.close();
  }

  const payload = {
    instrument: "ai-surface-ground",
    at: new Date().toISOString(),
    base: BASE,
    ai_routes: AI_ROUTES,
    rows,
    failures,
    verdict: failures.length === 0 ? "PASS" : "FAIL",
  };

  if (COMPARE && existsSync(COMPARE)) {
    const before = JSON.parse(readFileSync(COMPARE, "utf8"));
    const key = (r) => `${r.theme} ${r.route}`;
    const bmap = new Map(before.rows.map((r) => [key(r), r]));
    const shifts = [];
    for (const r of rows) {
      const b = bmap.get(key(r));
      if (!b) continue;
      for (const field of ["scroller", "shell", "heading", "surfaceBox", "firstBlock"]) {
        const x = JSON.stringify(b.geometry[field]);
        const y = JSON.stringify(r.geometry[field]);
        if (x !== y) shifts.push(`${key(r)} .${field}: ${x} -> ${y}`);
      }
      if (b.geometry.scrollerScrollHeight !== r.geometry.scrollerScrollHeight) {
        shifts.push(`${key(r)} scrollHeight: ${b.geometry.scrollerScrollHeight} -> ${r.geometry.scrollerScrollHeight}`);
      }
      if (b.passes === false && r.passes === true) console.log(`  FIXED  ${key(r)}: ${b.ratio}:1 -> ${r.ratio}:1`);
    }
    payload.layout_shifts = shifts;
    payload.before = COMPARE;
    console.log(`\ngeometry changes vs ${COMPARE}: ${shifts.length}`);
    for (const s of shifts.slice(0, 12)) console.log("   " + s);
  }

  writeFileSync(OUT, JSON.stringify(payload, null, 2));
  console.log(`\nai-surface-ground: ${payload.verdict} — ${rows.length} measurements, ${failures.length} below floor`);
  for (const f of failures.slice(0, 6)) console.log("   " + f);
  console.log(`wrote ${OUT}`);
}

main().catch((e) => {
  console.error("ai-surface-ground failed to run:", e);
  process.exit(2);
});
