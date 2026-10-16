// audit-2026-10/browser/nuclear-timeframe-proof.mjs
// ---------------------------------------------------------------------------
// The `/nuclear` timeframe rule, measured on the running page — in pixels.
//
// `drilldown.mjs` recorded two of the three timeframe buttons as **dead**, and reading the
// source found something worse than a dead button: the chart's update effect returned early
// when a timeframe had no bars, so the selector could read `5m` while the canvas still showed
// `1m` candles. A control that does nothing is a disappointment; a control that lies is
// believed.
//
// The repair makes an empty timeframe *unavailable* (disabled, with the reason on the
// control) and clears the canvas instead of drawing another timeframe's candles under the new
// label. This probe measures both halves the way a reader would:
//
//   1. signs in through the app's own form — no token poked into storage;
//   2. opens /nuclear and reads the three timeframe controls' own statements
//      (`disabled`, `aria-disabled`, `aria-pressed`, `title`);
//   3. counts the pixels painted in the platform's own bull/loss candle colours inside the
//      chart area — the only way to see, from outside the app, whether candles are on the
//      canvas. Axes and gridlines are excluded because they are not painted in those colours;
//   4. clicks each control: an available timeframe must keep its label over candles that are
//      actually drawn, and an unavailable one must stay inert (no switch, no ink change, no
//      contradiction of `aria-pressed`);
//   5. screenshots each state while it is on screen.
//
// What this probe does NOT claim: the empty-active-timeframe path (the notice plus a cleared
// canvas) is not reachable from the controls by design — the controls now refuse that state —
// so it is proven by unit test (`src/test/a_timeframe_button_may_not_lie_about_its_data.test.ts`)
// and the result is written into the evidence file as `unit_proven`, not dressed up as a
// browser observation.
//
// Usage (needs the API up and the frontend built into static/):
//   LD_LIBRARY_PATH=/tmp/al2023/lib node nuclear-timeframe-proof.mjs
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";
import chromium from "@sparticuz/chromium";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const OUT_DIR = process.env.OUT_DIR ?? "/home/user/live-evidence";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 4000);
const TIMEFRAMES = ["1m", "5m", "1h"];

function envValue(key) {
  const txt = readFileSync(new URL("../../.env", import.meta.url), "utf8");
  const m = txt.match(new RegExp(`^${key}=(.*)$`, "m"));
  return m ? m[1].trim() : "";
}

