# DENSITY phase 1 — visual check of the approved token change

Date: 2026-10-29. Commit under review: `6d139f9` (style(density): page-level literal font sizes move to the approved tokens).

## What changed

Fifteen inline `fontSize` literals in five page-level style objects now read the owner-approved nearest token (9→`--fs-micro`, 14→`--fs-body`, 16→`--fs-value`, 18→`--fs-title`, 20/22→`--fs-head`). Files: `Dashboard.tsx`, `PropFirmTracker.tsx`, `WalkForward.tsx`, `TCADashboard.tsx`, `CustomIndicators.tsx`. Chart-bot components are untouched: their numeric literals feed chart option objects and must stay numeric.

## How it was checked

Two Vite dev servers, one serving the parent commit (`19f633a`) and one serving `6d139f9`. A headless Chromium (Playwright) loaded each gated page at 1280×900, with the same session and the same answers to every `/api` call, so the only difference between the two renders is the CSS. Animations were frozen before capture. Pixel comparison used pixelmatch with threshold 0.

The session was established by seeding the persisted auth store and answering `/api/auth/refresh`, `/api/auth/me` and `/api/auth/csrf-token` in the browser. No repository code was changed for the check. Each capture records its final URL, and the run fails if a page lands on `/login`.

## Results

| Route | Pixels differing | Notes |
|---|---|---|
| `/dashboard` | 214,467 | Header (y<100) and sidebar: 0 differing pixels. All differences are in the main content area. |
| `/prop-firm` | 1,156 | |
| `/walk-forward` | 1,154 | |
| `/tca` | 2,007 | |
| `/indicators` | 37,192 | |

Control: the same code captured twice gives 0 differing pixels (checked on `/dashboard` and `/prop-firm`), so the harness is deterministic and the differences above are caused by the change.

Visual review: the after-render of `/dashboard` renders fully and authenticated. The stat cards, equity panel, positions and signals panels are intact, with no clipping or overflow seen.

## What this does not establish

- The check covers the empty-data state the backend returned to the harness. Pages with real data (positions, prices, signals) were not compared.
- Only `/dashboard` was reviewed by eye. The other four pages were compared numerically, not inspected.
- DENSITY-CANNOT-REACH stays OPEN. About 1,045 spacing values and 184 inline font sizes still need decisions, and the chart-bot components need a chart-aware review.

## Correction: which tier the change was measured against

The approved mapping was chosen against the `:root` tier, which is `promax`. Data pages do not render in that tier by default. `PageSurface` stamps `data-density="ultra"` on them, and in that tier the tokens are smaller: `--fs-micro` 10px, `--fs-body` 12px, `--fs-value` 13.5px, `--fs-title` 15px, `--fs-head` 19px (root: 10.5, 13, 15, 17, 21).

So at the default density on data pages, the changed sites render as follows against their old literals: 14px becomes 12px, 16px becomes 13.5px, 18px becomes 15px, 22px becomes 19px, and 9px becomes 10px. That is a shift of 1–3px, larger than the "1–4px" wording above implies for every site. The pixel counts in the table are the measured effect and stand as recorded.

The same check found that a root-tier substitution is not zero-pixel on data pages. `--gap-grid` is 10px at the root tier but 7px in `ultra`, so the grid-gap substitution considered during this check was reverted and is not committed.

## Follow-up: dashboard margin and gap tokens (verified, zero-pixel)

This section records a separate change from the phase-1 numbers above. It replaces 16 numeric `margin*` and `gap` values in `frontend/src/pages/Dashboard.tsx` (13 margins, 3 gaps) with `var(--sp-5)` (12px) and `var(--sp-6)` (16px). Those tokens equal the literals they replace, but only inside the `ultra` tier. A probe of the authenticated `/dashboard` confirmed the container is stamped `ultra`, with `--sp-5` = 12px and `--sp-6` = 16px.

- Authenticated before/after render at 1280×900 (`/dashboard`, `/api` answered identically): **0 differing pixels**.
- Screenshots were read before accepting the number. Both show the authenticated dashboard, not the login page.
- Coverage limit: the harness renders the dashboard with no live data, so grids that only fill with data are not in view. Equality of the token values is what covers those sites.
- `npx tsc --noEmit`: exit 0. `npx vitest run`: 255 files, 3,470 tests pass.

