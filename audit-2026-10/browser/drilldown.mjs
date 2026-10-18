// audit-2026-10/browser/drilldown.mjs
// ---------------------------------------------------------------------------
// Operating-page test: for each control on a page, does clicking it produce a
// result ON THAT PAGE, or does it navigate the user somewhere else (the reported
// complaint: "I click replay and it sends me to strategy / AI bot")?
//
// Design notes (learned from the superseded 2026-10-12 probe):
//  * Text comparison is EXACT — the earlier probe stripped digits, so a control
//    whose only effect was numeric (a KPI, a period total) looked dead. Never
//    normalise the text before comparing.
//  * A click is attributed the API requests it caused, measured within its own
//    window, and the page's background refetching is measured separately as an
//    idle control so agent pages cannot fake an effect.
//  * Sidebar / footer navigation and the "WHERE TO NEXT" block are navigation,
//    not page controls: clicking them always leaves the page by design, so they
//    are excluded from the "did the result appear here" test and reported apart.
//  * Destructive-looking labels are never clicked.
//
// Usage:
//   LD_LIBRARY_PATH=/tmp/al2023/lib node drilldown.mjs <role> <routes.txt> <out.json> [maxPerPage]
// ---------------------------------------------------------------------------
import { brotliDecompressSync } from "node:zlib";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { execSync } from "node:child_process";
import puppeteer from "puppeteer-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SETTLE_MS = Number(process.env.SETTLE_MS ?? 9000);
const CLICK_WAIT_MS = Number(process.env.CLICK_WAIT_MS ?? 4000);

const role = process.argv[2] ?? "superadmin";
const routesFile = process.argv[3] ?? "routes.txt";
const outPath = process.argv[4] ?? "drilldown.json";
const maxPerPage = Number(process.argv[5] ?? 10);

const DESTRUCTIVE = /delete|remove|cancel order|close position|close all|kill|purge|reset|revoke|suspend|deactivate|wipe|terminate|flatten|liquidat|disable/i;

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
  const src = new URL("./node_modules/@sparticuz/chromium/bin/al2023.tar.br", import.meta.url);
  writeFileSync("/tmp/al2023.tar", brotliDecompressSync(readFileSync(src)));
  execSync("mkdir -p /tmp/al2023 && tar -xf /tmp/al2023.tar -C /tmp/al2023");
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function login(page, [email, password]) {
  await page.goto(`${BASE}/login`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#identifier", { timeout: 15000 });
  await page.type("#identifier", email, { delay: 6 });
  await page.type("#password", password, { delay: 6 });
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => !location.pathname.startsWith("/login"), { timeout: 25000 });
}

// Content-scoped snapshot. The whole-document version of this measurement is
// what produced the retracted "33/48 clicks leave the page" figure: body text
// includes the sidebar, whose own state changes made unrelated clicks look
// effective. Everything below is measured inside <main>; body figures are kept
// alongside purely so the difference is auditable.
const snapshot = (page) =>
  page.evaluate(() => {
    const root = document.querySelector("main") ?? document.body;
    const t = (root.innerText ?? "").replace(/\s+/g, " ").trim();
    const q = (sel) => root.querySelectorAll(sel).length;
    return {
      path: location.pathname + location.search,
      text: t,
      nodes: q("*"),
      dialogs: q("[role=dialog], dialog, [class*=modal], [class*=drawer], [class*=panel]"),
      // Dialogs are PORTALED to <body> by the shared Modal, so a main-scoped count cannot see
      // the single most visible in-place result a control can produce. Counted strictly
      // (role=dialog / <dialog> / aria-modal) so loose class matches cannot inflate it.
      dialogs_doc: document.querySelectorAll("[role=dialog], dialog, [aria-modal=true]").length,
      expanded: q("[aria-expanded=true]"),
      rows: q("table tr, [role=row]"),
      canvases: q("canvas"),
      // State the page reports about itself. A range switch ("Weekly") that re-plots a
      // chart changes no text, no row and no canvas COUNT; its only document-level trace is
      // `aria-pressed`. Without this the click is indistinguishable from a dead one.
      //
      // A form field's VALUE is not in textContent. Four example-prompt buttons on
      // /ai-strategy set the prompt box and were recorded as doing nothing at all --
      // the same blind spot `aria-pressed` had before it was added here. Only
      // user-editable values are read (never `type=hidden`, never a password).
      fields_sig: [...root.querySelectorAll("input, textarea, select")]
        .filter((el) => !["hidden", "password", "file", "submit", "button"].includes((el.getAttribute("type") || "").toLowerCase()))
        .map((el) => `${el.tagName}:${el.id || el.getAttribute("name") || el.getAttribute("aria-label") || ""}=${String(el.value ?? "").slice(0, 80)}`)
        .join("|"),
      state_sig: [...root.querySelectorAll("[aria-pressed],[aria-selected],[aria-checked],[data-state]")]
        .map((el) => `${el.tagName}:${el.getAttribute("aria-pressed") ?? el.getAttribute("aria-selected") ?? el.getAttribute("aria-checked") ?? el.getAttribute("data-state")}`)
        .join("|"),
      body_chars: (document.body?.innerText ?? "").replace(/\s+/g, " ").trim().length,
    };
  });

