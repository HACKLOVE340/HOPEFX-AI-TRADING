// audit-2026-10/browser/prototype-traverse.mjs
// ---------------------------------------------------------------------------
// WP-12 — turn "the prototype is written" into "the prototype was traversed".
//
// The repository rule is that a design-approval artefact is a *traversable*
// prototype, and the audit rule is that evidence which resolves is not evidence
// that runs. This probe loads the throwaway review surface from disk (file://,
// no server, no network), opens every one of its ten scenes, and records what
// actually rendered:
//
//   1. a page error or console error on load fails the run — a prototype that
//      throws on load is worth nothing to a reviewer;
//   2. every scene must render a non-empty main region, and the rendered text
//      must never contain `undefined`, `NaN` or `Invalid Date` — the three
//      shapes an unmeasured value takes when it leaks into the UI;
//   3. clicking a row's own "Open record" button must render exactly once. The
//      row carries the incident id and so does the button inside it, so the
//      click used to bubble into two handlers. That defect is invisible to
//      reading and obvious to traversal, which is the whole reason this file
//      exists (render() is counted by wrapping the page's own global, since a
//      top-level `function render` in a classic script *is* window.render);
//   4. the decision payload must report the scenes the reviewer opened, not a
//      constant: open 3 scenes, export, and the payload must say 3.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node prototype-traverse.mjs [out.json] [shotDir]
// ---------------------------------------------------------------------------
import { writeFileSync, mkdirSync } from "node:fs";
import path from "node:path";
import { repoRelative } from "./repo-path.mjs";
import puppeteer from "puppeteer-core";

const OUT = process.argv[2] ?? "/tmp/prototype-traverse.json";
const SHOTS = process.argv[3] ?? "/tmp/proto-shots";
const FILE = process.env.PROTOTYPE ??
  path.resolve(process.cwd(), "../../docs/audit/prototypes/WP-12-alert-to-incident/alert-to-incident.html");

const SCENES = [
  "list-measured", "list-loading", "list-empty", "list-unavailable", "list-denied",
  "incident", "incident-rule-gone", "incident-disagree", "incident-unknown", "incidents-of-rule",
];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const { default: chromium } = await import("@sparticuz/chromium");
mkdirSync(SHOTS, { recursive: true });

const browser = await puppeteer.launch({
  executablePath: await chromium.executablePath(),
  headless: "shell",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"],
});
const page = await browser.newPage();
const WINDOW = { width: 1920, height: 1080 };
await page.setViewport(WINDOW);
await page.goto("about:blank");
const windowInner = await page.evaluate(() => ({ w: window.innerWidth, h: window.innerHeight }));

const consoleErrors = [];
const pageErrors = [];
page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
page.on("pageerror", (e) => pageErrors.push(String(e && e.message ? e.message : e)));

// A file:// page must not reach the network. Any request that is not the file
// itself is a defect in a review surface that claims to be self-contained.
const offFile = [];
page.on("request", (r) => { if (!r.url().startsWith("file://")) offFile.push(r.url()); });

const out = {
  prototype: repoRelative(FILE), at: new Date().toISOString(),
  requested_window: `${WINDOW.width}x${WINDOW.height}`,
  actual_window: `${windowInner.w}x${windowInner.h}`,
  stage_room_for: { desktop_1440: windowInner.w - 340 >= 1440 },
  loaded: false, console_errors: consoleErrors, page_errors: pageErrors,
  off_file_requests: offFile, scenes: [], double_fire: null, export: null,
  role_trader: null, densities: [], viewports: [],
};

