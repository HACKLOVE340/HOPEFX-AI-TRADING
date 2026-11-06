# Frontend audit — 2026-10-09

**Scope.** The owner's complaint, verbatim in spirit: pages display data but do
not *extend* — items that should open into full detail do not; whole pages are
display-only; the design reads immature. This audit measures that complaint
across every routed page and panel, with file:line evidence, per the method in
`docs/FRONTEND_AUDIT_PLAYBOOK.md` (demand evidence, rank by consequence, end
with what was not checked). Skills applied: `hopefx-dead-controls` (execute,
don't read), `frontend-design`, `ui-ux-pro-max`, `codebase-audit`.

**New standing gate.** `scripts/frontend_drilldown_ratchet.py` (debt file
`docs/FRONTEND_DRILLDOWN_DEBT.json`) now measures "lists rendered without any
drill-down affordance". Baseline adopted 2026-10-09: **9 display-only,
3 thin**. The number may only fall.

---

## 0. Measured baseline (today, from the repo's own tools)

| Measure | Value | Verdict |
|---|---|---|
| Colour literals | **3,553** across 190 files (baseline 3,546) | **+7 — ratchet violated** |
| Unreachable sizes | 1,805 (baseline 1,806) | 2 retired, **not banked** (`--adopt`) |
| Emoji as icons | 0 (baseline 0) | holds |
| Pages on PageShell | 61 of 62 (`/terminal` off by owner decision) | holds |
| Live-data reachability | 70 of 73 pages; 3 static **by design** (Docs, Privacy, Terms) | holds |
| Correction register | doc says OPEN 1 · measured **OPEN 4** | **doc stale — regenerate** |
| Routes vs page files | **94** `<Route` vs **76** page files | reconcile (F10) |
| Drill-down debt | 9 display-only · 3 thin · 1 false positive (Hub) | **new gate** |

---

## 1. Findings, ranked by what costs the user most

### FA-01 · HIGH — News never extends in-app (the owner's exact example)
`frontend/src/pages/NewsSentiment.tsx` rendered each article as an external
anchor plus headline + `summary`; the richer fields the backend sends and the
frontend types — `source`, `published_at`, `sentiment`, `impact`,
`nuclear_score` (interface line 19–21, `news/providers.py:186`) — were never
shown, and nothing expanded in-app: clicking a story left the platform.
The page's only other control was **Refresh** (line 67).
**Fixed 2026-10-09 (build phase):** each article is now an expandable card
(aria-expanded) revealing source / published / sentiment / impact / nuclear
score in a detail grid, with the external "Read at source" link kept.

### FA-02 · HIGH — The most tappable thing on screen is inert: live price rows
`frontend/src/components/panels/LivePriceTicker.tsx` — **0** onClick / Link /
navigate in the file. Users see XAU/USD ticking and tapping it does nothing.
**Extend:** row click → `/trade?symbol=…` (or the chart page) with the symbol
preselected; hover/focus affordance + keyboard reachable (a11y).

### FA-03 · HIGH — Intelligence surfaces are display-only
`components/intelligence/SignalIntelligenceCard.tsx` (2 lists, 0 affordances),
`SignalDistribution.tsx` (5 lists, 0), `ModelHealthWorkspace.tsx` (6 lists, 0).
Contrast with `components/panels/LiveSignalFeed.tsx`, which does it right:
clickable `SignalCard` → detail modal → `Place Trade`
(`LiveSignalFeed.tsx:180–192, 37`). **Extend:** reuse that modal pattern for
every signal surface; model-health rows open the model's detail workspace.

### FA-04 · MED — Market microstructure panels show but don't open
`panels/MicrostructurePanel.tsx` (2 lists, 0) and `panels/OrderBookDepth.tsx`
(3 lists, 0). **Extend:** depth-level click → prefill order ticket price;
microstructure row click → explanation popover (spread/volume/imbalance
defined in plain words, per `frontend-design` copy rules).

### FA-05 · MED — Superadmin fill history has no row drill-in
`pages/superadmin/EngineFillHistory.tsx` (3 lists, 0). **Extend:** row
expansion with the fill's request/response timeline and slippage vs quote.

### FA-06 · MED — "Thin" pages: many lists, one affordance
`pages/Observability.tsx`, `pages/Transparency.tsx`,
`panels/OrchestratorHealthGrid.tsx`. **Extend:** every row that names a
component links to that component's detail (trace, logs, health history).

### FA-07 · MED — Settings accessibility section renders options it cannot set
`pages/settings/AccessibilitySection.tsx` (1 list, 0 affordances). If the rows
are the accessibility controls themselves, they are dead controls in the
`hopefx-dead-controls` shape — a settings page whose settings do not act.
**Extend/fix:** each row becomes a real toggle with persisted preference.

### FA-08 · MED — Colour ratchet grew (+7 literals)
`frontend_colour_ratchet.py` measures 3,553 against a 3,546 baseline. The
repo rule is *may only fall*. **Fix:** locate the seven new literals in the
redesign phase and tokenise them; bank with the ratchet's own tooling.

### FA-09 · LOW — Correction register document is stale
Measured OPEN 4 vs documented OPEN 1. Repo rule: the command is right, the doc
is stale — regenerate with `python scripts/correction_register.py --write`.

### FA-10 · LOW — Size progress not banked
2 sizes retired since baseline; run `frontend_size_ratchet.py --adopt`.

### FA-11 · INFO — 94 routes vs 76 page files (F10 duplication)
Known families: `Trade` / `Trading` / `TradingDashboard`, `Dashboard` /
`EliteDashboard`, several `*Dashboard`. Backend precedent: every duplicated
pair has already produced a confirmed defect. **Action:** table which route
serves which file; apply fixes to the served one; mark the shadow file with a
redirect or an owner decision — never fix one of a pair silently.

### FA-12 · INFO — Design system reads templated; fails on older WebKit
Current palette is neon-on-terminal (`tailwind.config.ts` `terminal`/`neon`),
the look the owner rejected as "too simple, too common". One `color-mix()`
usage (`frontend/src/index.css:1313`) is exactly the construct older
WebKit-based browsers (the owner's iPad) mis-render — consistent with the
washed-out screenshot the owner shared. **Action:** the approved
Obsidian-&-Gold ultra reskin (tokens only, plain hex/rgba, WCAG ≥4.5:1) plus
the density work below; `color-mix` replaced with pre-computed rgba.

### FA-13 · KEEP — What already extends correctly (do not regress)
- `Dashboard.tsx:840–853` — every `StatCard` drills into the page that explains
  it; inert tiles stay inert divs, not empty tab stops (F187 pattern).
- `Dashboard.tsx:352` — position rows open `/positions/:id`
  (`PositionDetail.tsx` exists).
- `LiveSignalFeed.tsx` — signal detail modal + Place Trade.
- `PageSurface` "Where to next" — no page is a dead end
  (`no_page_is_a_dead_end` test).

---

## 2. Extend matrix (what each surface gains in the rebuild)

| Surface | Gains |
|---|---|
| News | article drawer: full summary, source link, time, sentiment/impact bars |
| Price ticker rows | click → trade/chart with symbol preselected; keyboard reachable |
| Signal cards (all surfaces) | shared detail modal + Place Trade (reuse LiveSignalFeed's) |
| Order book depth | level click prefills ticket price |
| Microstructure | row → plain-language explanation popover |
| Macro calendar | event → detail popover (actual/forecast/previous, history spark) |
| Superadmin tables | row drawer with timeline/logs for the entity |
| Journal / Performance rows | link to the trade's `/positions/:id` |
| Alerts / notifications | deep-link to the page the alert is about |
| Watchlist rows | click → instrument chart; hover shows spread + session change |

Rule for all of it: **nothing removed** — every extension is additive; the
`hopefx-dead-controls` skill governs any control we touch.

## 3. Remediation order (folds into the approved redesign phases)

1. Phase 0: bank FA-09/FA-10, re-baseline ratchets, run this ratchet.
2. Phase 1–2: token reskin + shell (FA-12) — fixes the washed-out rendering.
3. Phase 3: system components gain the extend primitives (Drawer, DetailModal,
   RowLink, Popover) in `components/system/`.
4. Phase 4: apply the extend matrix page-by-page; FA-01…FA-07 close here; each
   close deletes the file's line from `FRONTEND_DRILLDOWN_DEBT.json`.
5. Phase 5: gates — all ratchets (now five) may only fall; `tsc`, `lint`,
   `vitest`, `vite build`; headless-browser runtime pass over every extended
   surface (click it and screenshot the opened detail — the skill's
   "execute, don't read"); then commit per phase.

## 4. What this audit did NOT check (and why)

- The full F1 runtime failure matrix (every route × backend-down/500/silent
  socket/expired token) was not run this session; only the healthy-backend
  path plus code reading. It remains the highest-value follow-up.
- F5 money precision, F8 keyboard operability, F9 tick-driven re-render
  profiling, F11 test-quality sampling: not swept this session.
- The sweep regex can miss affordances passed through child components
  (Hub.tsx proved it). Every `display-only` row is therefore hand-verified
  before its fix lands; the debt file says "measure first, then read".

## Hand-verification of the two rows the drilldown ratchet reported · 2026-10-30

`python scripts/frontend_drilldown_ratchet.py --check` reported two files at baseline zero. Both were read before anything changed.

**`pages/WorkspacePrototype.tsx` — false positive, and the measurement was wrong.** It rendered two `.map(` lists: a workspace tab bar (buttons with `onClick`) and a preview-mode radio group (inputs with `onChange`). The sweep counted `onClick`, `navigate(`, `<Link` and `<a href` but not `onChange`, so a fully interactive radio group read as inert and the file landed in the `thin` bucket at one affordance. The script now counts `onChange`, `onSubmit`, `<select` and `<details`, because a control the user can change extends what is on screen exactly as a click does. The file no longer appears.

**`pages/superadmin/ImproveRoom3D.tsx` — verified summary, not missing drill-down.** It renders two lists: a `<mesh>` per section inside the WebGL canvas (decorative, `aria-hidden`), and a `<ul>` of `RoomSection` records. Each record carries four fields — `id`, `label`, `value`, `tone`, `detail` — and the row renders all of them, `detail` inline. `RoomSectionId` is a closed union of five ids, so the list cannot grow. There is nothing further to open, which is the one case the ratchet's question does not apply to. Banked as accepted debt rather than given an invented affordance.

No affordance was added to either file. Adding a control to satisfy a counter would have made the number move and the product worse.