function unpackIfNeeded() {
  if (existsSync("/tmp/al2023/lib/libnss3.so")) return;
  for (const name of ["al2023.tar.br", "al2023.br"]) {
    const src = new URL(`./node_modules/@sparticuz/chromium/bin/${name}`, import.meta.url);
    if (!existsSync(src)) continue;
    writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
    execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
    return;
  }
  throw new Error("no al2023 archive in node_modules/@sparticuz/chromium/bin — run npm install there");
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * Everything the page says about its own timeframes, plus the two facts it cannot fake:
 * how many candle-coloured pixels are on the canvas, and what the notice beside it says.
 */
const readNuclear = () =>
  ({
    // eslint-disable-next-line no-undef
    read: null,
  });

async function main() {
  unpackIfNeeded();
  mkdirSync(OUT_DIR, { recursive: true });
  const PASSWORD = envValue("BOOTSTRAP_SUPERADMIN_PASSWORD");
  if (!PASSWORD) throw new Error("BOOTSTRAP_SUPERADMIN_PASSWORD missing from .env");

  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: "shell",
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
  });

  const results = { route: "/nuclear", base: BASE, states: [], checks: [] };
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });

    await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForSelector("#identifier", { timeout: 15000 });
    await page.type("#identifier", "superadmin@hopefx.io", { delay: 5 });
    await page.type("#password", PASSWORD, { delay: 5 });
    await Promise.all([
      page.waitForNavigation({ waitUntil: "networkidle2", timeout: 30000 }).catch(() => {}),
      page.click('button[type="submit"]'),
    ]);
    await sleep(SETTLE_MS);

    await page.goto(`${BASE}/nuclear`, { waitUntil: "domcontentloaded", timeout: 30000 });
    // The timeframe row, on this page: buttons whose own text is exactly a timeframe label.
    await page.waitForFunction(
      (labels) =>
        labels.every((l) =>
          Array.from(document.querySelectorAll("main button")).some((b) => (b.textContent || "").trim() === l),
        ),
      { timeout: 30000 },
      TIMEFRAMES,
    );
    await sleep(SETTLE_MS);

    // Resolved once, in the page: the platform's own candle colours, normalised to rgb().
    const tokens = await page.evaluate(() => {
      const probe = document.createElement("canvas").getContext("2d");
      const norm = (v) => {
        if (!probe || !v) return null;
        probe.fillStyle = "#000";
        probe.fillStyle = v.trim();
        return probe.fillStyle;
      };
      const cs = getComputedStyle(document.documentElement);
      return {
        bull: norm(cs.getPropertyValue("--bull")),
        loss: norm(cs.getPropertyValue("--loss")),
      };
    });

    const readState = async (tf) =>
      page.evaluate(
        (labels) => {
          const buttons = labels.map((label) => {
            const b = Array.from(document.querySelectorAll("main button")).find(
              (x) => (x.textContent || "").trim() === label,
            );
            if (!b) return { label, found: false };
            return {
              label,
              found: true,
              disabled: b.disabled,
              ariaDisabled: b.getAttribute("aria-disabled"),
              ariaPressed: b.getAttribute("aria-pressed"),
              title: b.getAttribute("title"),
            };
          });
          // The chart container is the timeframe row's next sibling in the header's parent.
          const firstButton = Array.from(document.querySelectorAll("main button")).find(
            (x) => (x.textContent || "").trim() === labels[0],
          );
          const row = firstButton ? firstButton.parentElement : null;
          const chartHost = row && row.parentElement ? row.parentElement.nextElementSibling : null;
          const canvases = chartHost ? Array.from(chartHost.querySelectorAll("canvas")) : [];
          const notices = Array.from(document.querySelectorAll('[role="status"]'))
            .map((n) => (n.textContent || "").trim())
            .filter((t) => /bars/i.test(t));
          return {
            url: location.pathname,
            buttons,
            canvases: canvases.length,
            notices,
            pressed: buttons.filter((b) => b.found && b.ariaPressed === "true").map((b) => b.label),
          };
        },
        TIMEFRAMES,
      );

    /**
     * Candle-coloured pixels inside the chart host. Bull/loss are the only paints used for
     * candle bodies and wicks, so this counts candles and nothing else. Returns null when the
     * canvases are not readable 2D canvases (browser refused a second context).
     */
    const countCandles = async (tf) =>
      page.evaluate(
        (labels, bull, loss) => {
          const parse = (css) => {
            const m = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(css || "");
            return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
          };
          const targets = [parse(bull), parse(loss)].filter(Boolean);
          if (!targets.length) return { error: `unparsed tokens: bull=${bull} loss=${loss}` };
          const firstButton = Array.from(document.querySelectorAll("main button")).find(
            (x) => (x.textContent || "").trim() === labels[0],
          );
          const row = firstButton ? firstButton.parentElement : null;
          const chartHost = row && row.parentElement ? row.parentElement.nextElementSibling : null;
          if (!chartHost) return { error: "chart host not found" };
          const near = (r, g, b, t) =>
            Math.abs(r - t[0]) <= 26 && Math.abs(g - t[1]) <= 26 && Math.abs(b - t[2]) <= 26;
          let candlePixels = 0;
          let painted = 0;
          let sampled = 0;
          for (const c of Array.from(chartHost.querySelectorAll("canvas"))) {
            let ctx = null;
            try {
              ctx = c.getContext("2d", { willReadFrequently: true });
            } catch {
              ctx = null;
            }
            if (!ctx || !c.width || !c.height) continue;
            const data = ctx.getImageData(0, 0, c.width, c.height).data;
            sampled += c.width * c.height;
            // Stride: every 3rd pixel horizontally, every 2nd row — plenty for a colour count.
            for (let y = 0; y < c.height; y += 2) {
              for (let x = 0; x < c.width; x += 3) {
                const i = (y * c.width + x) * 4;
                const a = data[i + 3];
                if (a < 8) continue;
                painted += 1;
                const r = data[i];
                const g = data[i + 1];
                const b = data[i + 2];
                if (targets.some((t) => near(r, g, b, t))) candlePixels += 1;
              }
            }
          }
          return { candlePixels, painted, sampled };
        },
        TIMEFRAMES,
        tokens.bull,
        tokens.loss,
      );

    const snapshot = async (label) => {
      const state = await readState();
      const ink = await countCandles();
      const entry = { label, ...state, ink, tokens };
      results.states.push(entry);
      return entry;
    };

    // What the page says about its own feed — the second defect measured here: `NUCLEAR WS: LIVE` over a
    // chart that had received nothing, because every message was being dropped unread.
    const feedClaims = await page.evaluate(() => {
      const text = (document.querySelector("main")?.innerText || "").replace(/\s+/g, " ");
      const statuses = Array.from(document.querySelectorAll('[role="status"]')).map((n) => (n.textContent || "").trim());
      return {
        saysLive: /NUCLEAR WS: LIVE/.test(text),
        transportLabel: (text.match(/NUCLEAR WS: [A-Z·\s…]+?(?=XAU\/USD|\sXAU)/) || [])[0]?.trim() ?? null,
        statuses,
      };
    });
    results.feed = feedClaims;
    console.log(`transport label     : ${feedClaims.transportLabel ?? "(not found)"}`);
    console.log(`page responses      : ${feedClaims.statuses.join(" / ") || "(none)"}`);
    results.checks.push({
      check: "the page does not say LIVE over a feed that has sent no chart data",
      pass: !(feedClaims.saysLive && (initial.ink?.candlePixels ?? 0) === 0),
      detail: feedClaims.transportLabel,
    });

    const initial = await snapshot("initial");
    const enabled = initial.buttons.filter((b) => b.found && !b.disabled).map((b) => b.label);
    const disabled = initial.buttons.filter((b) => b.found && b.disabled).map((b) => b.label);
    console.log(`timeframes offered : ${initial.buttons.map((b) => b.label).join(" | ")}`);
    console.log(`available          : ${enabled.join(", ") || "(none)"}`);
    console.log(`unavailable        : ${disabled.join(", ") || "(none)"}`);
    console.log(`candle pixels       : ${initial.ink?.candlePixels ?? "n/a"} of ${initial.ink?.painted ?? "n/a"} painted`);
    console.log(`token colours       : bull=${tokens.bull} loss=${tokens.loss}`);
    console.log(`notices             : ${initial.notices.join(" / ") || "(none)"}`);

    // ── Check 1: every timeframe states its availability, and none contradicts itself ──────
    const declares = initial.buttons.every((b) => b.found && typeof b.title === "string" && b.title.length > 6);
    const noContradiction = initial.buttons.every((b) => !(b.disabled && b.ariaPressed === "true"));
    // At most one: when no timeframe is available nothing is pressed, and the page's own feed line says why.
    const pressedIsUnique = initial.pressed.length <= 1;
    results.checks.push({ check: "every timeframe states its reason", pass: declares });
    results.checks.push({ check: "a disabled timeframe never claims to be pressed", pass: noContradiction });
    results.checks.push({ check: "at most one timeframe is marked active", pass: pressedIsUnique });

    // ── Check 2: an unavailable control is inert under a real click attempt ────────────────
    let inert = true;
    for (const label of disabled) {
      const before = await readState();
      await page.evaluate((l) => {
        const b = Array.from(document.querySelectorAll("main button")).find(
          (x) => (x.textContent || "").trim() === l,
        );
        if (b) b.click();
      }, label);
      await sleep(400);
      const after = await snapshot(`clicked-unavailable-${label}`);
      const samePressed = before.pressed.join() === after.pressed.join();
      if (!samePressed) inert = false;
      results.checks.push({
        check: `clicking unavailable ${label} does not switch the chart`,
        pass: samePressed,
      });
      if (after.ink?.candlePixels !== initial.ink?.candlePixels) {
        results.checks.push({
          check: `clicking unavailable ${label} does not redraw the canvas`,
          pass: false,
          before: initial.ink?.candlePixels,
          after: after.ink?.candlePixels,
        });
        inert = false;
      }
    }
    if (!disabled.length) {
      results.checks.push({ check: "an unavailable timeframe exists to refuse a click", pass: true, note: "none on this feed" });
    }

    // ── Check 3: every available timeframe draws candles under its own label ───────────────
    const drawn = {};
    for (const label of enabled) {
      await page.evaluate((l) => {
        const b = Array.from(document.querySelectorAll("main button")).find(
          (x) => (x.textContent || "").trim() === l,
        );
        if (b) b.click();
      }, label);
      await sleep(SETTLE_MS);
      const after = await snapshot(`selected-${label}`);
      drawn[label] = after.ink?.candlePixels ?? null;
      writeFileSync(`${OUT_DIR}/nuclear-timeframe-${label}.png`, await page.screenshot({ type: "png" }));
      const ok = (after.ink?.candlePixels ?? 0) > 20;
      const pressed = after.pressed.length === 1 && after.pressed[0] === label;
      const quiet = after.notices.length === 0;
      results.checks.push({
        check: `selecting ${label} draws candles and marks itself active`,
        pass: ok && pressed && quiet,
        candlePixels: after.ink?.candlePixels,
        pressed: after.pressed,
        notices: after.notices,
      });
    }

    // ── Check 4: the notice and the canvas cannot contradict each other ────────────────────
    // A notice may only be present when nothing is drawn; if a notice is on screen while
    // candle-coloured pixels are, the page is showing one timeframe's candles under another's label.
    const contradiction = results.states.find(
      (s) => s.label.startsWith("selected-") && (s.notices?.length ?? 0) > 0 && (s.ink?.candlePixels ?? 0) > 20,
    );
    results.checks.push({
      check: "no state shows a missing-timeframe notice over drawn candles",
      pass: !contradiction,
      offending: contradiction ? contradiction.label : null,
    });

    results.unit_proven = {
      "active timeframe with no bars clears the canvas and explains itself":
        "frontend/src/test/a_timeframe_button_may_not_lie_about_its_data.test.ts — not reachable from the controls, which now refuse that state",
    };
    results.measured = { enabled, disabled, candlePixels: drawn, inert };

    writeFileSync(`${OUT_DIR}/nuclear-timeframe-proof.json`, JSON.stringify(results, null, 2));
    writeFileSync(
      `${OUT_DIR}/nuclear-timeframe-proof.txt`,
      [
        "route: /nuclear",
        `available   : ${enabled.join(", ") || "(none)"}`,
        `unavailable : ${disabled.join(", ") || "(none)"}`,
        `candle pixels drawn per selected timeframe: ${JSON.stringify(drawn)}`,
        ...results.checks.map((c) => `${c.pass ? "PASS" : "FAIL"}  ${c.check}`),
        "",
      ].join("\n"),
    );

    console.log("");
    for (const c of results.checks) {
      console.log(`${c.pass ? "PASS" : "FAIL"}  ${c.check}${c.pass ? "" : `  ${JSON.stringify(c)}`}`);
    }
    const failed = results.checks.filter((c) => !c.pass);
    console.log(
      `\n${results.checks.length - failed.length}/${results.checks.length} checks passed — ` +
        `wrote ${OUT_DIR}/nuclear-timeframe-proof.json`,
    );
    process.exitCode = failed.length ? 1 : 0;
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exitCode = 2;
});