// Candidate controls: visible buttons/links that are NOT global navigation.
const enumerate = (page) =>
  page.evaluate(() => {
    const clean = (s) => (s ?? "").replace(/\s+/g, " ").trim();
    const inChrome = (el) => !!el.closest("nav, aside, header, footer, [class*=sidebar], [class*=Sidebar], [class*=WHERE], [class*=whats-next], [class*=WhatNext]");
    const out = [];
    document.querySelectorAll("button, a[href], [role=button], [role=tab]").forEach((el, i) => {
      // The announced name is what a control SAYS it does. innerText is the
      // fallback, not the source: an icon link or a brand logo carries its
      // destination in aria-label and renders as a glyph.
      const label = clean(el.getAttribute("aria-label") || el.innerText || el.value);
      const r = el.getBoundingClientRect();
      const visible = r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden";
      if (!visible || !label || label.length > 60) return;
      out.push({
        idx: i,
        label,
        tag: el.tagName.toLowerCase(),
        href: el.getAttribute("href") || null,
        role: el.getAttribute("role") || null,
        expandedAttr: el.getAttribute("aria-expanded"),
        inChrome: inChrome(el),
        disabled: el.disabled === true || el.getAttribute("aria-disabled") === "true",
      });
    });
    // Controls that share a name ("Choose file…" ×4 on /kyc) need a stable
    // identity that does not depend on DOM index: after a restore the index can
    // shift, and every duplicate used to resolve back to the first one.
    const seen = new Map();
    for (const item of out) {
      const key = `${item.label}|${item.tag}`;
      item.ord = seen.get(key) ?? 0;
      seen.set(key, item.ord + 1);
    }
    return out;
  });

// Wait until the page's content area stops changing shape. A fixed 1.5 s wait
// after restoring a page was not enough: the restore re-mounts React, the
// control list is briefly short, and 8 of 10 controls on /replay were silently
// skipped by the label match. Requires three consecutive equal counts so a
// page that renders in two waves (stat tiles, then the action block) is not
// accepted mid-mount.
async function settleMain(page, targetPath, timeoutMs = 15000) {
  const probe = () =>
    page.evaluate(() => {
      const root = document.querySelector("main") ?? document.body;
      return {
        n: root.querySelectorAll("button, a[href], [role=button], [role=tab]").length,
        path: location.pathname + location.search,
      };
    });
  const deadline = Date.now() + timeoutMs;
  let last = -1;
  let stable = 0;
  while (Date.now() < deadline) {
    const { n, path } = await probe();
    if (n > 0 && n === last && (!targetPath || path === targetPath)) {
      stable += 1;
      if (stable >= 3) return { n, path };
    } else {
      stable = 0;
    }
    last = n;
    await sleep(400);
  }
  return { n: last };
}