Other page families are not covered by this section. Only `/dashboard` was re-checked.

## Visual review: /indicators (phase 1, re-measured)

Re-run on 2026-10-29 with full-page captures (1280×900, authenticated, mocked `/api`), before = `19f633a`, after = `6b3e253`:

| Route | Pixels differing (full page) | Stamp | Review |
|---|---|---|---|
| `/prop-firm` | 658 | none (root tier) | not yet read |
| `/walk-forward` | 640 | none (root tier) | not yet read |
| `/tca` | 2,007 | ultra | not yet read |
| `/indicators` | 37,192 | ultra | read, see below |

The `/prop-firm` and `/walk-forward` counts differ from the table above (1,156 and 1,154). The capture method differs (full page here), so the table above is kept as recorded, not overwritten.

`/indicators` review: the after-render is tighter. The Preview button is shorter, the "Save as" input and labels use smaller type, and the lower content shifts up. Nothing is clipped, overlapped, or unreadable, and the layout holds. The change is visible, so it is a deliberate density effect, not a zero-pixel one.

## Correction and visual review: /prop-firm (phase 1)

The earlier `/prop-firm` count (658, then 860 in a second run) is void. In both trees the page rendered its error boundary ("Cannot read properties of undefined (reading 'toLocaleString')") because the harness returned `[]` for `GET /api/risk/prop-firm-status`, which the page reads as an object. The difference was only the stack-trace URLs. The harness now returns a status object shaped like `PropFirmStatus`.

With that fixed, before = `19f633a` and after = `6b3e253` (1280×900, full page, authenticated): **119,932 differing pixels**. Both trees render the real content, so this is a valid comparison.

Review: the after-render stays intact, with no clipping or overlap, and the layout holds. It is visibly tighter. Notable points:
- The AI banner message ("AI: Within limits.") is clearly smaller and lower-contrast on the green background. This is the item to check for legibility.
- The equity figures, the card padding, and the progress-bar rows shrink.

This is a visible density effect, not a regression in function. The banner legibility point is open.

Still not read: `/walk-forward` and `/tca` (re-measured here as 844 and 2,007; `/walk-forward` is root tier, not stamped).

## Visual reviews: /walk-forward and /tca (phase 1)

Same harness and tree pair as above. The earlier `/walk-forward` count (640) is also void. Both trees crashed on `folds.forEach` because the harness returned `[]` for `GET /api/backtesting/walk-forward/latest`. The harness now returns a one-fold result. With that fixed, the difference is **24,500 pixels** (full page, root tier, valid render).

- `/walk-forward` review: the after-render is intact, with no clipping or overlap, and the layout holds. It is visibly tighter. The section headings are smaller, the fold table rows are shorter, and the header controls shrink. The "0.6%" accuracy and win-rate values come from the mock data, not from the change.
- `/tca` review (2,007 pixels, ultra tier): before and after are nearly identical. The only visible differences are small, in the filter dropdown widths and the card spacing. No clipping or overlap. No visible regression.

Status after this pass: all three phase-1 routes (`/prop-firm`, `/walk-forward`, `/tca`) and `/indicators` have been read. Each is intact and has no clipping. The change is visibly tighter on all four. The open point is legibility of the small AI-banner text on `/prop-firm`.

DENSITY is still not closed. The non-chart migration beyond phase 1 has not started, and the per-family reviews above cover only the phase-1 sites.

## Phase 2, family 1: TCADashboard (spacing, ultra tier)

Mapping, nearest ultra-tier token for each plain numeric spacing literal (`gap`, `margin*`, `padding*` in style objects):

| Literal | Token (ultra value) | Shift | Sites |
|---|---|---|---|
| 2 | `--pad-chip-y` (2) | 0 | 1 |
| 4 | `--pad-row` (5) | +1 | 2 |
| 6 | `--pad-chip-x` (6) | 0 | 2 |
| 8 | `--sp-4` (9) | +1 | 4 |
| 10 | `--pad-card` (10) | 0 | 1 |
| 12 | `--sp-5` (12) | 0 | 3 |
| 16 | `--sp-6` (16) | 0 | 3 |