try {
  await page.goto("file://" + FILE, { waitUntil: "load", timeout: 30000 });
  await sleep(300);
  out.loaded = true;

  // count renders by wrapping the page's global — see the header note
  await page.evaluate(() => {
    window.__renders = 0;
    const orig = window.render;
    window.render = function (...a) { window.__renders++; return orig.apply(this, a); };
  });

  const snapshot = async () => page.evaluate(() => {
    const main = document.getElementById("main");
    const t = main ? main.innerText : "";
    return {
      chars: t.length,
      nodes: main ? main.querySelectorAll("*").length : 0,
      tables: main ? main.querySelectorAll("table").length : 0,
      rows: main ? main.querySelectorAll("tbody tr").length : 0,
      links: main ? main.querySelectorAll('a[href]').length : 0,
      buttons: main ? main.querySelectorAll("button").length : 0,
      bad_token: (main ? main.innerHTML : "").match(/\b(undefined|NaN|Invalid Date)\b/)?.[0] ?? null,
      head: t.replace(/\s+/g, " ").trim().slice(0, 120),
    };
  });

  const openScene = async (scene) => {
    await page.evaluate((v) => {
      document.querySelector(`input[name="scene"][value="${v}"]`).click();
    }, scene);
    await sleep(160);
  };

  // ── 1. every scene renders ────────────────────────────────────────────────
  for (const scene of SCENES) {
    await openScene(scene);
    const snap = await snapshot();
    out.scenes.push({ scene, ...snap, ok: snap.chars > 40 && snap.nodes > 8 && !snap.bad_token });
    await page.screenshot({ path: path.join(SHOTS, `scene-${scene}.png`) });
  }

  // ── 2. the row click must render once, not twice ──────────────────────────
  await openScene("list-measured");
  const fire = await page.evaluate(async () => {
    const btn = document.querySelector('tr[data-incident] button[data-incident]');
    const row = document.querySelector("tr[data-incident]");
    if (!btn || !row) return { error: "no row or row button found" };
    const before = window.__renders;
    btn.click();
    const afterButton = window.__renders - before;
    // back to the list, then click the row body itself
    document.querySelector("main [data-nav], main button")?.click?.();
    return { afterButton, rowHadId: row.dataset.incident, buttonHadId: btn.dataset.incident };
  });
  // the row-body click is measured on a fresh page load so the first click cannot
  // contaminate the count
  await page.goto("file://" + FILE, { waitUntil: "load" });
  await sleep(200);
  await page.evaluate(() => {
    window.__renders = 0;
    const orig = window.render;
    window.render = function (...a) { window.__renders++; return orig.apply(this, a); };
  });
  const rowFire = await page.evaluate(() => {
    const row = document.querySelector("tr[data-incident]");
    const before = window.__renders;
    row.click();
    return window.__renders - before;
  });
  out.double_fire = { ...fire, rendersOnButtonClick: fire.afterButton, rendersOnRowClick: rowFire };

  // ── 3. the export reports what was opened, not a constant ────────────────
  await openScene("list-measured");
  await openScene("incident");
  await openScene("list-unavailable");
  const exported = await page.evaluate(async () => {
    document.getElementById("comments")?.focus?.();
    document.querySelector('[data-verdict="revise"]').click();
    document.getElementById("export").click();
    await new Promise((r) => setTimeout(r, 200));
    const ta = document.getElementById("verdictJSON");
    return ta ? ta.value : null;
  });
  let payload = null;
  try { payload = JSON.parse(exported); } catch { /* recorded as null */ }
  out.export = {
    had_textarea: exported !== null,
    parsed: payload !== null,
    scenes_opened: payload?.scenes_opened ?? null,
    scenes_not_opened_count: payload?.scenes_not_opened?.length ?? null,
    verdict: payload?.verdict ?? null,
    has_viewport_density_role:
      Boolean(payload?.viewport) && Boolean(payload?.density) && Boolean(payload?.role_reviewed_as),
  };

  // ── 4. the trader role must be refused, not shown an empty table ──────────
  await openScene("list-measured");
  await page.evaluate(() => document.querySelector('input[name="role"][value="trader"]').click());
  await sleep(160);
  await openScene("list-measured");
  const trader = await snapshot();
  // The wording is the surface's own ("You do not have access to this surface"), plus the
  // wording of the F-50 state it must not be confused with, so the check cannot pass by
  // matching a generic string in a table header.
  const refusalText = await page.evaluate(() => document.getElementById("main").innerText);
  out.role_trader = {
    ...trader,
    mentions_refusal: /do not have access|403|not entitled|permission/i.test(refusalText),
    shows_measured_zero: /measured\s*·\s*0|0 incidents in scope/i.test(refusalText),
  };
  await page.screenshot({ path: path.join(SHOTS, "role-trader.png") });
  await page.evaluate(() => document.querySelector('input[name="role"][value="superadmin"]').click());

  // ── 5. density and viewport controls change the rendered surface ──────────
  await openScene("list-measured");
  for (const d of ["ultra", "promax", "comfortable"]) {
    await page.evaluate((v) => document.querySelector(`input[name="density"][value="${v}"]`).click(), d);
    await sleep(120);
    const h = await page.evaluate(() => {
      const tr = document.querySelector("main tbody tr");
      return tr ? Math.round(tr.getBoundingClientRect().height) : null;
    });
    out.densities.push({ density: d, row_px: h });
  }
  for (const vp of ["375", "768", "1440"]) {
    await page.evaluate((v) => document.querySelector(`input[name="vp"][value="${v}"]`).click(), vp);
    await sleep(150);
    const stage = await page.evaluate(() => {
      // `syncStage` is the prototype's own reporter: the harness asks the page rather
      // than re-deriving the width, so a broken reporter is visible as a failure.
      const r = typeof syncStage === "function" ? syncStage() : null;
      return {
        ...r,
        note: document.getElementById("stageNote").innerText,
        note_warns: document.getElementById("stageNote").classList.contains("warn"),
      };
    });
    const m = await page.evaluate(() => {
      const main = document.getElementById("main");
      const table = main.querySelector("table");
      const limit = main.getBoundingClientRect();
      const over = [];
      for (const el of main.querySelectorAll("*")) {
        const r = el.getBoundingClientRect();
        if (!r.width) continue;
        const past = Math.round(r.right - limit.right);
        if (past > 1) {
          over.push({
            tag: el.tagName, cls: String(el.className).slice(0, 44),
            past_right_edge: past, width: Math.round(r.width),
            text: (el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 40),
          });
        }
      }
      over.sort((a, b) => b.past_right_edge - a.past_right_edge);
      // The secondary columns and whether the narrow-viewport rule is still doing
      // its job. Without this, deleting that rule was invisible: the table keeps
      // `table-layout:fixed` and the cells keep `overflow:hidden`, so the columns
      // are merely squeezed and clipped — nothing scrolls, nothing leaks a token,
      // and the reader who "just deleted a media query" sees a green run. Measured
      // because the deliberate-defect round found exactly that survivor.
      const colVisible = (sel) => {
        const el = document.querySelector(sel);
        if (!el) return null;
        return getComputedStyle(el).display !== "none";
      };
      return {
        main_width: Math.round(limit.width),
        table_width: table ? Math.round(table.getBoundingClientRect().width) : null,
        scrolls: main.scrollWidth > main.clientWidth + 1,
        scroll_by: main.scrollWidth - main.clientWidth,
        overflowing: over.slice(0, 6),
        // NB: measured against the *browser* viewport, which the stage simulation
        // does not change — so inside a stage these report the wide-viewport
        // answer whatever the stage's simulated width says. The real test is
        // `out.real_viewports` below, which resizes the actual window.
        secondary_columns_at_browser_viewport: {
          rule: colVisible("main .col-rule"),
          when: colVisible("main .col-when"),
        },
      };
    });
    out.viewports.push({ viewport: vp, stage, ...m });
    await page.screenshot({ path: path.join(SHOTS, `vp-${vp}.png`) });
  }

  // ── 5b. the responsive rules, at the widths they are written for ──────────
  // The stage loop above simulates a narrow *product* inside a 1920px browser, so
  // `@media (max-width: 560px)` cannot fire there: measured, the secondary columns
  // are visible at every stage width. The rule is real, so it is measured where it
  // actually applies — by resizing the window. Without this pass, deleting the
  // rule was invisible to the harness: the cells keep their own overflow clipping,
  // so nothing scrolls and no token leaks, and the run stayed green.
  const columnState = () => page.evaluate(() => {
    const el = document.querySelector("main .col-rule");
    const when = document.querySelector("main .col-when");
    return {
      rule_present: !!el,
      rule_display: el ? getComputedStyle(el).display : null,
      when_display: when ? getComputedStyle(when).display : null,
      main_width: Math.round(document.getElementById("main").getBoundingClientRect().width),
      document_scrolls: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
    };
  });
  out.real_viewports = {};
  for (const [label, size] of [["narrow", { width: 375, height: 900 }], ["wide", { width: 1600, height: 1000 }]]) {
    await page.setViewport(size);
    await sleep(250);
    out.real_viewports[label] = { viewport: size.width, ...(await columnState()) };
  }
  await page.setViewport({ width: 1920, height: 1080 });
  await sleep(200);
  // ── 6. the review chrome must not sit on the product it reviews ───────────
  const geometry = () => page.evaluate(() => {
    const box = (el) => { const b = el.getBoundingClientRect(); return { x: Math.round(b.x), right: Math.round(b.right), w: Math.round(b.width) }; };
    const shell = box(document.querySelector(".shell"));
    const who = document.getElementById("who");
    const toggle = document.getElementById("revToggle");
    const td = getComputedStyle(toggle).display;
    const panel = document.getElementById("review");
    return {
      shell,
      who: who ? box(who) : null,
      who_inside_frame: who ? box(who).right <= shell.right : null,
      toggle_display: td,
      toggle: box(toggle),
      toggle_over_frame: td !== "none" && box(toggle).right > shell.x && box(toggle).x < shell.right,
      panel_display: getComputedStyle(panel).display,
    };
  });
  const chromeOpen = await geometry();
  await page.evaluate(() => document.getElementById("revCollapse").click());
  await sleep(250);
  const chromeCollapsed = await geometry();
  await page.evaluate(() => document.getElementById("revToggle").click());
  await sleep(250);
  out.chrome = { panel_open: chromeOpen, panel_collapsed: chromeCollapsed };

  // ── 7. the width readout must both warn and clear ─────────────────────────
  await page.setViewport({ width: 1200, height: 1000 });
  await sleep(250);
  const narrowed = await page.evaluate(() => {
    const r = syncStage();
    return { ...r, note_warns: document.getElementById("stageNote").classList.contains("warn") };
  });
  await page.setViewport(WINDOW);
  await sleep(250);
  const restored = await page.evaluate(() => {
    const r = syncStage();
    return { ...r, note_warns: document.getElementById("stageNote").classList.contains("warn") };
  });
  out.stage_readout = { narrowed, restored };
} catch (e) {
  out.fatal = String(e && e.stack ? e.stack : e);
} finally {
  await browser.close();
}

