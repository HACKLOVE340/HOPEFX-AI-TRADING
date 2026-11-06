// audit-2026-10/browser/wp10-traverse.mjs
// ---------------------------------------------------------------------------
// WP-10 — turn "the review surface is written" into "the review surface was
// traversed", with the checks that matter to *this* flow.
//
// The sibling harness (`prototype-traverse.mjs`) does this for WP-12's alert →
// incident flow and its checks are WP-12's: incidents, rule-gone, densities at
// three tiers. This file is the same idea for saved views, and the reason it is
// a second file rather than a parameter is that the properties differ. What is
// checked here, and why each one can fail:
//
//   1. **It loads from disk with no network and no errors.** A review surface
//      that throws on load, or reaches for a CDN, is not self-contained.
//   2. **Every scene renders content and no unmeasured value leaks** —
//      `undefined`, `NaN`, `Invalid Date` in the DOM.
//   3. **The counts match the scope** (the rule research C05 is actually about):
//      in the filtered and view-applied scenes, the number of rendered rows
//      equals the count in the counts line, equals the response's own `count`,
//      and `count <= total <= total_unfiltered`. Read from the page's rendered
//      DOM and its own state, not from a fixture the harness re-derives.
//   4. **Empty is not absent.** The 0-match scene must say 0 match AND name the
//      account total; it must not say the account has no orders.
//   5. **Unavailable is not zero.** The unavailable scene must not print a
//      numeric count at all.
//   6. **An explicit filter beats a saved view**, and the difference is visible
//      — in the rows, not only in the caption.
//   7. **Escape closes the modal and returns focus to its opener** — the flow's
//      keyboard promise, which is invisible to reading and obvious to traversal.
//   8. **Density changes the rendered row height** at the platform's three tiers.
//   9. **The review chrome stays out of the product frame**, and collapsing it
//      keeps it reachable.
//  10. **The export reports the scenes the reviewer actually opened**, not a
//      constant, and carries viewport/density/role.
//
// The checks in §3, §6 and §10 are read back from the page's own state and DOM
// rather than re-derived here: a harness that recomputes the expectation can
// pass while the page disagrees with itself. `state` and `ordersResponse` are
// global *lexical* bindings of a classic script, reachable from `page.evaluate`
// but absent from `window` — reading `window.__state` yields undefined and the
// check then compares the DOM against the unfiltered response.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node wp10-traverse.mjs [out.json] [shotDir]
// ---------------------------------------------------------------------------
import { writeFileSync, mkdirSync } from "node:fs";
import path from "node:path";
import { repoRelative } from "./repo-path.mjs";
import puppeteer from "puppeteer-core";

const OUT = process.argv[2] ?? "/tmp/wp10-traverse.json";
const SHOTS = process.argv[3] ?? "/tmp/wp10-shots";
const FILE = process.env.PROTOTYPE ??
  path.resolve(process.cwd(), "../../docs/audit/prototypes/WP-10-saved-views/saved-views.html");

const SCENES = [
  "blotter-measured", "blotter-filtered", "blotter-empty", "blotter-loading",
  "blotter-unavailable", "blotter-view-applied", "save-view", "save-view-invalid",
  "views-list", "view-conflict", "view-not-yours", "column-config",
];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let chromium;
try {
  ({ default: chromium } = await import("@sparticuz/chromium"));
} catch {
  chromium = null;
}
mkdirSync(SHOTS, { recursive: true });

const launch = {
  headless: "shell",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"],
};
if (chromium) launch.executablePath = await chromium.executablePath();
const browser = await puppeteer.launch(launch);

const page = await browser.newPage();
const WINDOW = { width: 1920, height: 1080 };
await page.setViewport(WINDOW);
await page.goto("about:blank");
const windowInner = await page.evaluate(() => ({ w: window.innerWidth, h: window.innerHeight }));

const consoleErrors = [];
const pageErrors = [];
page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
page.on("pageerror", (e) => pageErrors.push(String(e && e.message ? e.message : e)));
const offFile = [];
page.on("request", (r) => { if (!r.url().startsWith("file://") && !r.url().startsWith("about:")) offFile.push(r.url()); });