Result: `frontend/src/pages/TCADashboard.tsx`, 16 sites. `tsc --noEmit` exit 0. Authenticated `/tca` before (`c70a6a6`) vs after: **7,054 differing pixels**, all from the two 1px shifts. Review: the layout holds. The header buttons and filter dropdowns sit 1px apart, and there is no clipping, overlap, or text change. Accepted.

Not changed in this family: a string `padding: '12px 16px'` (not a numeric literal; left for a later pass).

## Owner decision: /prop-firm AI banner restored

Decision (owner, recommended option taken): restore the original size of the AI banner text only. The banner style `s.banner` (used once, at `PropFirmTracker.tsx`) returns from `var(--fs-body)` (12px on ultra) to its original 14px. Every other phase-1 token on the page stays as it is.

Measured against the committed tree (`26c90a3`, banner at the token size): 75,765 differing pixels. The bulk is a vertical shift of about 5px below the banner, which is the expected effect of a larger line box. Review: the banner text is clearly larger and legible on the green background, with no clipping. The rest of the page is unchanged apart from that shift. Accepted.

## Phase 2, family 2: CustomIndicators (spacing, ultra tier)

Same rule as TCADashboard: exact or 1px nearest ultra token only. 19 sites map: 8 → `--sp-4` (9, +1), 6 → `--pad-chip-x` (6), 12 → `--sp-5` (12), 16 → `--sp-6` (16). Five sites are deliberately left: 20 (×3), 24 (×1), 32 (×1). The ultra tier has no token within 1px of those values, so nearest-token would move them 4px or more. They need the owner's spacing-scale decision.

`tsc --noEmit` exit 0. Authenticated `/indicators` before (`71989f7`) vs after: **24,306 differing pixels**, all from 1px shifts. Review: the header buttons and Preview spacing sit 1px apart, nothing is clipped, and the text is unchanged. Accepted.

## Owner decision: spacing scale extended (20, 24, 32px)

Decision (owner, recommended option): add three exact-value spacing steps as root-tier tokens, `--space-20` (20px), `--space-24` (24px), `--space-32` (32px). They are new names, because `--sp-7` and `--sp-8` already exist with different values (28px and 40px). The five literals left in `CustomIndicators` (20 ×3, 24, 32) now use them.

Zero-change check: authenticated `/indicators`, before = `796aa0e`, after = working tree: **0 differing pixels**. The token addition changes nothing visually, as expected for exact values. `tsc --noEmit` exit 0.

## Owner decision: spacing is fixed px, not tier-dependent

Decision (owner): spacing stays the same for every user, whatever their density preference. Tier tokens are not used for spacing. Reason: a user who picks comfortable or promax on a non-ULTRA page would otherwise see different spacing from the default.

Changes:
- `frontend/src/index.css` (`:root`): a fixed-px scale, `--space-N: Npx`, for every literal value used in gap, margin, and padding style keys (1–64px). The tier blocks do not redefine these.
- `frontend/src/pages/*.tsx`: 2,462 numeric `gap`/`margin*`/`padding*` literals in 112 files now read `var(--space-N)`. Zero stays `0`.
- `TCADashboard.tsx`, `CustomIndicators.tsx`, `Dashboard.tsx`: restored to their pre-DENSITY state first. Their earlier ultra-tier token swaps (which moved 4→5, 8→9 and similar) are reverted, so every site keeps its original pixel value.

Verification: `tsc --noEmit` exit 0. Authenticated render sweep, before = `71989f7` (pre-DENSITY spacing), after = working tree, 13 routes (`/dashboard`, `/tca`, `/indicators`, `/prop-firm`, `/walk-forward`, `/portfolio`, `/trade`, `/orders`, `/journal`, `/alerts`, `/watchlist`, `/ai-core`, `/docs`): 12 with 0 differing pixels, and `/alerts` with 1 differing pixel (a single-pixel artifact, not a layout change). No error boundaries.

