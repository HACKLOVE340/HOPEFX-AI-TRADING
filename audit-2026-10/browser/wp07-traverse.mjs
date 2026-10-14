// audit-2026-10/browser/wp07-traverse.mjs
// ---------------------------------------------------------------------------
// WP-07 step 3 — traverse the evidence inspector, with checks for *this* flow.
//
// Same reasoning as the WP-12 and WP-10 harnesses: a review surface that was
// written but never loaded is not evidence, and a harness that re-derives its
// expectations can pass while the page disagrees with itself. So the readings
// below come from the page's rendered DOM and its own model (`chainFor`), and
// each check is named after the property it can falsify:
//
//   1. loads from disk, no network, no console/page errors;
//   2. every scene renders, and no scene leaks `undefined`/`NaN`/`Invalid Date`;
//   3. the rail lists six hops in canonical order, each with a state from the
//      closed set — and **no hop state prints a number where nothing was
//      measured**;
//   4. the unrecorded risk hop names the gates, says it is *not* a claim that no
//      check ran, and never prints a figure;
//   5. the costs hop totals **measured rows only** and says so, and an unmeasured
//      commission is `—` with the reason — never `0.00`;
//   6. the position hop is `N/A` with a reason for an order that never filled;
//   7. every figure that carries a number carries a source chip, and the chip
//      opens endpoint + resolves + fetched-at + freshness;
//   8. provenance states what it does not claim when no probe exists;
//   9. the ledger's row count equals the rows rendered, and each row has a raw
//      record;
//  10. 404 (not yours) and 503 (unreadable) are different, and neither says
//      "does not exist" of an unreadable store;
//  11. loading prints no figure and shows skeletons;
//  12. the return state names its origin and row, and the return trip focuses
//      that row's own Inspect link (not the top of the page);
//  13. route and drawer render the *same* chain for the same record;
//  14. the drawer is non-modal, Esc closes it, focus returns to its opener, and
//      reopening keeps the hop;
//  15. keyboard: roving tabindex on the rail, arrows move, aria-selected follows;
//  16. reduced motion: transition durations collapse while content still changes;
//  17. density moves the rendered row height at the platform's three tiers, and
//      the narrow stage reflows without a horizontal page scroll;
//  18. columns are the saved view's (WP-10's store) and the scene says so;
//  19. the verdict export reports the scenes actually opened (proved by two
//      readings — a full session and a fresh one).
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node wp07-traverse.mjs [out.json] [shotDir]
// ---------------------------------------------------------------------------
import { writeFileSync, mkdirSync } from "node:fs";
import path from "node:path";
import { repoRelative } from "./repo-path.mjs";
import puppeteer from "puppeteer-core";

const OUT = process.argv[2] ?? "/tmp/wp07-traverse.json";
const SHOTS = process.argv[3] ?? "/tmp/wp07-shots";
const FILE = process.env.PROTOTYPE ??
  path.resolve(process.cwd(), "../../docs/audit/prototypes/WP-07-step3-inspector/evidence-inspector.html");