const out = {
  prototype: repoRelative(FILE), at: new Date().toISOString(),
  requested_window: `${WINDOW.width}x${WINDOW.height}`,
  actual_window: `${windowInner.w}x${windowInner.h}`,
  loaded: false, console_errors: consoleErrors, page_errors: pageErrors,
  off_file_requests: offFile, scenes: [], counts_rule: null, empty_state: null,
  unavailable_state: null, loading_scene: null, conflict_scene: null, not_yours_scene: null,
  override_visible: null, escape_restores_focus: null,
  densities: [], chrome: null, export: null, export_fresh_session: null, stage_readout: null,
};

try {
  await page.goto("file://" + FILE, { waitUntil: "load", timeout: 30000 });
  await sleep(300);
  out.loaded = true;

  const snapshot = async () => page.evaluate(() => {
    const main = document.getElementById("main");
    const t = main ? main.innerText : "";
    return {
      chars: t.length,
      nodes: main ? main.querySelectorAll("*").length : 0,
      tables: main ? main.querySelectorAll("table").length : 0,
      rows: main ? main.querySelectorAll("tbody tr").length : 0,
      buttons: main ? main.querySelectorAll("button").length : 0,
      bad_token: (main ? main.innerHTML : "").match(/\b(undefined|NaN|Invalid Date)\b/)?.[0] ?? null,
      head: t.replace(/\s+/g, " ").trim().slice(0, 120),
    };
  });

  const openScene = async (scene) => {
    await page.evaluate((v) => {
      const radio = document.querySelector(`input[name="scene"][value="${v}"]`);
      radio.checked = true;
      radio.dispatchEvent(new Event("change", { bubbles: true }));
    }, scene);
    await sleep(170);
  };

  // ── 1. every scene renders ────────────────────────────────────────────────
  for (const scene of SCENES) {
    await openScene(scene);
    const snap = await snapshot();
    // A refusal scene is legitimately sparse: what must be present is the gate,
    // not bulk. Content and unmeasured-value checks apply everywhere; the
    // refusal scenes get their own checks below.
    out.scenes.push({ scene, ...snap, ok: snap.chars > 40 && snap.nodes >= 5 && !snap.bad_token });
    await page.screenshot({ path: path.join(SHOTS, `scene-${scene}.png`) });
  }

  // ── 2. the counts rule, measured on the rendered surface ──────────────────
  // The counts line carries three numbers — shown / match this scope / in the
  // account — and all three are read back. Verifying only the first leaves the
  // middle one free to be any number at all, which is exactly the defect
  // research C05 warns about; the injected-defect round proved that by surviving
  // a mutation of the middle figure while this reader checked only `nums[0]`.
  const readCounts = async () => page.evaluate(() => {
    const counts = document.getElementById("counts");
    const text = counts ? counts.innerText.replace(/\s+/g, " ").trim() : null;
    const nums = text ? (text.match(/\d+/g) || []).map(Number) : [];
    const rows = document.querySelectorAll("#main tbody tr").length;
    const resp = ordersResponse({ filters: state.filters, view: state.view });
    const triple = nums.slice(0, 3);
    return {
      text, nums: triple, rendered_rows: rows, resp_count: resp.count,
      resp_total: resp.total, resp_unfiltered: resp.total_unfiltered,
      shown_matches_the_page: triple[0] === rows && triple[0] === resp.count,
      scope_total_matches_the_response: triple[1] === resp.total,
      account_total_matches_the_response: triple[2] === resp.total_unfiltered,
      monotone: triple[0] <= triple[1] && triple[1] <= triple[2],
    };
  });

  await openScene("blotter-filtered");
  const filtered = await readCounts();
  await page.screenshot({ path: path.join(SHOTS, "counts-filtered.png") });

  await openScene("blotter-view-applied");
  const viewApplied = await readCounts();

  const consistent = (r) => r.shown_matches_the_page && r.scope_total_matches_the_response &&
    r.account_total_matches_the_response && r.monotone;
  out.counts_rule = {
    filtered, view_applied: viewApplied,
    // one scope drives page, count, scope total and account total
    filtered_consistent: consistent(filtered),
    view_applied_consistent: consistent(viewApplied),
  };

  // ── 2b. refusals name their gate and offer a way forward ──────────────────
  await openScene("view-conflict");
  out.conflict_scene = await page.evaluate(() => {
    const t = document.getElementById("main").innerText.replace(/\s+/g, " ");
    const btns = [...document.querySelectorAll("#main button")].map((b) => b.textContent.trim());
    return {
      names_the_code: /revision_conflict/.test(t),
      says_which_revision: /revision\s*3\s*,\s*not\s*2/i.test(t),
      offers_reload: btns.some((b) => /reload/i.test(b)),
      offers_keep_mine: btns.some((b) => /keep my change/i.test(b)),
      has_alert_role: !!document.querySelector('#main [role="alert"]'),
      merge_is_not_offered: !/auto-?merge/i.test(t),
    };
  });

  await openScene("view-not-yours");
  out.not_yours_scene = await page.evaluate(() => {
    const t = document.getElementById("main").innerText.replace(/\s+/g, " ");
    return {
      names_the_id: /sv_77aa66bb55cc44dd/.test(t),
      does_not_claim_absence: /not a claim it does not exist/i.test(t),
      avoids_the_forbidden_word: !/\bdoes not exist\b|\bnot found in the store\b/i.test(
        t.replace(/not a claim it does not exist/i, "")),
      offers_the_way_back: [...document.querySelectorAll("#main button")].some((b) => /back to my views/i.test(b.textContent)),
    };
  });

  // ── 2c. loading is not a zero ─────────────────────────────────────────────
  await openScene("blotter-loading");
  out.loading_scene = await page.evaluate(() => {
    const counts = document.getElementById("counts")?.innerText.replace(/\s+/g, " ").trim() ?? "";
    return {
      counts_text: counts,
      prints_a_number: /\d/.test(counts),
      says_in_flight: /not measured/i.test(counts),
      skeleton_rows: [...document.querySelectorAll("#main tbody tr")].filter((r) => r.innerText.trim() === "").length,
      no_order_id_in_the_body: !/o-\d{4}/.test(document.querySelector("#main tbody")?.innerText ?? ""),
    };
  });

  // ── 3. empty is not absent ────────────────────────────────────────────────
  await openScene("blotter-empty");
  out.empty_state = await page.evaluate(() => {
    const main = document.getElementById("main");
    const t = main.innerText.replace(/\s+/g, " ");
    const counts = document.getElementById("counts")?.innerText.replace(/\s+/g, " ").trim() ?? "";
    return {
      mentions_zero_match: /0 orders match this filter/i.test(t),
      names_account_total: /holds\s+\d+\s+orders/i.test(t),
      claims_account_empty: /no orders|nothing here|empty account|you have no orders/i.test(t),
      counts_line: counts,
      counts_numbers: (counts.match(/\d+/g) || []).map(Number).slice(0, 3),
      offers_the_way_back: [...main.querySelectorAll("button")].some((b) => /clear filters/i.test(b.textContent)),
    };
  });
  await page.screenshot({ path: path.join(SHOTS, "empty-not-absent.png") });

  // ── 4. unavailable is not zero ────────────────────────────────────────────
  await openScene("blotter-unavailable");
  out.unavailable_state = await page.evaluate(() => {
    const counts = document.getElementById("counts");
    const text = counts ? counts.innerText.replace(/\s+/g, " ").trim() : "";
    const alert = document.querySelector('main [role="alert"]');
    return {
      counts_text: text,
      prints_a_number: /\d/.test(text),
      says_not_measured: /not measured|could not be read/i.test(text),
      has_remedy: !!alert && [...document.querySelectorAll("main button")].some((b) => /retry/i.test(b.textContent)),
      claims_absent: /no orders|no positions|nothing here/i.test(document.getElementById("main").innerText),
    };
  });
  await page.screenshot({ path: path.join(SHOTS, "unavailable.png") });

  // ── 5. an explicit filter beats the view, visibly ─────────────────────────
  await openScene("blotter-view-applied");
  out.override_visible = await page.evaluate(() => {
    const applied = document.getElementById("appliedRow")?.innerText.replace(/\s+/g, " ").trim() ?? "";
    const main = document.getElementById("main").innerText;
    return {
      applied_line: applied,
      names_the_clicked_filter: /symbol=GBPUSD/i.test(applied),
      still_names_the_view: /view: EURUSD buys/i.test(applied),
      explains_the_difference: /wins over the saved view/i.test(main),
      // the view says EURUSD, the clicked filter says GBPUSD, and both readings
      // render two rows — so the row count cannot tell them apart and the check
      // has to read the rows themselves
      rows: [...document.querySelectorAll("#main tbody tr")].map((r) => r.innerText.replace(/\s+/g, " ").trim()),
      every_row_is_the_clicked_symbol: [...document.querySelectorAll("#main tbody tr")]
        .every((r) => /GBPUSD/.test(r.innerText)),
      no_row_is_the_views_symbol: ![...document.querySelectorAll("#main tbody tr")]
        .some((r) => /EURUSD/.test(r.innerText)),
    };
  });

  // ── 6. Escape closes the modal and returns focus to its opener ────────────
  await openScene("blotter-measured");
  const escape = await page.evaluate(async () => {
    const opener = document.getElementById("openSave");
    opener.focus();
    opener.click();
    await new Promise((r) => setTimeout(r, 120));
    const openedInModal = !!document.querySelector("dialog#dlg");
    const dlg = document.querySelector("dialog#dlg");
    if (dlg) dlg.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await new Promise((r) => setTimeout(r, 160));
    return {
      opened_in_modal: openedInModal,
      closed_on_escape: !document.querySelector("dialog#dlg"),
      focus_returned_to_opener: document.activeElement?.id === "openSave",
      active_after: document.activeElement?.id ?? document.activeElement?.tagName ?? null,
    };
  });
  out.escape_restores_focus = escape;
  await page.screenshot({ path: path.join(SHOTS, "escape-focus.png") });

  // ── 7. density changes the rendered row height ────────────────────────────
  await openScene("blotter-measured");
  for (const d of ["ultra", "promax", "comfortable"]) {
    await page.evaluate((v) => {
      const r = document.querySelector(`input[name="density"][value="${v}"]`);
      r.checked = true;
      r.dispatchEvent(new Event("change", { bubbles: true }));
    }, d);
    await sleep(140);
    const h = await page.evaluate(() => {
      const tr = document.querySelector("main tbody tr");
      return tr ? Math.round(tr.getBoundingClientRect().height) : null;
    });
    out.densities.push({ density: d, row_px: h });
  }

  // ── 8. the review chrome stays out of the product frame ───────────────────
  const geometry = () => page.evaluate(() => {
    const box = (el) => { const b = el.getBoundingClientRect(); return { x: Math.round(b.x), right: Math.round(b.right), y: Math.round(b.y), bottom: Math.round(b.bottom), w: Math.round(b.width), h: Math.round(b.height) }; };
    const overlap = (a, b) => Math.max(0, Math.min(a.right, b.right) - Math.max(a.x, b.x)) *
                              Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.y, b.y));
    const toggle = document.getElementById("revToggle");
    const td = getComputedStyle(toggle).display;
    const tb = box(toggle);
    // what the toggle must not cover: the blotter itself, and the panel's own body
    const blotter = [...document.querySelectorAll("#main .panel, #main table, #main .empty")].map(box);
    const content = document.getElementById("main");
    return {
      toggle_display: td,
      toggle: tb,
      content: box(content),
      panel: box(document.getElementById("review")),
      panel_display: getComputedStyle(document.getElementById("review")).display,
      covers_blotter: td !== "none" ? blotter.reduce((s, b) => s + overlap(tb, b), 0) : 0,
      covers_the_panel: td !== "none" && getComputedStyle(document.getElementById("review")).display !== "none"
        ? overlap(tb, box(document.getElementById("review"))) : 0,
      covers_content_box: td !== "none" ? overlap(tb, box(content)) : 0,
      content_reserves_a_strip_for_it: box(content).right <= (window.innerWidth - 30),
    };
  });
  const chromeOpen = await geometry();
  await page.evaluate(() => document.getElementById("revCollapse").click());
  await sleep(250);
  const chromeCollapsed = await geometry();
  await page.evaluate(() => document.getElementById("revToggle").click());
  await sleep(250);
  const chromeReopened = await geometry();
  out.chrome = { panel_open: chromeOpen, panel_collapsed: chromeCollapsed, reopened: chromeReopened };

  // ── 9. the export reports what was opened ─────────────────────────────────
  // The traversal above has opened all 12 scenes by now, so exporting here would
  // "pass" for a constant. The check is therefore run twice: once at the end of a
  // full session (12 opened / 0 not) and once after a fresh load with exactly
  // three scenes touched (3 / 9). A field that is a constant cannot satisfy both.
  const exportNow = async (verdict) => {
    const raw = await page.evaluate(async (v) => {
      document.getElementById("notes").value = "counts rule reads correctly";
      document.getElementById("notes").dispatchEvent(new Event("input", { bubbles: true }));
      document.querySelector(`[data-verdict="${v}"]`).click();
      document.getElementById("export").click();
      const ta = document.getElementById("verdictJSON");
      return ta ? ta.value : null;
    }, verdict);
    try { return { raw, payload: JSON.parse(raw) }; } catch { return { raw, payload: null }; }
  };

  const full = await exportNow("revise");
  out.export = {
    had_textarea: full.raw !== null,
    parsed: full.payload !== null,
    verdict: full.payload?.verdict ?? null,
    notes: full.payload?.notes ?? null,
    scenes_opened: full.payload?.scenes_opened ?? null,
    scenes_not_opened_count: full.payload?.scenes_not_opened_count ?? null,
    has_viewport_density_role: !!(full.payload?.viewport && full.payload?.density && full.payload?.role),
    names_its_mocks: Array.isArray(full.payload?.mocks) && full.payload.mocks.length > 0,
  };

  await page.goto("file://" + FILE, { waitUntil: "load", timeout: 30000 });
  await sleep(250);
  for (const s of ["blotter-measured", "save-view", "views-list"]) await openScene(s);
  const partial = await exportNow("approve");
  out.export_fresh_session = {
    parsed: partial.payload !== null,
    verdict: partial.payload?.verdict ?? null,
    scenes_opened: partial.payload?.scenes_opened ?? null,
    scenes_not_opened_count: partial.payload?.scenes_not_opened_count ?? null,
  };

  // ── 10. the width readout warns and clears ────────────────────────────────
  await page.setViewport({ width: 1200, height: 1000 });
  await sleep(250);
  const pickStage = () => page.evaluate(() => {
    const r = document.querySelector('input[name="vp"][value="1440"]');
    r.checked = true;
    r.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await pickStage();
  await sleep(250);
  const narrowed = await page.evaluate(() => ({
    note_warns: document.getElementById("stageNote").classList.contains("warn"),
    note_text: document.getElementById("stageNote").innerText.replace(/\s+/g, " ").trim(),
  }));
  await page.setViewport(WINDOW);
  await sleep(250);
  await pickStage();
  await sleep(250);
  const restored = await page.evaluate(() => ({
    note_warns: document.getElementById("stageNote").classList.contains("warn"),
    note_text: document.getElementById("stageNote").innerText.replace(/\s+/g, " ").trim(),
  }));
  out.stage_readout = { narrowed, restored };
} catch (e) {
  out.fatal = String(e && e.stack ? e.stack : e);
} finally {
  await browser.close();
}

// ── the verdict ─────────────────────────────────────────────────────────────
const failures = [];
const failureNames = [];
let checksRun = 0;
const check = (name, ok, detail) => {
  checksRun++;
  if (!ok) {
    failures.push(`${name}${detail ? ` (${detail})` : ""}`);
    failureNames.push(name);
  }
};

check("prototype loads", out.loaded === true);
check("no page errors", out.page_errors.length === 0, out.page_errors[0]);
check("no console errors", out.console_errors.length === 0, out.console_errors[0]);
check("no off-file requests", out.off_file_requests.length === 0, out.off_file_requests[0]);
check("every scene renders", out.scenes.length === SCENES.length, `${out.scenes.length}/${SCENES.length}`);
check("no scene renders an unmeasured value", out.scenes.every((x) => !x.bad_token),
  out.scenes.filter((x) => x.bad_token).map((x) => `${x.scene}:${x.bad_token}`).join(","));
check("every scene has content", out.scenes.every((x) => x.ok),
  out.scenes.filter((x) => !x.ok).map((x) => x.scene).join(","));
check("the filtered counts line's three numbers all come from one scope",
  out.counts_rule?.filtered_consistent === true, JSON.stringify(out.counts_rule?.filtered));
check("the view-applied counts line's three numbers all come from one scope",
  out.counts_rule?.view_applied_consistent === true, JSON.stringify(out.counts_rule?.view_applied));
check("the filtered scene's shown count equals the rows it renders",
  out.counts_rule?.filtered?.shown_matches_the_page === true);
check("the filtered scene's middle number is the scope total, not the book",
  out.counts_rule?.filtered?.scope_total_matches_the_response === true,
  `nums=${JSON.stringify(out.counts_rule?.filtered?.nums)} resp_total=${out.counts_rule?.filtered?.resp_total}`);
check("the view-applied scene's middle number is the view-scoped total",
  out.counts_rule?.view_applied?.scope_total_matches_the_response === true,
  `nums=${JSON.stringify(out.counts_rule?.view_applied?.nums)} resp_total=${out.counts_rule?.view_applied?.resp_total}`);
check("the 0-match scene shows 0 / 0 but keeps the account total",
  out.empty_state?.counts_numbers?.[0] === 0 &&
  out.empty_state?.counts_numbers?.[1] === 0 &&
  out.empty_state?.counts_numbers?.[2] === out.counts_rule?.filtered?.resp_unfiltered,
  `nums=${JSON.stringify(out.empty_state?.counts_numbers)} account=${out.counts_rule?.filtered?.resp_unfiltered}`);
check("conflict names its code", out.conflict_scene?.names_the_code === true);
check("conflict says which revision it is at", out.conflict_scene?.says_which_revision === true);
check("conflict offers both ways forward", out.conflict_scene?.offers_reload === true && out.conflict_scene?.offers_keep_mine === true);
check("conflict is announced, not silent", out.conflict_scene?.has_alert_role === true);
check("conflict never offers a silent merge", out.conflict_scene?.merge_is_not_offered === true);
check("a foreign id is named as an id", out.not_yours_scene?.names_the_id === true);
check("a foreign id never becomes a claim of absence", out.not_yours_scene?.does_not_claim_absence === true);
check("the foreign-id copy keeps the id unenumerable in tone", out.not_yours_scene?.avoids_the_forbidden_word === true);
check("not-yours offers the way back", out.not_yours_scene?.offers_the_way_back === true);
check("loading prints no number", out.loading_scene?.prints_a_number === false, out.loading_scene?.counts_text);
check("loading says the read is in flight", out.loading_scene?.says_in_flight === true);
check("loading shows skeletons, not stale orders", out.loading_scene?.no_order_id_in_the_body === true);
check("0-match says it is a filter, not an empty account", out.empty_state?.mentions_zero_match === true);
check("0-match names the account total", out.empty_state?.names_account_total === true);
check("0-match never claims the account is empty", out.empty_state?.claims_account_empty === false);
check("0-match offers the way back", out.empty_state?.offers_the_way_back === true);
check("unavailable prints no number", out.unavailable_state?.prints_a_number === false);
check("unavailable says the count is unmeasured", out.unavailable_state?.says_not_measured === true);
check("unavailable offers a retry", out.unavailable_state?.has_remedy === true);
check("unavailable never claims the orders are absent", out.unavailable_state?.claims_absent === false);
check("an explicit filter beats the view", out.override_visible?.names_the_clicked_filter === true);
check("the view is still named after being overridden", out.override_visible?.still_names_the_view === true);
check("the override is explained, not silent", out.override_visible?.explains_the_difference === true);
check("the explicit filter, not the view, decides the rows",
  out.override_visible?.every_row_is_the_clicked_symbol === true &&
  out.override_visible?.no_row_is_the_views_symbol === true,
  JSON.stringify(out.override_visible?.rows));
check("escape closes the modal", out.escape_restores_focus?.closed_on_escape === true);
check("escape returns focus to the opener", out.escape_restores_focus?.focus_returned_to_opener === true,
  `focus=${out.escape_restores_focus?.active_after}`);
check("ultra rows are 28px", out.densities.find((d) => d.density === "ultra")?.row_px === 28,
  `measured=${out.densities.find((d) => d.density === "ultra")?.row_px}`);
check("promax rows are 40px", out.densities.find((d) => d.density === "promax")?.row_px === 40,
  `measured=${out.densities.find((d) => d.density === "promax")?.row_px}`);
check("comfortable rows are 52px", out.densities.find((d) => d.density === "comfortable")?.row_px === 52,
  `measured=${out.densities.find((d) => d.density === "comfortable")?.row_px}`);
// The three geometries that make a floating control a defect: over the blotter,
// over the panel it belongs to, or over the content box it should sit beside.
check("the toggle never covers the blotter", out.chrome?.panel_open?.covers_blotter === 0 &&
  out.chrome?.panel_collapsed?.covers_blotter === 0,
  `open=${out.chrome?.panel_open?.covers_blotter}px² collapsed=${out.chrome?.panel_collapsed?.covers_blotter}px²`);
check("the toggle never covers the panel's own body", out.chrome?.panel_open?.covers_the_panel === 0,
  `open=${out.chrome?.panel_open?.covers_the_panel}px²`);
check("the toggle never sits over the content box", out.chrome?.panel_collapsed?.covers_content_box === 0,
  `collapsed=${out.chrome?.panel_collapsed?.covers_content_box}px² content.right=${out.chrome?.panel_collapsed?.content?.right} toggle.x=${out.chrome?.panel_collapsed?.toggle?.x}`);
check("the collapsed state reserves the toggle's strip", out.chrome?.panel_collapsed?.content_reserves_a_strip_for_it === true);
check("collapsing hides the panel", out.chrome?.panel_collapsed?.panel_display === "none");
check("the toggle stays reachable when collapsed", out.chrome?.panel_collapsed?.toggle_display !== "none");
check("the toggle disappears again once the panel is back", out.chrome?.reopened?.toggle_display === "none");
check("the panel comes back on expand", out.chrome?.reopened?.panel_display !== "none" &&
  out.chrome?.reopened?.covers_blotter === 0);
check("export parses", out.export?.parsed === true);
check("a full session exports all 12 as opened", out.export?.scenes_opened?.length === 12 &&
  out.export?.scenes_not_opened_count === 0, `opened=${out.export?.scenes_opened?.length}`);
check("a fresh session exports exactly the 3 opened", out.export_fresh_session?.scenes_opened?.length === 3,
  `opened=${JSON.stringify(out.export_fresh_session?.scenes_opened)}`);
check("a fresh session names the 9 not opened", out.export_fresh_session?.scenes_not_opened_count === 9,
  `not_opened=${out.export_fresh_session?.scenes_not_opened_count}`);
check("the fresh export takes the verdict that was clicked", out.export_fresh_session?.verdict === "approve",
  `verdict=${out.export_fresh_session?.verdict}`);
check("export carries verdict and notes", out.export?.verdict === "revise" && !!out.export?.notes);
check("export carries viewport, density and role", out.export?.has_viewport_density_role === true);
check("export names its own mocks", out.export?.names_its_mocks === true);
check("window accepted the requested size", out.actual_window === out.requested_window,
  `${out.actual_window} vs ${out.requested_window}`);
check("the width readout warns when narrow", out.stage_readout?.narrowed?.note_warns === true,
  out.stage_readout?.narrowed?.note_text);
check("the width readout clears when wide again", out.stage_readout?.restored?.note_warns === false,
  out.stage_readout?.restored?.note_text);

out.checks_run = checksRun;
out.failures = failures;
out.failure_names = failureNames;
out.verdict = failures.length === 0 ? "PASS" : "FAIL";
writeFileSync(OUT, JSON.stringify(out, null, 2));
console.log(`WP-10 traversal: ${out.verdict} — ${checksRun - failures.length}/${checksRun} checks`);
for (const f of failures) console.log("  FAIL " + f);
if (out.fatal) console.log("  FATAL " + out.fatal.slice(0, 900));
process.exit(failures.length === 0 ? 0 : 1);