Scope note: the sweep samples 13 routes. Pages outside it are covered by the typecheck and by the exact-value construction, not by a render. Font sizes are not in this change.

## Spacing literals in shared (non-chart) components

Scope: `frontend/src/components/**`, `hub/**`, `features/**` and other non-page `.ts(x)` files, excluding chart-named files (`chart`, `candle`, `equity`, `nuclear`, `sparkline`, `plot`, `heatmap`, `bot`) and tests. 43 files, 331 sites moved to `var(--space-N)`. `components/QRCode.tsx` is excluded: the QR library reads `margin` as a number, and the typecheck caught it. Chart-named files (190 sites) are left for the chart-aware review.

`tsc --noEmit` exit 0.

Authenticated render sweep, before = `2027514`, after = working tree, 12 routes:
- 0 differing pixels: `/dashboard`, `/signals`, `/watchlist`, `/ai-core`, `/sub-accounts`, `/analytics`, `/marketplace`.
- 1 pixel: `/alerts`, `/community` (single-pixel artifacts).
- `/wallet`: 1,879 pixels, all from the top feed banner, which read "Connecting to live feed…" in one capture and "No live broker feed…" in the other. Layout is identical. This is timing, not the change.
- `/elite`: 1,880 pixels, same top-banner cause (not reviewed separately).
- `/system-status`: crashes in both trees ("Cannot read properties of undefined (reading 'state')" at `StatusPage.tsx`). The difference is the stack-trace hash only. **Pre-existing bug**, not caused by this change, and not fixed here.

## Fix: /system-status crash on an incomplete feed payload

Cause: `StatusPage.tsx` rendered the feed block on `feedOutage &&`. An empty or partial response is still truthy, so the block read `feedOutage.health.state` on `undefined` and the whole page failed ("Cannot read properties of undefined (reading 'state')").

Fix: the guard is now `feedOutage?.health && feedOutage?.queue`, the two fields the block reads. TypeScript narrows the type inside the block. `tsc --noEmit` exit 0.

Verification, before = `65aaa66`, after = working tree:
- Incomplete payload (`[]` for `/data-layer/feed-status`): before crashes; after renders the page (screenshot read).
- Complete payload: **0 differing pixels**, no error boundary. Valid rendering is unchanged.

Noted, not fixed here (mock-driven when the status endpoints return `[]`): the status card shows "Checked: Invalid Date", and the provider line shows "gold: undefined". Both appear only when the backend payload is incomplete, and they should get the same guard treatment in a follow-up.

## Fix: status-card gaps (invalid timestamp, undefined provider status)

- `fmtTime` returns `—` for a missing or malformed timestamp, not "Invalid Date".
- A provider entry with no `status` renders "not configured", not "undefined". The filter uses `provider?.configured`.

`tsc --noEmit` exit 0. Verification, before = `1be676a`, after = working tree:
- Incomplete status payload (`[]`): 228 differing pixels. These are the two intended text changes.
- Complete feed payload, status endpoint still `[]`: 465 differing pixels. The diff image shows only the same two spots ("Checked" and the provider line), because the status endpoint is still empty in both trees. Earlier the 0-pixel result compared two trees that both had these strings, so it could not show this change.

## Chart-named files: spacing to `var(--space-N)` tokens

19 chart-named files (`features/chart-bot/components/*`, `components/charts/*`, `LineChart.tsx`). 190 `gap` / `margin*` / `padding*` numeric literals replaced with the fixed-px root tokens (`--space-1` … `--space-64`), matching the page sweep in `2027514`. The mapping is exact to the literal px, so the spacing does not follow the density tier (owner decision: `fixed_px`).

`tsc --noEmit` exit 0. Visual check vs `5a433a6`, authenticated harness:
- `/ai-chart`, `/trading-terminal`, `/correlation`: 0 differing pixels.

## Fix: `/geopolitical` and `/nuclear` crash on the list-field reads in `GeopoliticalPanel`

`GeopoliticalPanel.tsx` read `.slice` / `.length` on `key_events`, `high_risk_regions`, and `trading_recommendations` without a guard. A `withListDefaults` helper, applied inside the `geoAssessment` `queryFn`, now defaults those three list fields to `[]` once. Every read below is safe without a per-field guard.