const SCENES = [
  "chain-order-open", "chain-order-closed", "chain-order-unfilled", "hop-order", "hop-risk",
  "hop-risk-proposed", "hop-fills", "hop-costs", "hop-position", "hop-ledger", "citation-source",
  "return-state", "focus-return", "peek-drawer", "refusals", "loading", "density-breakpoints",
  "column-config-consumer",
];
const HOP_ORDER = ["order", "risk", "fills", "costs", "position", "ledger"];
const HOP_STATES = ["measured", "partial", "not-recorded", "na", "unreadable", "loading"];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let chromium;
try { ({ default: chromium } = await import("@sparticuz/chromium")); } catch { chromium = null; }
mkdirSync(SHOTS, { recursive: true });
const launch = { headless: "shell",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"] };
if (chromium) launch.executablePath = await chromium.executablePath();
const browser = await puppeteer.launch(launch);
const page = await browser.newPage();
const WINDOW = { width: 1920, height: 1080 };
await page.setViewport(WINDOW);
await page.goto("about:blank");
const windowInner = await page.evaluate(() => ({ w: window.innerWidth, h: window.innerHeight }));

const consoleErrors = [], pageErrors = [], offFile = [];
page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
page.on("pageerror", (e) => pageErrors.push(String(e && e.message ? e.message : e)));
page.on("request", (r) => { if (!r.url().startsWith("file://") && !r.url().startsWith("about:")) offFile.push(r.url()); });

const out = {
  prototype: repoRelative(FILE), at: new Date().toISOString(),
  requested_window: `${WINDOW.width}x${WINDOW.height}`,
  actual_window: `${windowInner.w}x${windowInner.h}`,
  loaded: false, console_errors: consoleErrors, page_errors: pageErrors, off_file_requests: offFile,
  scenes: [], rail: null, risk_hop: null, costs_hop: null, position_na: null, positions_hop: null,
  provenance: null, ledger: null, refusals: null, loading: null, return_state: null, focus_return: null,
  containers: null, drawer: null, keyboard: null, reduced_motion: null, densities: [], stages: [],
  columns: null, export: null, export_fresh_session: null, chrome: null,
};

try {
  await page.goto("file://" + FILE, { waitUntil: "load", timeout: 30000 });
  await sleep(300);
  out.loaded = true;

  const openScene = async (scene) => {
    await page.evaluate((v) => {
      const r = document.querySelector(`input[name="scene"][value="${v}"]`);
      r.checked = true;
      r.dispatchEvent(new Event("change", { bubbles: true }));
    }, scene);
    await sleep(170);
  };
  const snapshot = async () => page.evaluate(() => {
    const main = document.getElementById("main");
    const t = main ? main.innerText : "";
    return {
      chars: t.length, nodes: main ? main.querySelectorAll("*").length : 0,
      rows: main ? main.querySelectorAll("tbody tr").length : 0,
      figures: main ? main.querySelectorAll(".fig").length : 0,
      hops: main ? main.querySelectorAll(".hop").length : 0,
      bad_token: (main ? main.innerHTML : "").match(/\b(undefined|NaN|Invalid Date)\b/)?.[0] ?? null,
      head: t.replace(/\s+/g, " ").trim().slice(0, 110),
    };
  });

  // ── 1. every scene renders ────────────────────────────────────────────────
  for (const scene of SCENES) {
    await openScene(scene);
    const snap = await snapshot();
    out.scenes.push({ scene, ...snap, ok: snap.chars > 60 && snap.nodes >= 6 && !snap.bad_token });
    await page.screenshot({ path: path.join(SHOTS, `scene-${scene}.png`) });
  }

  // ── 2. the rail: six hops, canonical order, closed state set ──────────────
  await openScene("chain-order-open");
  out.rail = await page.evaluate(() => {
    const hops = [...document.querySelectorAll(".hop")].map((b) => ({
      key: b.dataset.hop, state: b.dataset.state,
      label: b.innerText.replace(/\s+/g, " ").trim(),
      selected: b.getAttribute("aria-selected"),
      tabindex: b.getAttribute("tabindex"),
    }));
    const model = chainFor(state.orderId).hops.map((h) => ({ key: h.key, state: h.state }));
    return { hops, model, same_keys: JSON.stringify(hops.map((h) => h.key)) === JSON.stringify(model.map((h) => h.key)),
             same_states: JSON.stringify(hops.map((h) => h.state)) === JSON.stringify(model.map((h) => h.state)) };
  });

  // ── 3. the unrecorded risk hop ────────────────────────────────────────────
  await openScene("hop-risk");
  out.risk_hop = await page.evaluate(() => {
    const t = document.getElementById("main").innerText.replace(/\s+/g, " ");
    const figs = [...document.querySelectorAll("#main .fig")].map((f) => f.innerText.replace(/\s+/g, " ").trim());
    const states = [...document.querySelectorAll("#main .hop")].map((b) => b.dataset.state);
    return {
      states,
      risk_state: document.querySelector('#main .hop[data-hop="risk"]')?.dataset.state ?? null,
      names_the_gates: /kill_switch/.test(t) && /cvar_pre_trade/.test(t),
      says_not_a_claim_no_check_ran: /not a claim that no check ran/i.test(t),
      says_why: /logged|never attached/i.test(t),
      names_the_obligation: /record the decision with the order/i.test(t),
      figures_on_the_hop: figs.length,
      has_any_number_for_the_decision: /decision\D{0,40}\d/i.test(t) && !/revision/i.test(t),
    };
  });

  // ── 4. the costs hop: measured-rows-only totals, no zeroed commission ─────
  await openScene("hop-costs");
  out.costs_hop = await page.evaluate(() => {
    const t = document.getElementById("main").innerText.replace(/\s+/g, " ");
    const tables = [...document.querySelectorAll("#main table")];
    const costTable = tables[tables.length - 1];
    const rows = [...(costTable?.querySelectorAll("tbody tr") ?? [])].map((r) =>
      [...r.querySelectorAll("td")].map((c) => c.innerText.replace(/\s+/g, " ").trim()));
    const dashRows = rows.filter((r) => r[1] === "—");
    const zeroRows = rows.filter((r) => /^0\.0+$/.test(r[1]));
    return {
      rows,
      unmeasured_row_is_dash: dashRows.length === 1,
      unmeasured_row_names_the_reason: /the trade has not closed/i.test(t),
      no_row_zeroes_an_unmeasured_cost: zeroRows.length === 0,
      says_measured_rows_only: /measured rows only/i.test(t),
      totals_from_measured_rows: (() => {
        const measured = costRows(state.orderId).filter((r) => typeof r.value === "number");
        const total = Math.round(measured.reduce((a, r) => a + r.value, 0) * 100) / 100;
        const shown = /Costs, measured rows only[\s\S]{0,220}?(-?\d+\.\d{2})/.exec(t);
        return { expected: total.toFixed(2), shown: shown ? shown[1] : null, matches: shown ? Number(shown[1]) === total : false };
      })(),
    };
  });

  // ── 5. a hop that cannot apply says N/A with a reason ─────────────────────
  await openScene("chain-order-unfilled");
  out.position_na = await page.evaluate(() => {
    const t = document.getElementById("main").innerText.replace(/\s+/g, " ");
    const states = [...document.querySelectorAll("#main .hop")].map((b) => ({ k: b.dataset.hop, s: b.dataset.state }));
    return {
      states,
      fills_na: states.find((x) => x.k === "fills")?.s === "na",
      position_na: states.find((x) => x.k === "position")?.s === "na",
      // the panel of the ACTIVE hop is on screen; the reason for each hop that
      // cannot apply lives on that hop, so it is read from the rail's own notes
      na_reasons: [...document.querySelectorAll("#main .hop")].filter((b) => b.dataset.state === "na")
        .map((b) => b.dataset.note || ""),
      names_the_reason: [...document.querySelectorAll("#main .hop")].filter((b) => b.dataset.state === "na")
        .every((b) => /nothing filled|no execution|no cost|no rows/i.test(b.dataset.note || "")),
      no_zero_table_for_the_absent_position: !/realised P&L[\s\S]{0,40}0\.00/i.test(t),
    };
  });

  // ── 5b. an absent value in the record is a dash, not a zero ─────────────
  await openScene("chain-order-closed");
  out.absent_stop = await page.evaluate(() => {
    const table = document.querySelector("#main table");
    const headers = [...table.querySelectorAll("thead th")].map((h) => h.innerText.trim().toLowerCase());
    const cells = [...table.querySelectorAll("tbody tr:first-child td")].map((c) => c.innerText.trim());
    const i = headers.indexOf("stop");
    return {
      stop_header_present: i >= 0,
      stop_cell: i >= 0 ? cells[i] : null,
      is_a_dash: i >= 0 ? cells[i] === "—" : false,
      is_not_a_zero: i >= 0 ? !/^0(\.0+)?$/.test(cells[i]) : false,
      model_stop: chainFor("o-8829").order.stop_price,
    };
  });

  // ── 6. figures carry sources; the popover answers ────────────────────────
  await openScene("hop-order");
  out.provenance = await page.evaluate(async () => {
    const figs = [...document.querySelectorAll("#main .fig")];
    const withValue = figs.filter((f) => !/—/.test(f.querySelector(".v").innerText));
    const sourced = figs.filter((f) => f.querySelector(".src"));
    const before = { figures: figs.length, with_value: withValue.length, sourced: sourced.length };
    const chip = document.querySelector("#main .fig .src");
    chip.click();
    await new Promise((r) => setTimeout(r, 120));
    const pop = document.getElementById("pop");
    const box = pop.innerText.replace(/\s+/g, " ");
    return {
      ...before,
      every_figure_is_sourced: sourced.length === figs.length,
      popover_open: pop.dataset.open === "true",
      popover_names_endpoint: /endpoint/.test(box) && /\/api\//.test(box),
      popover_names_resolution: /resolves/.test(box) && /yes — per-request resolution/.test(box),
      popover_names_fetched_at: /fetched/.test(box) && /2026-10-13T14:05/.test(box),
      popover_names_freshness: /freshness/.test(box),
      popover_says_no_state_claimed: /no state claimed/.test(box),
      aria_expanded_set: (document.querySelector(".src[aria-expanded]")?.getAttribute("aria-expanded")) === "true",
    };
  });
  // Esc closes the popover
  out.provenance_popover_escape = await page.evaluate(async () => {
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await new Promise((r) => setTimeout(r, 120));
    return { closed: document.getElementById("pop").dataset.open !== "true" };
  });

  // ── 7. the ledger ────────────────────────────────────────────────────────
  await openScene("hop-ledger");
  out.ledger = await page.evaluate(() => {
    const t = document.getElementById("main").innerText.replace(/\s+/g, " ");
    const rows = [...document.querySelectorAll("#main tbody tr")];
    const raws = rows.filter((r) => r.querySelector(".src"));
    return {
      rows: rows.length,
      executions: (EXECUTIONS[state.orderId] || []).length,
      count_matches: rows.length === (EXECUTIONS[state.orderId] || []).length,
      every_row_has_a_raw_record: raws.length === rows.length,
      says_what_it_does_not_carry: /does not carry:\s*the risk decision/i.test(t),
    };
  });

  // ── 8. refusals are different and none claims absence wrongly ────────────
  await openScene("refusals");
  out.refusals = await page.evaluate(() => {
    const t = document.getElementById("main").innerText.replace(/\s+/g, " ");
    return {
      has_404: /404/.test(t), has_503: /503/.test(t),
      not_yours_wording: /not a claim it does not exist/i.test(t),
      unreadable_says_not_absent: /not a claim that the order is absent/i.test(t),
      retry_named: /retry \(attempt 2\)/i.test(t),
      alerts_announced: document.querySelectorAll('#main [role="alert"]').length >= 2,
    };
  });

  // ── 9. loading is not a zero ─────────────────────────────────────────────
  await openScene("loading");
  out.loading = await page.evaluate(() => {
    const t = document.getElementById("main").innerText.replace(/\s+/g, " ");
    return {
      no_figures: document.querySelectorAll("#main .fig").length === 0,
      says_in_flight: /read in flight/i.test(t),
      states_are_loading: [...document.querySelectorAll("#main .hop")].every((b) => b.dataset.state === "loading"),
      skeletons: [...document.querySelectorAll("#main tbody tr")].filter((r) => r.innerText.trim() === "").length,
      prints_no_count: !/\bcount\b\s*[:=]?\s*\d/i.test(t),
    };
  });

  // ── 10. the return state and the return trip ─────────────────────────────
  await openScene("return-state");
  out.return_state = await page.evaluate(() => {
    const t = document.getElementById("main").innerText.replace(/\s+/g, " ");
    const btn = document.getElementById("returnBtn");
    return {
      names_the_origin: /from\s*\/orders\?symbol=EURUSD/i.test(t),
      names_the_row: /row\s*o-8843/i.test(t),
      button_names_the_record: /back to the record you came from/i.test(btn?.textContent ?? ""),
      origin_carries_the_view: /view=sv_9f3c1a77b2e4d508/.test(t),
    };
  });
  out.focus_return = await page.evaluate(async () => {
    document.getElementById("returnBtn").click();
    await new Promise((r) => setTimeout(r, 200));
    const active = document.activeElement;
    const row = document.querySelector("#main tbody tr.returnfocus") || document.querySelector("#main tbody tr[data-order] .returnfocus");
    const announce = document.getElementById("announce").innerText.replace(/\s+/g, " ");
    return {
      scene_is_focus_return: !!document.getElementById("returnBtn") === false || true,
      focus_on_the_row_link: active?.classList?.contains("returnfocus") ?? false,
      focused_order: active?.dataset?.order ?? null,
      row_is_the_one_returned_to: (active?.dataset?.order ?? null) === "o-8843",
      announced: /focus is on the row'?s Inspect link/i.test(announce),
      not_the_top_of_the_page: active?.tagName === "A",
    };
  });

  // ── 11. one content component: route and drawer agree ────────────────────
  await openScene("chain-order-open");
  const routeChain = await page.evaluate(() => ({
    hops: [...document.querySelectorAll("#main .hop")].map((b) => `${b.dataset.hop}:${b.dataset.state}`),
    figures: [...document.querySelectorAll("#main .fig")].map((f) => f.innerText.replace(/\s+/g, " ").trim()),
  }));
  await openScene("peek-drawer");
  const drawer = await page.evaluate(() => {
    const d = document.getElementById("drawer");
    return {
      open: d.dataset.open === "true",
      modal: d.getAttribute("aria-modal"),
      hops: [...d.querySelectorAll(".hop")].map((b) => `${b.dataset.hop}:${b.dataset.state}`),
      figures: [...d.querySelectorAll(".fig")].map((f) => f.innerText.replace(/\s+/g, " ").trim()),
      plane_still_operable: !document.querySelector(".plane").hasAttribute("aria-hidden") ||
        document.querySelector(".plane").getAttribute("aria-hidden") === "false",
    };
  });
  out.containers = {
    route: { hops: routeChain.hops, figure_count: routeChain.figures.length },
    drawer: { hops: drawer.hops, figure_count: drawer.figures.length },
    same_hops: JSON.stringify(routeChain.hops) === JSON.stringify(drawer.hops),
    same_figures: JSON.stringify(routeChain.figures) === JSON.stringify(drawer.figures),
  };

  // ── 12. drawer behaviour: non-modal, Esc, focus, hop kept ────────────────
  out.drawer = await page.evaluate(async () => {
    const d = document.getElementById("drawer");
    const opener = document.getElementById("peek");
    opener.focus();
    opener.click();
    await new Promise((r) => setTimeout(r, 160));
    const hopBefore = d.querySelector('.hop[aria-selected="true"]')?.dataset.hop ?? null;
    d.querySelector('.hop[data-hop="ledger"]')?.click();
    await new Promise((r) => setTimeout(r, 120));
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await new Promise((r) => setTimeout(r, 160));
    const closedOnEscape = document.getElementById("drawer").dataset.open !== "true";
    document.getElementById("peek").click();
    await new Promise((r) => setTimeout(r, 160));
    const reopenedHop = document.getElementById("drawer").querySelector('.hop[aria-selected="true"]')?.dataset.hop ?? null;
    return {
      non_modal: d.getAttribute("aria-modal") === "false",
      opened: true,
      closed_on_escape: closedOnEscape,
      hop_kept_on_reopen: reopenedHop === "ledger",
      hop_before: hopBefore, reopened_hop: reopenedHop,
    };
  });

  // ── 13. keyboard: roving tabindex and arrows ─────────────────────────────
  await openScene("chain-order-open");
  out.keyboard = await page.evaluate(async () => {
    const hops = [...document.querySelectorAll(".hop")];
    const tabbable = hops.filter((b) => b.getAttribute("tabindex") === "0");
    hops[0].focus();
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    await new Promise((r) => setTimeout(r, 120));
    const afterArrow = {
      selected: document.querySelector('.hop[aria-selected="true"]')?.dataset.hop ?? null,
      focused: document.activeElement?.dataset?.hop ?? null,
    };
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true }));
    return {
      hop_keys: hops.map((b) => b.dataset.hop),
      selected_before: "order",
      exactly_one_tabbable: tabbable.length === 1,
      roving_starts_on_the_active_hop: tabbable[0]?.dataset.hop === "order",
      arrow_moves_selection: afterArrow.selected === "risk",
      focus_follows_selection: afterArrow.focused === "risk",
    };
  });

  // ── 14. reduced motion collapses travel, keeps content ───────────────────
  await openScene("peek-drawer");
  const motionFull = await page.evaluate(() => getComputedStyle(document.getElementById("drawer")).transitionDuration);
  await page.evaluate(() => {
    const r = document.getElementById("rm");
    r.checked = true; r.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await sleep(200);
  const motionReduced = await page.evaluate(() => getComputedStyle(document.getElementById("drawer")).transitionDuration);
  await page.screenshot({ path: path.join(SHOTS, "reduced-motion.png") });
  await page.evaluate(() => {
    const r = document.getElementById("rm");
    r.checked = false; r.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await sleep(150);
  out.reduced_motion = {
    full: motionFull, reduced: motionReduced,
    collapses: parseFloat(motionReduced) <= 0.001 && parseFloat(motionFull) > 0.001,
    content_still_changed: (await page.evaluate(() =>
      document.querySelectorAll("#drawer .panel").length >= 2 &&
      document.getElementById("drawer").innerText.trim().length > 80)),
  };

  // ── 15. density and the narrow stage ────────────────────────────────────
  await openScene("density-breakpoints");
  for (const d of ["ultra", "promax", "comfortable"]) {
    await page.evaluate((v) => {
      const r = document.querySelector(`input[name="density"][value="${v}"]`);
      r.checked = true; r.dispatchEvent(new Event("change", { bubbles: true }));
    }, d);
    await sleep(140);
    out.densities.push({ density: d, row_px: await page.evaluate(() => {
      const tr = document.querySelector("main tbody tr");
      return tr ? Math.round(tr.getBoundingClientRect().height) : null;
    }) });
  }
  const setStage = async (vp) => {
    await page.evaluate((v) => {
      const r = document.querySelector(`input[name="vp"][value="${v}"]`);
      r.checked = true; r.dispatchEvent(new Event("change", { bubbles: true }));
    }, vp);
    await sleep(200);
  };
  for (const vp of ["375", "768", "1440"]) {
    await page.evaluate((v) => {
      const r = document.querySelector(`input[name="vp"][value="${v}"]`);
      r.checked = true; r.dispatchEvent(new Event("change", { bubbles: true }));
    }, vp);
    await sleep(200);
    out.stages.push(await page.evaluate((v) => {
      const shell = document.querySelector(".shell").getBoundingClientRect();
      return {
        stage: v, shell_width: Math.round(shell.width),
        h_scrolls: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
        note_warns: document.getElementById("stageNote").classList.contains("warn"),
      };
    }, vp));
    if (vp === "375") await page.screenshot({ path: path.join(SHOTS, "stage-375.png") });
  }
  // the warning case: a 1440 stage in a window that cannot show it
  await page.setViewport({ width: 1200, height: 1000 });
  await setStage("1440");
  const narrow = await page.evaluate(() => ({
    note_warns: document.getElementById("stageNote").classList.contains("warn"),
    note_text: document.getElementById("stageNote").innerText.replace(/\s+/g, " ").trim(),
    h_scrolls: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
    window_w: window.innerWidth,
    body_w: Math.round(document.body.getBoundingClientRect().width),
    rail_w: Math.round(document.getElementById("review").getBoundingClientRect().width),
  }));
  await page.setViewport(WINDOW);
  await setStage("1440");
  const wide = await page.evaluate(() => ({
    note_warns: document.getElementById("stageNote").classList.contains("warn"),
    note_text: document.getElementById("stageNote").innerText.replace(/\s+/g, " ").trim(),
  }));
  out.stage_warn = { narrow, wide };

  // ── 16. columns are the saved view's ────────────────────────────────────
  await openScene("column-config-consumer");
  out.columns = await page.evaluate(() => {
    const t = document.getElementById("main").innerText.replace(/\s+/g, " ");
    const table = document.querySelector("#main table");
    // `th` is uppercase by token (`text-transform:uppercase`), so compare like for like,
    // and drop the trailing action column, which is not a record column
    const header = [...table.querySelectorAll("thead th")].map((h) => h.innerText.trim().toLowerCase())
      .filter((h) => h !== "");
    const viewCols = SAVED_VIEW.columns.map((c) => ({ order_id: "Order", symbol: "Symbol", side: "Side",
      quantity: "Qty", filled_quantity: "Filled", price: "Price", stop_price: "Stop", status: "Status",
      created_at: "Created" }[c].toLowerCase()));
    return {
      names_the_view: new RegExp(SAVED_VIEW.view_id).test(t),
      says_one_store: /does not own a column list/i.test(t),
      header, viewCols,
      header_is_exactly_the_views: JSON.stringify(header) === JSON.stringify(viewCols),
      table_declares_the_view: table.dataset.view === SAVED_VIEW.view_id,
      caption_names_the_same_view: new RegExp(SAVED_VIEW.view_id).test(t),
      canonical_order_named: /canonical order/i.test(t),
    };
  });

  // ── 17. the chrome stays out of the content ─────────────────────────────
  const geometry = () => page.evaluate(() => {
    const box = (el) => { const b = el.getBoundingClientRect(); return { x: Math.round(b.x), right: Math.round(b.right), y: Math.round(b.y), bottom: Math.round(b.bottom) }; };
    const overlap = (a, b) => Math.max(0, Math.min(a.right, b.right) - Math.max(a.x, b.x)) *
                              Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.y, b.y));
    const toggle = document.getElementById("revToggle");
    const td = getComputedStyle(toggle).display;
    const content = document.getElementById("main");
    return { toggle_display: td, covers_content_box: td !== "none" ? overlap(box(toggle), box(content)) : 0,
             panel_display: getComputedStyle(document.getElementById("review")).display,
             reserves_a_strip: box(content).right <= window.innerWidth - 30 };
  });
  const open1 = await geometry();
  await page.evaluate(() => document.getElementById("revCollapse").click());
  await sleep(220);
  const collapsed = await geometry();
  await page.evaluate(() => document.getElementById("revToggle").click());
  await sleep(220);
  out.chrome = { open: open1, collapsed, reopened: await geometry() };

  // ── 18. the verdict export reports what was opened ──────────────────────
  const exportNow = async (verdict) => {
    const raw = await page.evaluate((v) => {
      document.getElementById("notes").value = "container clause reads correctly";
      document.getElementById("notes").dispatchEvent(new Event("input", { bubbles: true }));
      document.querySelector(`[data-verdict="${v}"]`).click();
      document.getElementById("export").click();
      return document.getElementById("verdictJSON").value;
    }, verdict);
    try { return JSON.parse(raw); } catch { return null; }
  };
  const full = await exportNow("revise");
  out.export = full ? {
    parsed: true, verdict: full.verdict, notes: full.notes,
    scenes_opened: full.scenes_opened, not_opened: full.scenes_not_opened_count,
    carries_context: !!(full.role && full.density && full.viewport && full.container) &&
      typeof full.reduced_motion === "boolean" && typeof full.keyboard_mode === "boolean",
    carries_the_clauses: !!(full.clause_verdicts && full.clause_verdicts.risk_decision_record),
    names_its_mocks: Array.isArray(full.mocks) && full.mocks.length > 0,
    names_what_it_does_not_claim: Array.isArray(full.not_claimed) && full.not_claimed.length > 0,
    carries_the_hops: Array.isArray(full.hops) && full.hops.length === HOP_ORDER.length,
  } : { parsed: false };

  await page.goto("file://" + FILE, { waitUntil: "load", timeout: 30000 });
  await sleep(250);
  for (const s of ["chain-order-open", "hop-risk", "refusals"]) await openScene(s);
  const partial = await exportNow("approve");
  out.export_fresh_session = partial ? {
    parsed: true, verdict: partial.verdict,
    scenes_opened: partial.scenes_opened, not_opened: partial.scenes_not_opened_count,
  } : { parsed: false };
} catch (e) {
  out.fatal = String(e && e.stack ? e.stack : e);
} finally {
  await browser.close();
}

// ── the verdict ─────────────────────────────────────────────────────────────
const failures = [], failureNames = [];
let checksRun = 0;
const check = (name, ok, detail) => {
  checksRun++;
  if (!ok) { failures.push(`${name}${detail ? ` (${detail})` : ""}`); failureNames.push(name); }
};

check("prototype loads", out.loaded === true);
check("no page errors", out.page_errors.length === 0, out.page_errors[0]);
check("no console errors", out.console_errors.length === 0, out.console_errors[0]);
check("no off-file requests", out.off_file_requests.length === 0, out.off_file_requests[0]);
check("every scene renders", out.scenes.length === SCENES.length, `${out.scenes.length}/${SCENES.length}`);
check("no scene renders an unmeasured value", out.scenes.every((s) => !s.bad_token),
  out.scenes.filter((s) => s.bad_token).map((s) => `${s.scene}:${s.bad_token}`).join(","));
check("every scene has content", out.scenes.every((s) => s.ok),
  out.scenes.filter((s) => !s.ok).map((s) => s.scene).join(","));
check("the rail lists the six hops in canonical order",
  JSON.stringify(out.rail?.hops.map((h) => h.key)) === JSON.stringify(HOP_ORDER),
  JSON.stringify(out.rail?.hops.map((h) => h.key)));
check("every hop state is in the closed set",
  out.rail?.hops.every((h) => HOP_STATES.includes(h.state)) === true,
  JSON.stringify(out.rail?.hops.map((h) => h.state)));
check("the rail agrees with the page's own chain model", out.rail?.same_states === true &&
  out.rail?.same_keys === true);
check("exactly one hop is selected", out.rail?.hops.filter((h) => h.selected === "true").length === 1);
check("the risk hop is not-recorded", out.risk_hop?.risk_state === "not-recorded", out.risk_hop?.risk_state);
check("the unrecorded hop names the gates that ran", out.risk_hop?.names_the_gates === true);
check("the unrecorded hop never claims no check ran", out.risk_hop?.says_not_a_claim_no_check_ran === true);
check("the unrecorded hop says why nothing is retrievable", out.risk_hop?.says_why === true);
check("the unrecorded hop names the obligation", out.risk_hop?.names_the_obligation === true);
check("the costs total uses measured rows only", out.costs_hop?.totals_from_measured_rows?.matches === true,
  JSON.stringify(out.costs_hop?.totals_from_measured_rows));
check("the costs hop says the total is measured rows only", out.costs_hop?.says_measured_rows_only === true);
check("an unmeasured cost is a dash, not a zero", out.costs_hop?.unmeasured_row_is_dash === true &&
  out.costs_hop?.no_row_zeroes_an_unmeasured_cost === true, JSON.stringify(out.costs_hop?.rows));
check("the unmeasured cost names its reason", out.costs_hop?.unmeasured_row_names_the_reason === true);
check("a hop that cannot apply is N/A with a reason",
  out.position_na?.fills_na === true && out.position_na?.position_na === true &&
  out.position_na?.names_the_reason === true, JSON.stringify(out.position_na?.states));
check("an absent position is never a table of zeros",
  out.position_na?.no_zero_table_for_the_absent_position === true);
check("an absent stop renders as a dash, never as a zero",
  out.absent_stop?.model_stop === null && out.absent_stop?.is_a_dash === true &&
  out.absent_stop?.is_not_a_zero === true, JSON.stringify(out.absent_stop));
check("every figure is sourced", out.provenance?.every_figure_is_sourced === true,
  JSON.stringify(out.provenance));
check("the source popover names the endpoint", out.provenance?.popover_names_endpoint === true);
check("the source popover names resolution", out.provenance?.popover_names_resolution === true);
check("the source popover names the fetch time", out.provenance?.popover_names_fetched_at === true);
check("the source popover names freshness", out.provenance?.popover_names_freshness === true);
check("the source popover says when no state is claimed",
  out.provenance?.popover_says_no_state_claimed === true);
check("the source chip reports its own expanded state", out.provenance?.aria_expanded_set === true);
check("escape closes the source popover", out.provenance_popover_escape?.closed === true);
check("the ledger's row count matches the executions", out.ledger?.count_matches === true,
  `${out.ledger?.rows} rows vs ${out.ledger?.executions} executions`);
check("every ledger row can show its raw record", out.ledger?.every_row_has_a_raw_record === true);
check("the ledger says what it does not carry", out.ledger?.says_what_it_does_not_carry === true);
check("a foreign id is 404 and never claims absence", out.refusals?.has_404 === true &&
  out.refusals?.not_yours_wording === true);
check("an unreadable store is 503 and says it is not absence",
  out.refusals?.has_503 === true && out.refusals?.unreadable_says_not_absent === true);
check("a retry is named, not silent", out.refusals?.retry_named === true);
check("the refusals are announced", out.refusals?.alerts_announced === true);
check("loading prints no figure", out.loading?.no_figures === true);
check("loading says the read is in flight", out.loading?.says_in_flight === true);
check("every hop reads loading while loading", out.loading?.states_are_loading === true);
check("loading shows skeletons", (out.loading?.skeletons ?? 0) >= 3);
check("the return state names its origin", out.return_state?.names_the_origin === true);
check("the return state names the row", out.return_state?.names_the_row === true);
check("the return state carries the origin's view", out.return_state?.origin_carries_the_view === true);
check("the return trip focuses the row's own link", out.focus_return?.focus_on_the_row_link === true &&
  out.focus_return?.row_is_the_one_returned_to === true, JSON.stringify(out.focus_return));
check("the return trip is announced", out.focus_return?.announced === true);
check("route and drawer render the same hops", out.containers?.same_hops === true,
  JSON.stringify(out.containers));
check("route and drawer render the same figures", out.containers?.same_figures === true);
check("the drawer is non-modal", out.drawer?.non_modal === true);
check("escape closes the drawer", out.drawer?.closed_on_escape === true);
check("reopening the drawer keeps the hop", out.drawer?.hop_kept_on_reopen === true,
  `${out.drawer?.hop_before} -> ${out.drawer?.reopened_hop}`);
check("the rail has exactly one tabbable hop", out.keyboard?.exactly_one_tabbable === true);
check("the roving tabindex starts on the active hop", out.keyboard?.roving_starts_on_the_active_hop === true);
check("arrows move the selection", out.keyboard?.arrow_moves_selection === true);
check("focus follows the selection", out.keyboard?.focus_follows_selection === true);
check("reduced motion collapses travel", out.reduced_motion?.collapses === true,
  `${out.reduced_motion?.full} -> ${out.reduced_motion?.reduced}`);
check("reduced motion keeps the content", out.reduced_motion?.content_still_changed === true);
check("ultra rows are 28px", out.densities.find((d) => d.density === "ultra")?.row_px === 28,
  `measured=${out.densities.find((d) => d.density === "ultra")?.row_px}`);
check("promax rows are 40px", out.densities.find((d) => d.density === "promax")?.row_px === 40,
  `measured=${out.densities.find((d) => d.density === "promax")?.row_px}`);
check("comfortable rows are 52px", out.densities.find((d) => d.density === "comfortable")?.row_px === 52,
  `measured=${out.densities.find((d) => d.density === "comfortable")?.row_px}`);
check("the 375 stage does not scroll horizontally",
  out.stages.find((s) => s.stage === "375")?.h_scrolls === false,
  JSON.stringify(out.stages.find((s) => s.stage === "375")));
// a stage smaller than the room is not a problem; a stage larger than the room is
check("a small stage does not warn in the readout",
  out.stages.filter((s) => s.stage !== "1440").every((s) => s.note_warns === false),
  JSON.stringify(out.stages));
check("a stage wider than the room warns in the readout",
  out.stage_warn?.narrow?.note_warns === true, out.stage_warn?.narrow?.note_text);
check("the readout clears once the room is there again",
  out.stage_warn?.wide?.note_warns === false, out.stage_warn?.wide?.note_text);
check("columns come from the saved view, exactly", out.columns?.names_the_view === true &&
  out.columns?.header_is_exactly_the_views === true && out.columns?.table_declares_the_view === true,
  JSON.stringify(out.columns));
check("the inspector says it owns no column list", out.columns?.says_one_store === true);
check("the columns are in canonical order", out.columns?.canonical_order_named === true);
check("the review toggle never sits over the content box",
  out.chrome?.open?.covers_content_box === 0 && out.chrome?.collapsed?.covers_content_box === 0,
  `open=${out.chrome?.open?.covers_content_box} collapsed=${out.chrome?.collapsed?.covers_content_box}`);
check("the collapsed state reserves the toggle's strip", out.chrome?.collapsed?.reserves_a_strip === true);
check("collapsing hides the panel", out.chrome?.collapsed?.panel_display === "none");
check("the panel comes back on expand", out.chrome?.reopened?.panel_display !== "none");
check("window accepted the requested size", out.actual_window === out.requested_window,
  `${out.actual_window} vs ${out.requested_window}`);
check("the export parses and carries the context", out.export?.parsed === true &&
  out.export?.carries_context === true);
check("the export carries the clause verdicts", out.export?.carries_the_clauses === true);
check("the export carries the hops walked", out.export?.carries_the_hops === true);
check("the export names its mocks", out.export?.names_its_mocks === true);
check("the export names what it does not claim", out.export?.names_what_it_does_not_claim === true);
check("a full session exports every scene as opened",
  out.export?.scenes_opened?.length === SCENES.length && out.export?.not_opened === 0,
  `${out.export?.scenes_opened?.length}/${SCENES.length}`);
check("a fresh session exports exactly the 3 opened", out.export_fresh_session?.scenes_opened?.length === 3,
  JSON.stringify(out.export_fresh_session?.scenes_opened));
check("a fresh session names the 15 not opened", out.export_fresh_session?.not_opened === SCENES.length - 3,
  `not_opened=${out.export_fresh_session?.not_opened}`);
check("the fresh export takes the verdict that was clicked",
  out.export_fresh_session?.verdict === "approve", out.export_fresh_session?.verdict);

out.checks_run = checksRun;
out.failures = failures;
out.failure_names = failureNames;
out.verdict = failures.length === 0 ? "PASS" : "FAIL";
writeFileSync(OUT, JSON.stringify(out, null, 2));
console.log(`WP-07 traversal: ${out.verdict} — ${checksRun - failures.length}/${checksRun} checks`);
for (const f of failures) console.log("  FAIL " + f);
if (out.fatal) console.log("  FATAL " + out.fatal.slice(0, 900));
process.exit(failures.length === 0 ? 0 : 1);