// ── the verdict ─────────────────────────────────────────────────────────────
// A harness that can only print is not a control. Each check below names the
// property it holds, so the injected-defect run fails with a reason rather than a
// number the reader has to interpret.
const failures = [];
let checksRun = 0;   // the artefact reports its own denominator rather than the prose
const failureNames = [];
const check = (name, ok, detail) => {
  checksRun++;
  if (!ok) {
    failures.push(`${name}${detail ? ` (${detail})` : ""}`);
    // The name alone as well as the text: the deliberate-defect round has to name
    // the check that must go red, and "it failed somehow" is not evidence. Same
    // shape as wp10-traverse.mjs, so both rounds report the same way.
    failureNames.push(name);
  }
};

check("prototype loads", out.loaded === true);
check("no page errors", out.page_errors.length === 0, out.page_errors[0]);
check("no console errors", out.console_errors.length === 0, out.console_errors[0]);
check("no off-file requests", out.off_file_requests.length === 0, out.off_file_requests[0]);
check("every scene renders", out.scenes.length === SCENES.length,
  `${out.scenes.length}/${SCENES.length} scenes reached`);
check("no scene renders an unmeasured value", out.scenes.every((x) => !x.bad_token),
  out.scenes.filter((x) => x.bad_token).map((x) => `${x.scene}:${x.bad_token}`).join(","));