Root cause of the crash in the harness: the mock returned `[]` for object endpoints (`/news/geopolitical/assessment`, `/news/geopolitical/world-monitor`). The harness now returns full typed payloads for those endpoints, matching `GeopoliticalAssessment` and `WorldMonitorViews`. With typed mocks, the baseline also renders cleanly. The panel guards are defensive only.

`tsc --noEmit` exit 0. Visual check vs `5a433a6`, typed mocks:
- `/geopolitical`: 0 differing pixels, no error boundary. Screenshot read (risk card, World Monitor panel, and links all render).
- `/nuclear`: 0 differing pixels, no error boundary.

## Font-size literals outside `pages/`: `var(--fs-*)` tokens

`fontSize: <number>` outside `pages/` was 77 sites in 20 files. `scripts/frontend_size_codemod.py` reports zero for these files because every one of them sits in a chart-named file and the codemod skips declarations it cannot prove are CSS (the same rule that protects canvas text). None of these files reads a canvas `font` at all (checked), so all of them are DOM styles and the rule was not protecting anything here.

76 sites migrated by nearest token. The mapping is the one the ratchet and the codemod already use, so a value lands on the closest step and not on a convenience:

| literal | token | base size | sites |
|---|---|---|---|
| 7, 8, 9, 9.5, 10 | `--fs-micro` | 10.5px | 50 |
| 11, 12 | `--fs-label` | 11.5px | 15 |
| 12.5, 13, 14 | `--fs-body` | 13px | 7 |
| 15 | `--fs-value` | 15px | 1 |
| 18 | `--fs-title` | 17px | 1 |
| 20, 22 | `--fs-head` | 21px | 2 |

One site was left: `NuclearAlertOverlay.tsx:221` `fontSize: 32` sizes a glyph, which the type scale explicitly does not cover.

Three sites were canvas options, not DOM styles, and the typecheck caught them (`string` is not assignable to `number` in `lightweight-charts`): `CoreChart.tsx:258`, `NuclearCandleChart.tsx:134`, `NuclearEquityPanel.tsx:87`. A new `canvasPx('var(--fs-label)', 11.5)` in `frontend/src/features/chart-bot/utils/design-tokens.ts` resolves a token to its computed pixel size, so canvas text follows the density tier too instead of freezing at one number. It falls back to the promax value when there is no DOM.

`tsc --noEmit` exit 0.

Visual check, before = `e41f020`, after = working tree, both trees authenticated against the same typed mocks:
- `/ai-chart` (chart bot mounts; 7 canvases): 15,725 differing pixels. The diff is text reflow from 8px→10.5px and 12px→11.5px in the AI-bot panel, signal feed and chart chrome. No layout break, no clipping (overflow scan: 0 on both sides).
- `/nuclear`: 1,986 pixels, text only.
- `/intelligence`: baseline crashes (error boundary); working tree renders the full page.
- `/pnl`: baseline crashes (error boundary); working tree renders the full page.

## Fix: /pnl and /intelligence blanked the page on a partial payload

Found by the visual pass above, not by a report. Both are the same defect shape as `/system-status` in `5a433a6`: a formatter or a list read reached a value the payload did not have, and the error boundary took the whole page.

- `PnLDashboard.tsx`: `fmtUSD` and `fmtNum` render `—` for a non-finite value. The drawdown, trade-log and open-positions queries normalise to an array (trade log accepts `{items: [...]}`); the equity query already did this and the others had been missed.
- `MlSafetyStrip.tsx`: a `num()` helper renders every figure on the strip, so one absent number no longer throws. `predict_count` renders `—` when absent.

Neither crash can come from the shipped backend: `api/ml.py` always sends `predict_count`, and the equity endpoint already had its guard. They are only reachable when a response is partial, which is exactly the case that used to blank the page. In the harness, the baseline shows the error boundary and the working tree renders.

## Review: /walk-forward and /tca

Both are ultra data pages and were on the outstanding list.