// Returns the identity of the element that was actually clicked. The label the
// row is REPORTED under comes from the enumeration made before the click; if the
// DOM re-rendered in between, index-based clicking could hit a different control
// and the row would carry a label that was never clicked. Recording what the
// click really landed on makes that visible instead of silent.
// The session can be dropped mid-run: the backend log for this sweep shows 14
// refresh calls returning 200 and then one returning 401, after which the SPA
// redirects to /login and every subsequent control probe measures the login
// form. That is a real observation (recorded as such), but it must not silently
// poison the sweep, so the probe re-authenticates and records the recovery.
async function recoverSession(page, route, creds, row) {
  await login(page, creds);
  await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
  row.session_recoveries = (row.session_recoveries ?? 0) + 1;
  row.recovery_at = [...(row.recovery_at ?? []), new Date().toISOString()];
  return await settleMain(page);
}

async function clickByIndex(page, idx, wantedOrd, wantedLabel, wantedTag) {
  return page.evaluate((i, ord, wantLabel, wantTag) => {
    const els = [...document.querySelectorAll("button, a[href], [role=button], [role=tab]")];
    let el = null;
    if (ord !== null && ord !== undefined) {
      const clean = (s) => (s ?? "").replace(/\s+/g, " ").trim();
      const same = els.filter((n) => {
        const r = n.getBoundingClientRect();
        const visible = r.width > 0 && r.height > 0 && getComputedStyle(n).visibility !== "hidden";
        const label = clean(n.getAttribute("aria-label") || n.innerText || n.value);
        return visible && label && label === wantLabel && n.tagName.toLowerCase() === wantTag;
      });
      el = same[ord] ?? null;
    }
    el = el ?? els[i];
    if (!el) return null;
    el.scrollIntoView({ block: "center" });
    const info = {
      tag: el.tagName.toLowerCase(),
      label: (el.getAttribute("aria-label") || el.innerText || "").replace(/\s+/g, " ").trim().slice(0, 60),
      href: el.getAttribute("href"),
      raw_index: [...document.querySelectorAll("button, a[href], [role=button], [role=tab]")].indexOf(el),
      cls: (el.className ?? "").toString().slice(0, 60),
      in_main: !!el.closest("main"),
      // A link with target=_blank never changes page.url(), so the census used
      // to score it as producing no result at all. Both facts are read here,
      // from the element that is actually clicked, and carried into the record.
      opens_new_tab: (el.getAttribute("target") || "").toLowerCase() === "_blank",
      absolute_href: el.tagName === "A" && el.href ? String(el.href) : null,
      // A chip that is already the selected range cannot change the page by
      // being pressed again. That is a real state, not a blind control, and it
      // is recorded so the reading can say so instead of calling it dead.
      already_in_state: ["aria-pressed", "aria-selected", "data-state"]
        .some((a) => el.getAttribute(a) === "true" || el.getAttribute(a) === "active")
        || ["true", "page", "step", "location", "date", "time"].includes(el.getAttribute("aria-current") || ""),
    };
    el.click();
    return info;
  }, idx, wantedOrd ?? null, wantedLabel ?? null, wantedTag ?? null);
}