check("every scene has content", out.scenes.every((x) => x.ok),
  out.scenes.filter((x) => !x.ok).map((x) => x.scene).join(","));
check("a row button click renders once", out.double_fire?.rendersOnButtonClick === 1,
  `renders=${out.double_fire?.rendersOnButtonClick}`);
check("a row click renders once", out.double_fire?.rendersOnRowClick === 1,
  `renders=${out.double_fire?.rendersOnRowClick}`);
check("export parses", out.export?.parsed === true);
check("export reports the 3 scenes opened", out.export?.scenes_opened?.length === 3,
  `opened=${out.export?.scenes_opened?.length}`);
check("export names the 7 not opened", out.export?.scenes_not_opened_count === 7,
  `not_opened=${out.export?.scenes_not_opened_count}`);
check("export carries viewport, density and role", out.export?.has_viewport_density_role === true);
check("trader is refused by name", out.role_trader?.mentions_refusal === true);
check("trader is not shown a measured zero", out.role_trader?.shows_measured_zero === false);
check("ultra rows are 28px", out.densities.find((d) => d.density === "ultra")?.row_px === 28,
  `measured=${out.densities.find((d) => d.density === "ultra")?.row_px}`);
check("promax rows are 40px", out.densities.find((d) => d.density === "promax")?.row_px === 40,
  `measured=${out.densities.find((d) => d.density === "promax")?.row_px}`);
check("comfortable rows are 52px", out.densities.find((d) => d.density === "comfortable")?.row_px === 52,
  `measured=${out.densities.find((d) => d.density === "comfortable")?.row_px}`);
check("window accepted the requested size", out.actual_window === out.requested_window,
  `requested ${out.requested_window}, got ${out.actual_window}`);
check("stage has room for the desktop frame", out.stage_room_for.desktop_1440 === true,
  `${out.actual_window} minus the 340px review layer`);
check("each frame renders at its declared width",
  out.viewports.every((v) => v.stage && v.stage.stage === Number(v.viewport) && !v.stage.narrowed),
  out.viewports.map((v) => `${v.viewport}->${v.stage?.stage}`).join(","));
check("a narrow window makes the stage readout warn", out.stage_readout?.narrowed?.note_warns === true,
  `warns=${out.stage_readout?.narrowed?.note_warns}`);