- `/tca`: **0 differing pixels** against `e41f020`. Read, not just counted: the page renders the metric row, broker and session panels, and the empty-fills state, unchanged.
- `/walk-forward`: the baseline **crashed** (error boundary, "Cannot read properties of undefined (reading 'forEach')"). The working tree renders the metric cards, the fold-equity panel and the fold table. So this route has no pixel comparison to make until the crash is fixed, which is below.

### Fix: /walk-forward blanked the page when the result has no folds

`WalkForward.tsx` guards `data.folds` in five places and passes `data.folds` straight to `<EquityChart>` in a sixth. When the payload has no `folds` list the chart effect calls `.forEach` on `undefined` and the error boundary takes the page — including the "no results yet" copy that exists to explain exactly this state.

Fixed at the state boundary: the fetch normalises `folds` to an array once, and the chart call also defaults. `tsc --noEmit` exit 0. Before: error boundary. After: page renders, empty state shown.

This and the `/pnl` and `/intelligence` fixes are one class: **a payload field the render assumes, reached by a response that does not carry it.** All three were invisible until a partial payload was served, which is why the visual pass is what found them and the typecheck could not — the declared response types say the fields are always there.

## Sweep: every route rendered against a partial payload

Fixing `/pnl`, `/intelligence` and `/walk-forward` one at a time was the slow way, so the last step was to render **all 87 authenticated routes** on the working tree with the same partial-payload mocks and list every one that reaches an error boundary. 5 of 87 crashed. All 5 are fixed, and the sweep now returns 0 (run twice, plus the route subset re-checked after each fix).

| route | what it threw | cause |
|---|---|---|
| `/transparency` | `Cannot convert undefined or null to object` | `data?.entries ?? []` — see below |
| `/admin` | `undefined.toLocaleString()` | three KPI values read straight off the overview |
| `/prop-firm` | `undefined.toLocaleString()`, then `undefined.toFixed()` | equity cards and limit bars |
| `/support` | `undefined.length` | `data?.tickets.length` — the payload had no `tickets` envelope |
| `/support-console` | `undefined.length` | same, on the agent queue |

### The `/transparency` one is worth naming

`setAudit(a.value.data?.entries ?? [])` looks guarded and is not. When the endpoint answers with a **bare list**, `data.entries` is not `undefined` — it is `Array.prototype.entries`, a function. `??` passes it through, `setAudit` stores a function, and React treats a function passed to a state setter as an updater, so it calls it and throws inside the reducer. Optional chaining only protects the case where `data` is null, which is not the case that happens. The fix checks `Array.isArray` on the field, which is what every other normalised query in this codebase already does.

Only one site in the app had this exact shape (searched for `?.<arrayMethod> ??`); the rest were missing-envelope and missing-number reads.

`tsc --noEmit` exit 0.

### What this says about the rest

Five pages could be blanked by a response that is merely incomplete, and none of them was found by the typecheck, the ratchet, or a bug report — the declared response types say every field is always present, so nothing local could disagree. Three of the five were pages the density work had already touched and reviewed, which is why the review is now a sweep rather than a per-page read.

Not fixed here: the pages still *render* with a partial payload rather than reporting it. A missing figure shows `—` and a missing list shows the empty state, so a genuinely broken response looks like a quiet account. That is the honest behaviour today and it is one step better than a blank page, but it is not the same as surfacing the failure.

## Ratchet banked

`scripts/frontend_size_ratchet.py --check` **failed** after the font-size pass, and correctly: 19 files reached zero unreachable sizes and were still listed in `docs/FRONTEND_SIZE_DEBT.json`. An entry at zero is how a ratchet stops ratcheting. `--adopt` banked the progress:

- `_total` 1244 → **1154**
- inline `fontSize` sites 199 → **109**
- numeric spacing utilities unchanged at 1045 (the spacing sweeps moved literals to `var(--space-N)`, which this counter does not measure; that is a gap in the ratchet, not progress in it)
- four files left the record entirely: `EmptyState`, `FixApprovalQueue`, `ModelHealthWorkspace`, `VisualIntelligenceWorkspaces`

`--check` now exits 0 at baseline 1154. The 29 remaining sites beyond the type scale are icons at `1em`, not type.
