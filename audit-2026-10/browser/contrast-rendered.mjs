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
const BAND_SETTLE = Number(process.env.BAND_SETTLE ?? 320);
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
// Credentials: the LIVE password first, the bootstrap seed value as the fallback.
//
// Until 2026-10-14 the database password was whatever `.env` said, because the startup
// seed re-applied `BOOTSTRAP_*_PASSWORD` over any account whose hash did not match it —
// so reading `.env` here always worked. That behaviour was a defect (a rotation was
// reverted by the next restart, and the environment file outranked the account), and it
// is fixed: after a `scripts/create_superadmin.py --reset`, `.env` is stale by design.
// The instrument therefore takes the account's own password, and says so when it only
// has the seed value, because a walk that silently fails to sign in is a walk whose
// every page is the login screen.
const LIVE_PASSWORD = process.env.HOPEFX_SUPERADMIN_PASSWORD ?? "";
const CREDS = {
  trader: ["trader@hopefx.io", process.env.HOPEFX_TRADER_PASSWORD || envValue("BOOTSTRAP_TRADER_PASSWORD")],
  admin: ["admin@hopefx.io", process.env.HOPEFX_ADMIN_PASSWORD || envValue("BOOTSTRAP_ADMIN_PASSWORD")],
  superadmin: ["superadmin@hopefx.io", LIVE_PASSWORD || envValue("BOOTSTRAP_SUPERADMIN_PASSWORD")],
};
if (!LIVE_PASSWORD && process.env.HOPEFX_SUPERADMIN_PASSWORD !== "") {
  console.warn(
    "WARNING: no HOPEFX_SUPERADMIN_PASSWORD in the environment — falling back to the .env " +
      "bootstrap value. If the account's password was rotated, the login will fail and every " +
      "page will measure the sign-in screen.",
  );
}

function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// A reader scrolls; the instrument has to as well. THE REVEAL PASS IS GONE, and
// that is deliberate: a pre-scroll that walks the document and then returns to the
// top only works for a reveal that does not revert. The landing page's sections
// animate in and fade back out when they leave the viewport, so after the pass
// every below-fold section was hidden again -- the pass converted 111 real
// measurements into 111 silent skips (F-117's first fix, which therefore looked
// like a clean page). MEASURE now walks the document band by band and measures
// each screen while it is on screen; see the band walk there.
// F-117's phantom rows, kept as history: / and /landing at 111 elements each,
// ratio 1.00, #f4f2ee on #f4f2ee -- the animation's start state reported as a
// contrast failure.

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

/** Routes where landing on the sign-in screen IS the page. */
const AUTH_ROUTES = new Set(["/login", "/register", "/forgot-password", "/reset-password"]);

/**
 * Is this page the sign-in screen, whatever URL was asked for?
 *
 * The harness used to file whatever rendered under the route it requested. On a
 * 97-route light pass the session lapsed for seven routes (F-46, the refresh
 * rotation race) and `/wallet`, `/sub-accounts`, `/elite`, `/ai-assistant`,
 * `/mobile` and `/*` were each measured as **the login card**: 13 below-floor
 * rows apiece, attributed to six pages that never rendered. The instrument was
 * reporting a page it had not measured, which is worse than a wrong ratio.
 */
const ON_LOGIN = () => !!document.querySelector("#identifier") && !!document.querySelector("#password");

async function ensureSignedIn(page, route, creds) {
  if (AUTH_ROUTES.has(route)) return "auth-route";
  let onLogin = await page.evaluate(ON_LOGIN).catch(() => false);
  if (!onLogin) return "ok";
  // One re-authentication. A session lost to a transient rotation race comes
  // back; a genuinely dead session will land here again and the row is skipped.
  await login(page, creds);
  await page.evaluate((t) => { try { localStorage.setItem("hopefx-theme", t); } catch { /* ignore */ } }, FORCE_THEME);
  await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await sleep(SETTLE_MS);
  onLogin = await page.evaluate(ON_LOGIN).catch(() => false);
  return onLogin ? "still-signed-out" : "recovered";
}