check("a wide window clears the stage readout", out.stage_readout?.restored?.note_warns === false,
  `warns=${out.stage_readout?.restored?.note_warns}`);
check("the identity chip stays inside the product frame",
  out.chrome?.panel_open?.who_inside_frame === true,
  out.chrome?.panel_open?.who ? `who right=${out.chrome.panel_open.who.right} frame right=${out.chrome.panel_open.shell.right}` : "no #who");
check("the review opener is hidden while the panel is open",
  out.chrome?.panel_open?.toggle_display === "none" && out.chrome?.panel_open?.toggle_over_frame === false,
  `display=${out.chrome?.panel_open?.toggle_display} over_frame=${out.chrome?.panel_open?.toggle_over_frame}`);
check("the review opener is reachable once the panel is collapsed",
  out.chrome?.panel_collapsed?.toggle_display !== "none"
  && out.chrome?.panel_collapsed?.toggle_over_frame === false
  && out.chrome?.panel_collapsed?.panel_display === "none",
  `display=${out.chrome?.panel_collapsed?.toggle_display} over_frame=${out.chrome?.panel_collapsed?.toggle_over_frame} panel=${out.chrome?.panel_collapsed?.panel_display}`);
check("no viewport scrolls horizontally", out.viewports.every((v) => !v.scrolls),
  out.viewports.filter((v) => v.scrolls).map((v) => `${v.viewport}+${v.scroll_by}px`).join(","));
check("all three viewports measured", out.viewports.length === 3, `measured=${out.viewports.length}`);
const narrow = out.real_viewports?.narrow;
const wide = out.real_viewports?.wide;
check("the narrow viewport hides the secondary columns",
  !!(narrow?.rule_present && narrow.rule_display === "none" && narrow.when_display === "none"),
  JSON.stringify(narrow));
check("the wide viewport shows them again",
  !!(wide?.rule_present && wide.rule_display !== "none" && wide.when_display !== "none"),
  JSON.stringify(wide));
out.checks_run = checksRun;
out.failures = failures;
out.verdict = failures.length === 0 ? "PASS" : "FAIL";

const scenesOk = out.scenes.filter((s) => s.ok).length;
const bad = out.scenes.filter((s) => s.bad_token).map((s) => `${s.scene}:${s.bad_token}`);
console.log(`loaded=${out.loaded} scenes_ok=${scenesOk}/${out.scenes.length}`);
console.log(`page_errors=${out.page_errors.length} console_errors=${out.console_errors.length} off_file_requests=${out.off_file_requests.length}`);
if (bad.length) console.log(`unmeasured-value leaks: ${bad.join(", ")}`);
console.log(`row click renders: button=${out.double_fire?.rendersOnButtonClick} row=${out.double_fire?.rendersOnRowClick} (1 each is correct)`);
console.log(`export: textarea=${out.export?.had_textarea} parsed=${out.export?.parsed} opened=${out.export?.scenes_opened?.length} not_opened=${out.export?.scenes_not_opened_count}`);
console.log(`trader role: refusal_named=${out.role_trader?.mentions_refusal} shows_measured_zero=${out.role_trader?.shows_measured_zero} head="${out.role_trader?.head}"`);
console.log(`densities: ${out.densities.map((d) => `${d.density}=${d.row_px}px`).join(" ")}`);
console.log(`window: requested ${out.requested_window} got ${out.actual_window}`);
console.log(`chrome: opener display open=${out.chrome?.panel_open?.toggle_display} collapsed=${out.chrome?.panel_collapsed?.toggle_display}` +
  ` over_frame=${out.chrome?.panel_open?.toggle_over_frame}/${out.chrome?.panel_collapsed?.toggle_over_frame}` +
  ` who_inside_frame=${out.chrome?.panel_open?.who_inside_frame}`);
for (const v of out.viewports) {
  console.log(`viewport ${v.viewport}: stage=${v.stage?.stage} main=${v.main_width} table=${v.table_width}` +
    (v.scrolls ? ` H-SCROLLS by ${v.scroll_by}px -> ${v.overflowing.map((o) => `${o.tag}.${o.cls} +${o.past_right_edge}`).join(" | ")}` : ""));
}
if (out.fatal) console.log(`FATAL: ${out.fatal}`);
out.failure_names = failureNames;
writeFileSync(OUT, JSON.stringify(out, null, 2));
console.log(`wrote ${OUT}`);
console.log(`checks_run=${checksRun} failures=${failures.length}`);
console.log(`VERDICT: ${out.verdict}` + (failures.length ? `\n  ` + failures.join(`\n  `) : ""));
process.exitCode = failures.length ? 1 : 0;