async function main() {
  unpackIfNeeded();
  const routes = readFileSync(routesFile, "utf8").split("\n").map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
  const results = existsSync(outPath)
    ? JSON.parse(readFileSync(outPath, "utf8"))
    : { role, base: BASE, startedAt: new Date().toISOString(), pages: [] };
  const done = new Set(results.pages.map((p) => p.route));

  const { default: chromium } = await import("@sparticuz/chromium");
  const browser = await puppeteer.launch({
    executablePath: await chromium.executablePath(),
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
    env: { ...process.env, LD_LIBRARY_PATH: process.env.LD_LIBRARY_PATH ?? "/tmp/al2023/lib" },
  });

  const seed = await browser.newPage();
  await seed.setViewport({ width: 1440, height: 900 });
  await login(seed, CREDS[role]);
  await seed.close();

  for (const route of routes) {
    if (done.has(route)) continue;
    const page = await browser.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    let reqs = [];
    const onReq = (r) => {
      const u = new URL(r.url());
      if (u.pathname.startsWith("/api")) reqs.push(u.pathname);
    };
    page.on("request", onReq);

    const row = { route, clicks: [] };
    try {
      await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await sleep(SETTLE_MS);
      // A route can land on /login when the session was dropped by an earlier
      // route; re-authenticate before taking the baseline.
      if ((await page.evaluate(() => location.pathname)).startsWith("/login")) {
        row.logged_out_on_entry = true;
        await recoverSession(page, route, CREDS[role], row);
        await sleep(SETTLE_MS);
      }

      // Idle control: what does the page fetch with nobody touching it?
      reqs = [];
      await sleep(CLICK_WAIT_MS);
      const idleReqs = [...new Set(reqs)];

      const base = await snapshot(page);
      const allControls = await enumerate(page);
      const controls = allControls.filter((c) => !c.disabled && !c.inChrome && !DESTRUCTIVE.test(c.label));
      row.baseline = { path: base.path, chars: base.text.length, body_chars: base.body_chars,
                       nodes: base.nodes, dialogs: base.dialogs, rows: base.rows };
      row.idle_reqs = idleReqs;
      row.controls_all = allControls.length;
      row.skipped = [];
      row.trace = [];

      for (const c of controls.slice(0, maxPerPage)) {
        // Re-read the page each time: a click may have changed the DOM order, and
        // a click that navigated away must not be measured against a stale DOM.
        // Restore decision uses the IN-PAGE path, not page.url(): after a
        // client-side (pushState) navigation page.url() was observed to still
        // report the old route, so a page that had been left was clicked a
        // second time without being re-loaded. `row.baseline.path` is the path
        // the route actually renders at (an alias like /backtest renders at
        // /ai-strategy), so it is the correct return target.
        const here = await page.evaluate(() => location.pathname + location.search);
        let restored = false;
        const trace = { label: c.label, here, kind: null };
        if (here !== row.baseline.path) {
          await page.goto(`${BASE}${route}`, { waitUntil: "domcontentloaded", timeout: 30000 });
          let s = await settleMain(page, row.baseline.path);
          if ((s.path ?? "").startsWith("/login")) {
            await recoverSession(page, route, CREDS[role], row);
            s = await settleMain(page, row.baseline.path);
          }
          row.restores = (row.restores ?? 0) + 1;
          row.restore_paths = [...new Set([...(row.restore_paths ?? []), here])];
          if (s.path !== row.baseline.path) {
            row.skipped.push({ label: c.label, tag: c.tag, href: c.href, reason: `restore-failed-stayed-on-${s.path}` });
            trace.kind = "restore-failed";
            row.trace.push(trace);
            continue;
          }
          restored = true;
        }
        // The control is looked for up to three times. A page that has just been
        // restored re-mounts in waves, and a control that is present in the DOM
        // but still zero-sized is skipped by enumerate() -- five of ten controls
        // on /replay were lost to a single attempt. Each retry is recorded, so a
        // control that only appears on the third look is visible as such in the
        // data rather than being silently dropped.
        let before = null;
        let match = null;
        let attempts = 0;
        for (const waitMs of [0, 2000, 4000]) {
          if (waitMs) await sleep(waitMs);
          attempts += 1;
          if (!before) before = await snapshot(page);
          const fresh = await enumerate(page);
          // Two controls with the same name (the four "Choose file…" pickers on
          // /kyc) used to resolve to the first one every time, so three real
          // controls were never clicked and four rows described one button. The
          // enumeration index is kept when the fresh DOM still has the same
          // control there, which makes the duplicate rows genuinely distinct.
          match =
            fresh.find((f) => f.idx === c.idx && f.label === c.label && f.tag === c.tag) ??
            fresh.find((f) => f.label === c.label && f.tag === c.tag) ??
            fresh.find((f) => f.label === c.label) ??
            fresh.find((f) => c.href && f.href === c.href) ??
            fresh.find((f) => f.label.slice(0, 24) === c.label.slice(0, 24) && f.tag === c.tag);
          if (match) break;
        }
        trace.attempts = attempts;
        before = before ?? (await snapshot(page));
        // A control that cannot be found again is a COVERAGE loss, never a
        // result: record it so the denominator stays honest rather than letting
        // `continue` make the page look like it had fewer controls.
        if (!match) {
          row.skipped.push({ label: c.label, tag: c.tag, href: c.href,
                             reason: restored ? "absent-after-restore" : "absent-on-re-enumerate" });
          trace.kind = "no-match";
          row.trace.push(trace);
          continue;
        }

        reqs = [];
        const clicked = await clickByIndex(page, match.idx, match.ord, match.label, match.tag);
        if (!clicked) {
          row.skipped.push({ label: c.label, tag: c.tag, href: c.href, reason: "click-target-missing" });
          trace.kind = "no-click-target";
          row.trace.push(trace);
          continue;
        }
        await sleep(CLICK_WAIT_MS);
        const after = await snapshot(page);
        // A second reading 1.5 s later separates "the click navigated" from "the
        // click navigated and the app bounced the user back", which the two
        // endpoint readings cannot tell apart.
        await sleep(1500);
        const after2 = await snapshot(page);

        trace.kind = "clicked";
        trace.clicked_label = clicked.label;
        trace.path_after = after.path;
        trace.path_after2 = after2.path;
        row.trace.push(trace);
        row.clicks.push({
          label: c.label,
          tag: c.tag,
          href: c.href,
          restored,
          entered_from: here,
          clicked_tag: clicked.tag,
          clicked_label: clicked.label,
          clicked_href: clicked.href,
          clicked_cls: clicked.cls,
          opens_new_tab: clicked.opens_new_tab,
          absolute_href: clicked.absolute_href,
          already_in_state: clicked.already_in_state,
          clicked_index: clicked.raw_index,
          clicked_in_main: clicked.in_main,
          label_matches_click: clicked.label === c.label,
          path_after2: after2.path,
          late_bounce: after2.path !== after.path,
          left_page: after.path !== before.path,
          to_path: after.path !== before.path ? after.path : null,
          text_changed: after.text !== before.text,
          fields_changed: after.fields_sig !== before.fields_sig,
          char_delta: after.text.length - before.text.length,
          body_char_delta: after.body_chars - before.body_chars,
          node_delta: after.nodes - before.nodes,
          dialogs_delta: after.dialogs_doc - before.dialogs_doc,
          dialogs_main_delta: after.dialogs - before.dialogs,
          rows_delta: after.rows - before.rows,
          canvases_delta: after.canvases - before.canvases,
          aria_expanded_after: after.expanded,
          toggle_changed: after.state_sig !== before.state_sig,
          click_reqs: [...new Set(reqs)],
          reqs_are_idle_only: JSON.stringify([...new Set(reqs)].sort()) === JSON.stringify([...idleReqs].sort()),
        });
      }
      row.control_count = controls.length;
      // True if a click navigated away: restore for the next page. (Page is
      // closed per route, so this only matters for reporting.)
    } catch (err) {
      row.error = String(err).slice(0, 300);
    } finally {
      page.off("request", onReq);
      await page.close().catch(() => {});
    }

    results.pages.push(row);
    writeFileSync(outPath, JSON.stringify(results, null, 2));
    const away = row.clicks.filter((c) => c.left_page).length;
    const noop = row.clicks.filter((c) => !c.left_page && !c.text_changed).length;
    const inplace = row.clicks.filter((c) => !c.left_page && c.text_changed).length;
    console.log(`  ${route.padEnd(24)} controls=${String(row.control_count ?? "-").padStart(2)} clicks=${String(row.clicks.length).padStart(2)}  in-place=${inplace} away=${away} no-visible-result=${noop} skipped=${row.skipped?.length ?? 0} relogins=${row.session_recoveries ?? 0}${row.logged_out_on_entry ? " LOGGED-OUT-ON-ENTRY" : ""}`);
  }

  results.session_recoveries = results.pages.reduce((n, p) => n + (p.session_recoveries ?? 0), 0);
  results.routes_logged_out_on_entry = results.pages.filter((p) => p.logged_out_on_entry).map((p) => p.route);
  results.finishedAt = new Date().toISOString();
  writeFileSync(outPath, JSON.stringify(results, null, 2));
  await browser.close();
  console.log(`\nwrote ${outPath} — ${results.pages.length} pages`);
}

main().catch((e) => {
  console.error("FATAL", e);
  process.exit(1);
});