const MEASURE = async () => {
  // Chromium reports a computed `color-mix()` as `color(srgb r g b / a)` with
  // 0-1 channel floats, and a hex literal is reported as `rgb()`. A reader that
  // only knows `rgb()` returns null for the first form, and a null background is
  // indistinguishable from "this element paints nothing" -- so the walk silently
  // substitutes the ancestor's ground and reports a ratio for a surface that is
  // not what is on screen. Found on the reliability chips: `color-mix(in srgb,
  // var(--warn) 13%, var(--surface))` read as no ground at all and the row was
  // scored against the card behind it.
  const parse = (c) => {
    const m = (c || "").match(/rgba?\(([^)]+)\)/);
    if (m) {
      const p = m[1].split(",").map((v) => parseFloat(v));
      return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
    }
    const cm = (c || "").match(/color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*\/\s*([\d.]+))?\)/);
    if (cm) {
      return { r: parseFloat(cm[1]) * 255, g: parseFloat(cm[2]) * 255, b: parseFloat(cm[3]) * 255,
               a: cm[4] === undefined ? 1 : parseFloat(cm[4]) };
    }
    return null;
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

  // A looping animation has no settled frame, so a single reading of it is a
  // sample of whatever phase the run caught: the `LIVE` dot measured 2.81:1 on
  // one light pass and 7.75:1 on another, and the difference was the sampler,
  // not the page. For each element still mid-animation after settleAll, this
  // steps its own animations across one iteration, keeps the alpha the reader
  // would see at its weakest, and judges the element there. Animated text is
  // then measured at its worst frame rather than sampled at an arbitrary one.
  //
  // Stated limit: this walks the element's OWN animations. An opacity animation
  // on an ancestor of the text is not captured (the chain above still
  // composites whatever opacity that ancestor happens to hold).
  const worstFrame = new WeakMap();
  const pinWorstFrame = (el) => {
    if (worstFrame.has(el)) return worstFrame.get(el);
    let lo = 1;
    try {
      const anims = el.getAnimations ? el.getAnimations() : [];
      for (const a of anims) {
        const dur = a.effect && a.effect.getComputedTiming ? a.effect.getComputedTiming().duration : 0;
        if (!dur || !isFinite(dur) || dur <= 0) continue;
        for (let i = 0; i <= 8; i += 1) {
          a.currentTime = (dur * i) / 8;
          lo = Math.min(lo, effectiveAlpha(el));
        }
        a.currentTime = null;              // hand the animation back to the timeline
      }
    } catch { /* no Web Animations API: the live sample stands */ }
    worstFrame.set(el, lo);
    return lo;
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
  // so the computed background is not the ground the reader sees. Re-read per band:
  // a viewport-relative rect is only valid at the scroll position it was taken at.
  let canvasRects = [];
  const canvasRectsNow = () => Array.from(root.querySelectorAll("canvas")).map((c) => c.getBoundingClientRect())
    .filter((r) => r.width > 0 && r.height > 0);
  const overlapsCanvas = (r) => canvasRects.some((c) =>
    Math.min(r.right, c.right) - Math.max(r.left, c.left) > 1 &&
    Math.min(r.bottom, c.bottom) - Math.max(r.top, c.top) > 1);
  const measured = [];
  // `offscreen` and `noInk` are diagnostics, not exclusions: an element whose own
  // colour this instrument cannot parse is counted, never quietly dropped.
  const skipped = { noText: 0, hidden: 0, canvasText: 0, overCanvas: 0, animating: 0, unrevealed: 0, noInk: 0, gradientText: 0 };
  const unrevealedSample = [];
  // MC-20's control needs a CONTRADICTION, not just a flat reading: a legal page
  // whose every element really does sit on the page ground is a correct result
  // (it blocked a whole run from /terms), while an element that has an opaque
  // ancestor of its own and still resolves to the page ground is a broken walk.
  const pageBgHex = hex(pageBg);
  let groundContradictions = 0;
  // A refusal that names only a COUNT sends the reader back to the source to
  // guess. Seven contradictions on /superadmin was a number; this makes it a
  // list -- the element, what it resolved to, and the ancestor chain with each
  // link's display/background/opacity, which is what distinguishes an element
  // whose ancestor really paints (a broken composite) from one whose ancestor
  // is `display: contents` or `opacity: 0` and paints nothing at all (a broken
  // CONTROL: the contradiction test looks at the parsed colour and ignores
  // whether the box exists).
  const contradictionSample = [];

  // Measure ONE text element, at the moment the page is scrolled to it and its
  // reveal has finished. A faded element is never judged mid-transition: the band
  // loop settles the whole band first (see settleAll), then calls this.
  const measureEl = (el, txt) => {
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden" || parseFloat(cs.opacity) < 0.1) { skipped.hidden++; return null; }
    if (el.closest("canvas")) { skipped.canvasText++; return null; }
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) { skipped.hidden++; return null; }
    // Text painted by a background-clip gradient has no ink colour to compare:
    // `color` is transparent and the glyphs ARE the background image. That is
    // unresolvable by this method, exactly like text over a photo -- not a
    // failure and not invisible. ("gold & forex" on /landing hit this.)
    if ((cs.webkitBackgroundClip || cs.backgroundClip) === "text") { skipped.gradientText++; return null; }
    const fg = parse(cs.color);
    if (!fg) { skipped.noInk++; return null; }
    const bg = effectiveBg(el);
    // fade the glyph by its own alpha and by every ancestor's opacity, then
    // composite it over the ground it is drawn on
    const alpha = fg.a * (worstFrame.has(el) ? worstFrame.get(el) : effectiveAlpha(el));
    const fgSolid = alpha < 1 ? over({ ...fg, a: alpha }, bg) : fg;
    // In view, settled, and still invisible: that is not a transient any more, it
    // is content the reader cannot reach. Counted apart from the contrast rows and
    // sampled by name, so a page cannot report "0 below floor" while half of it
    // never appeared -- which is what F-117's first fix did, when the pre-scroll
    // converted 111 failures into 111 silent skips.
    if (alpha < 0.02) {
      skipped.unrevealed++;
      if (unrevealedSample.length < 6) unrevealedSample.push({
        text: txt.slice(0, 40), tag: el.tagName.toLowerCase(),
        cls: (el.className || "").toString().slice(0, 60),
      });
      return null;
    }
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
    // A CONTRADICTION is: an inner opaque ancestor paints something other than
    // the page ground, AND the composite still came back as the page ground.
    //
    // The second half of that sentence was missing and it refused a whole run.
    // On /superadmin four headings sit inside a white card that contains a panel
    // painted the PAGE colour (`div[bg:#f4f2ee]` inside `div[bg:#ffffff]`) — a
    // sunken section inside a raised one. The composite correctly lands back on
    // #f4f2ee, the white card counts as "an inner opaque ancestor", and the walk
    // was accused of returning early at body. It had not: an ancestor really
    // paints the resolved colour. So the test now asks whether the chain
    // EXPLAINS the answer, and only an unexplained one is a broken walk.
    // body/html are excluded here as well: the injected-defect proof showed that
    // without the exclusion `body` — which paints the page ground by definition —
    // satisfies "an ancestor paints the resolved colour" and suppresses the very
    // contradiction this clause was added to sharpen.
    const paintsResolved = (n) => {
      if (n === document.body || n === document.documentElement) return false;
      const b = parse(getComputedStyle(n).backgroundColor);
      return !!b && b.a >= 0.999 && hex({ ...b, a: 1 }) === hex(bg);
    };
    const innerOpaque = chainOf(el).some((n) => {
      if (n === document.body || n === document.documentElement) return false;
      const b = parse(getComputedStyle(n).backgroundColor);
      return !!b && b.a >= 0.999 && hex(b) !== pageBgHex;
    }) && !chainOf(el).some(paintsResolved);
    if (innerOpaque && hex(bg) === pageBgHex) {
      groundContradictions++;
      if (contradictionSample.length < 8) contradictionSample.push({
        text: txt.slice(0, 40),
        tag: el.tagName.toLowerCase(),
        cls: (el.className || "").toString().slice(0, 60),
        resolved: hex(bg),
        page_ground: pageBgHex,
        descendants_of_note: chainOf(el).map((n) => {
          const cs3 = getComputedStyle(n);
          const b3 = parse(cs3.backgroundColor);
          const op3 = parseFloat(cs3.opacity);
          return `${n.tagName.toLowerCase()}.${(n.className || "").toString().trim().split(/\s+/).slice(0, 2).join(".")}` +
            `[display:${cs3.display}` +
            `${b3 && b3.a > 0 ? ` bg:${hex({ ...b3, a: b3.a })}${b3.a < 1 ? `/${b3.a}` : ""}` : " bg:none"}` +
            `${isFinite(op3) && op3 < 1 ? ` op:${op3}` : ""}` +
            `${n.getBoundingClientRect().width === 0 ? " zero-width" : ""}]`;
        }).slice(-6),
      });
    }
    const row = {
      rect: { x: Math.round(r.left), y: Math.round(r.top + scrollHost.scrollTop),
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
    };
    measured.push(row);
    return row;
  };

  // Candidate text elements, collected once. Measurement order is then decided by
  // where they sit on the page, not by the tree.
  const items = [];
  {
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const seen = new Set();
    let node;
    while ((node = walk.nextNode())) {
      const txt = (node.nodeValue || "").replace(/\s+/g, " ").trim();
      if (!txt) { skipped.noText++; continue; }
      const el = node.parentElement;
      if (!el || seen.has(el)) continue;
      seen.add(el);
      items.push({ el, txt, done: false });
    }
  }

  // Wait for a set of elements' reveals to finish. Event-driven, not a guessed
  // sleep: the first version of the band walk slept 320 ms and then judged
  // whatever it found, which counted 50 staggered card reveals as "in motion"
  // (dropped) and 15 more as "never appeared" -- the same guess, one level down.
  // An element that is still invisible keeps the loop alive to the grace limit,
  // because a stagger can take a second to reach it; an element that has appeared
  // ends the wait as soon as two consecutive samples stop moving.
  const settleAll = async (els, maxMs = 2600) => {
    if (!els.length) return;
    const t0 = performance.now();
    let prev = els.map((el) => effectiveAlpha(el));
    while (performance.now() - t0 < maxMs) {
      await new Promise((r) => setTimeout(r, 140));
      const now = els.map((el) => effectiveAlpha(el));
      const moving = now.some((v, i) => Math.abs(v - prev[i]) > 0.01);
      const invisible = now.some((v) => v < 0.02);
      prev = now;
      if (!moving && !invisible) break;
    }
    // Informational: how many of this band's elements were caught mid-reveal.
    skipped.animating += prev.filter((v) => v > 0.02 && v < 0.95).length;
    return prev;
  };

  // The band walk. The pass used to scroll the whole document first and then
  // measure everything from the top of the page. That is wrong for a reveal that
  // reverts when it leaves the viewport -- the landing page's sections animate in
  // and fade back out -- because by measurement time every below-fold section was
  // at opacity 0 again: either ratio-1 phantoms (111 on each of / and /landing,
  // F-117) or, once the faint guard existed, silent skips of half the page. A
  // reader scrolls and reads one screen at a time; the instrument now does the
  // same, so "0 below floor" means the content that appeared was legible, and
  // `unrevealed` counts the content that never appeared at all.
  // WHICH ELEMENT SCROLLS? Not the window, on any page inside the app shell.
  // `div.app-shell-scroller` is a fixed-height box with its own overflow, so
  // `window.scrollTo()` moves nothing and the document stays exactly one viewport
  // tall. The first version of this walk scrolled the window and therefore measured
  // the first screen of every app page and nothing else: /observability reported 53
  // of its 476 candidates measured, 263 of them still unmeasured when the walk
  // ended, and the page height never changed from 900. Public routes (/landing,
  // /terms) scroll the document and were measured correctly, which is exactly the
  // kind of split that makes an instrument look fine.
  const scrollHost = (() => {
    const shell = document.querySelector(".app-shell-scroller");
    if (shell && shell.scrollHeight > shell.clientHeight + 4) return shell;
    const doc = document.scrollingElement || document.documentElement;
    if (doc.scrollHeight > doc.clientHeight + 4) return doc;
    return shell || doc;
  })();
  // The visible band is the scroll host's own box: the app shell's scroller starts
  // below the header, so `0..innerHeight` would call an element "in view" while it
  // sits behind the header.
  const hostRect = scrollHost.getBoundingClientRect();
  const viewTop = scrollHost === document.scrollingElement ? 0 : hostRect.top;
  const viewBottom = scrollHost === document.scrollingElement ? window.innerHeight : hostRect.bottom;
  const viewH = Math.max(200, viewBottom - viewTop);
  const vh = viewH;
  const docH = scrollHost.scrollHeight;
  const step = Math.max(240, Math.round(viewH * 0.8));
  const BAND_SETTLE = Number(globalThis.__BAND_SETTLE ?? 320);
  let bands = 0;
  const bandLog = [];
  for (let y = 0; y < docH + step; y += step) {
    scrollHost.scrollTop = y;
    await new Promise((r) => setTimeout(r, BAND_SETTLE));
    bands++;
    // Kept as evidence: a walk that measures 53 of 476 candidates looks identical
    // to a clean page unless the counts per band are recorded.
    bandLog.push({ y, docH: scrollHost.scrollHeight, items: items.length, unmeasured: items.filter((i) => !i.done).length });
    canvasRects = canvasRectsNow();
    const top = viewTop - 40, bot = viewBottom + 40;
    // The thing that has to enter the viewport for this element to appear is not
    // always the element: a badge pinned to the top edge of a card is on screen
    // while the card it belongs to is not. Ask the wrapper that is holding it
    // invisible, and wait for THAT to be properly in view.
    const invisibleHolder = (el) => {
      let n = el;
      while (n && n !== document.body) {
        const o = parseFloat(getComputedStyle(n).opacity);
        if (isFinite(o) && o < 0.02) return n;
        n = n.parentElement;
      }
      return null;
    };
    const pending = [];
    for (const it of items) {
      if (it.done) continue;
      // getBoundingClientRect is VIEWPORT-relative, so the test is too: 0..vh.
      // (Comparing it against document coordinates silently excluded two thirds
      // of the page -- /landing measured 50 elements instead of 204.)
      const rr = (invisibleHolder(it.el) ?? it.el).getBoundingClientRect();
      if (rr.bottom < viewTop - 40) { it.done = true; continue; } // scrolled past
      if (rr.top > viewBottom + 40) continue;                      // still below: a later band
      // Only measure it when at least half of it is on screen. An element that
      // just clips the bottom edge has not been scrolled TO -- the previous band
      // marked such elements done and judged them from 20 px of visibility, which
      // is exactly how the pricing cards came back as "never appeared" while a
      // real reader sees them reveal in 400 ms.
      const vis = Math.min(rr.bottom, viewBottom) - Math.max(rr.top, viewTop);
      if (vis < Math.min(rr.height, viewH) * 0.5) continue;
      it.done = true;
      pending.push(it);
    }
    // Settle whatever his band is animating before judging any of it, then measure.
    const weak = pending.filter((it) => effectiveAlpha(it.el) < 0.95);
    if (weak.length) await settleAll(weak.map((it) => it.el));
    // Whatever is still moving is looping, and a loop never settles: pin it to
    // its weakest frame so the verdict does not depend on the sample instant.
    for (const it of pending) {
      const a = effectiveAlpha(it.el);
      if (a > 0.02 && a < 0.95) pinWorstFrame(it.el);
    }
    for (const it of pending) {
      if (!it.el.isConnected) continue;
      if (effectiveAlpha(it.el) < 0.02) {
        // It had its grace period in view and never appeared.
        skipped.unrevealed++;
        if (unrevealedSample.length < 6) unrevealedSample.push({
          text: it.txt.slice(0, 40), tag: it.el.tagName.toLowerCase(),
          cls: (it.el.className || "").toString().slice(0, 60),
        });
        continue;
      }
      measureEl(it.el, it.txt);
    }
  }
  scrollHost.scrollTop = 0;
  await new Promise((r) => setTimeout(r, 250));

  const below = measured.filter((m) => m.below);
  const belowExempt = below.filter((m) => m.disabled);          // WCAG-exempt: inactive controls
  // A gradient/image background cannot be resolved from background-color, so those
  // elements are counted separately instead of being reported as failures. The
  // "Sign In" button is the case that forced this: it is white on a blue gradient,
  // which computed styles cannot see, and the first corrected pass called it 1.12:1.
  const belowUnresolved = below.filter((m) => !m.disabled && (m.overImage || m.overCanvas));
  const belowLive = below.filter((m) => !m.disabled && !m.overImage && !m.overCanvas);  // resolvable
  // The ground histogram is built over EVERY measured pair, not over the failures.
  // MC-20's control used to tally `examples` + `below_all` -- i.e. only the rows that
  // already failed -- so a walk that broke while the theme's inks still happened to
  // land legibly on the one wrong ground (the dark theme is exactly that case) would
  // never fire it. Over all rows the control is a property of the walk, not of the
  // ratios, so it cannot be satisfied by a lucky palette.
  const groundHist = {};
  for (const m of measured) if (m.bg) groundHist[m.bg] = (groundHist[m.bg] || 0) + 1;
  return {
    theme: document.documentElement.getAttribute("data-theme") || "(none)",
    surface: root.getAttribute("data-surface") || "(none)",
    measured: measured.length,
    ground_histogram: groundHist,
    // rows whose own opaque ancestor was not the ground they reported -- the
    // contradiction MC-20 leaves behind, surfaced so the run can refuse
    ground_contradictions: groundContradictions,
    ground_contradiction_sample: contradictionSample,
    below: below.length,
    below_live: belowLive.length,
    below_disabled_exempt: belowExempt.length,
    below_over_image_unresolved: belowUnresolved.length,
    unresolved_examples: belowUnresolved.slice(0, 5),
    skipped,
    bands,
    band_log: bandLog,
    unrevealed_sample: unrevealedSample,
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
       worst_frame: true,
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
      const auth = await ensureSignedIn(page, route, CREDS[role]);
      if (auth === "still-signed-out") {
        // The route never rendered. Counting its elements would be counting a
        // page nobody asked for, so the row is recorded as skipped and the
        // totals exclude it.
        results.auth_losses = (results.auth_losses || 0) + 1;
        results.pages.push({ route, skipped: "auth-lost", auth });
        console.log(`  ${route.padEnd(24)} SKIPPED — the session was gone and re-authentication did not restore it`);
        await page.close().catch(() => {});
        continue;
      }
      if (auth === "recovered") {
        results.auth_recoveries = (results.auth_recoveries || 0) + 1;
        console.log(`  ${route.padEnd(24)} session had lapsed; re-authenticated before measuring`);
      }
      // No pre-scroll: MEASURE walks the document band by band and measures
      // each screen while it is on screen (see the band walk in MEASURE).
      await page.evaluate((ms) => { globalThis.__BAND_SETTLE = ms; }, BAND_SETTLE);
      const data = await page.evaluate(MEASURE);
      // Full-page screenshot with the SAME viewport the rects were measured in, so
      // offline sampling can map a rect to the pixels that were painted there.
      // A full-page capture resizes the viewport to the whole document, which is
      // the one moment every section is in view at once and every reveal fires --
      // so the FIRST capture is thrown away and the second records the page as a
      // reader who scrolled it would see it. Without this the screenshots showed
      // empty bands wherever a section had faded back out (F-117's evidence).
      await page.screenshot({ fullPage: true, type: "jpeg", quality: 60 });
      await sleep(700);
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
  // not a palette, it is a broken walk. Measured over every pair, per page.
  const grounds = new Map();
  for (const p of results.pages) {
    for (const [g, n] of Object.entries(p.ground_histogram || {})) {
      grounds.set(g, (grounds.get(g) || 0) + n);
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
  // One page can break while the platform as a whole looks varied, so the check runs
  // per page as well as in aggregate.
  const flatPages = results.pages.filter(
    (p) => (p.measured || 0) > 40 && Object.keys(p.ground_histogram || {}).length === 1
  );
  // Flat is only suspicious with a contradiction behind it. /terms -- a legal page
  // that really is one white sheet end to end -- tripped the earlier form of this
  // check and stopped a 97-route run from producing any figure at all, on a page
  // with nothing wrong with it.
  const contradicted = results.pages.filter((p) => (p.ground_contradictions || 0) > 0);
  if (contradicted.length || (tot > 40 && grounds.size === 1)) {
    const who = contradicted.length
      ? `${contradicted.map((p) => p.route).join(", ")} — ${contradicted[0].ground_contradictions} of that page's elements sit on an opaque ancestor of their own yet resolve to the page ground`
      : `${tot} text elements measured and every one of them resolved to the same ground (${[...grounds.keys()][0]})`;
    console.error(`\nREFUSING TO REPORT: ${who}. That is the signature of the ancestor composite ` +
      `returning early at body (MC-20) -- a run in this state is not measuring what ink sits on.`);
    for (const p of contradicted.slice(0, 2)) {
      for (const s of (p.ground_contradiction_sample || []).slice(0, 4)) {
        console.error(`  ${p.route}  "${s.text}"  resolved=${s.resolved} page_ground=${s.page_ground}`);
        console.error(`    ${s.descendants_of_note.join(" > ")}`);
      }
    }
    process.exitCode = 2;
  } else if (flatPages.length) {
    console.log(`  flat, not suspicious: ${flatPages.map((p) => `${p.route} (${p.measured} elements, all on ${Object.keys(p.ground_histogram)[0]})`).join(", ")}`);
  }
  const anim = results.pages.reduce((n, p) => n + (p.skipped?.animating || 0), 0);
  const unrev = results.pages.reduce((n, p) => n + (p.skipped?.unrevealed || 0), 0);
  console.log(`\nwrote ${outPath} — ${results.pages.length} pages, ${tot} text elements measured`);
  console.log(`  below floor: ${bad} live + ${exm} disabled-exempt = ${bad + exm}`);
  const gtxt = results.pages.reduce((n, p) => n + (p.skipped?.gradientText || 0), 0);
  console.log(`  unresolved by this method: ${img} (image/canvas behind the text) + ${gtxt} (ink painted by a background-clip gradient)`);
  console.log(`  settled on screen: ${anim} elements were caught mid-reveal and waited for (measured, not skipped)`);
  if (unrev) {
    // A skip is not a pass. This counter says content stayed invisible while it
    // was scrolled to, which is a reachability defect, not a contrast one.
    console.log(`  NEVER APPEARED: ${unrev} elements were in view, settled, and still invisible — see unrevealed_sample per page`);
  }
  await browser.close();
}

main().catch((e) => { console.error("FATAL", e); process.exit(1); });
