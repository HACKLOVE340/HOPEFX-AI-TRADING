# Research notebook — institutional platform design standards

Collected 2026-10-12 to ground the per-page depth comparison (user instruction: *"Research the web for
institutional design, open-source institutional design, layout and page design standards, and compare
every page against them"*). These are the benchmarks the per-page judgments cite. Quotations are from
the sources as fetched; figures are theirs.

---

## 1. Density is the requirement, not a failure

- **Binance** fits **five distinct live data regions on one screen** without any getting lost; the
  clearest lesson in dense-layout discipline. Hard boundaries between regions, one consistent rhythm
  inside each, type sizes chosen for *scanning* rather than reading.
  — [AdminLTE, "7 Trading Dashboard Design Examples Worth Studying 2026"](https://adminlte.io/blog/trading-dashboard-design-examples/)
- "Every dashboard has to balance density against clarity; a trading terminal has to fit five live
  regions on one screen." Same source.
- "The right level of data density depends entirely on who the platform serves. Bloomberg Terminal
  users expect maximum data density, sacrificing whitespace to display complex option chains and
  multiple data feeds on a single screen."
  — [Lollypop, "Trading App Design: Complete Guide to UI, UX & System Architecture (2026)"](https://lollypop.design/blog/2026/june/trading-app-design/)

**Benchmark applied in this audit:** a page that renders a summary sentence where an institutional pod
would render a table + panels + drill-down is under-dense. Pages whose content-scoped captures show
`tables = 0` and `canvases = 0` (see `anatomy/superadmin.json`) are measured against this.

## 2. Colour is reserved for direction — and must clear 4.5:1

- "Red and green are reserved almost entirely for direction … Because the rest of the interface is
  near-monochrome on a dark surface, those two colours stay legible even at the small type sizes the
  density forces." — AdminLTE (above)
- "Trading platforms must meet **WCAG 2.1 AA** accessibility standards, maintaining a minimum
  **4.5:1 contrast ratio across all trading data, typography, and interactive elements**." — Lollypop
  (above). This is the standard F-38 measures the theme tokens against.
- "Colour is never the only signal." — [Ed Chen, "Institutional Finance Design System"](https://edwson.com/design-system-showcase.html)

## 3. Drill-down / progressive disclosure is the core interaction

- "Start with a high-level overview and allow users to drill down into more detailed data as needed."
  — [DesignStudioUIUX, Dashboard UI Design Guide 2026](https://www.designstudiouiux.com/blog/dashboard-ui-design-guide/)
- "Use expandable panels to display additional details … drills, filters, and other such interactive
  features" and "Granular data only gets queried when a user deliberately reaches for it."
  — [AufaitUX, Dashboard Design Guide 2026](https://www.aufaitux.com/blog/dashboard-design-examples-inspiration-best-practices/)
- "Features like filters, drill-down capabilities, and custom views allow users to explore the data
  at their own pace." — [UXPin, Dashboard Design Principles](https://www.uxpin.com/studio/blog/dashboard-design-principles/)

**Benchmark applied:** the corrected drill-down run's "0 of 48 clicks opened a record's detail view"
is judged against "drill-down is the core interaction", not against a stylistic preference.

## 4. The institutional reference layout (what a desk/pod surface contains)

- **Fortress (institutional template)** opens on a **pinned header strip**: assets under management,
  daily P&L, **value at risk at 95 % confidence**, open order count — "the four numbers a desk head
  needs continuously, always in the same place" — as a *header strip rather than cards*.
- Beneath it, **all panels are comparative rather than absolute**: P&L **stacked by desk** (so
  contribution per business line is visible), the Treasury yield curve plotted **against the same
  curve a year earlier**, and **risk vs return as a scatter with each strategy's dot sized by its
  allocation** — "three variables at once, the most information-dense idea in this list".
- Navigation surfaces outstanding obligations: **a pending-items badge on compliance** — "if you are
  building for regulated finance, that badge is the pattern to copy".
  — AdminLTE (above)

**Benchmark applied:** HOPEFX `/trade`, `/portfolio`, `/dashboard`, `/reliability`, `/operations` are
compared against this: pinned KPI strip, comparative panels (vs benchmark/prior period), desk/book
attribution, and obligation badges (KYC, 2FA, unsettled items).

## 5. Density modes are a token-system concern

- One component set, **three densities**: HD for terminals (row-height 28px, font 12px), MD for
  dashboards (40px / 14px), LD for client portals (52px / 16px); "one token system, three information
  densities, zero component duplication". Order entry is **keyboard-first**: "every field reachable
  without a mouse, shortcuts for size presets, Enter is never bound to SEND without explicit arming."
  — Ed Chen (above). HOPEFX already has `[data-density]` tiers with a ten-step type scale
  (`design_tokens.test.ts` asserts ordering) — the missing half is *row-height/control* density and
  keyboard-first order entry.

## 6. Make the dangerous action structurally hard

- **OKX** renders buy and sell forms **side by side, never a toggle** — "a trader can never be
  confused about which side they are submitting … a layout decision doing the work a confirmation
  dialog usually does badly". — AdminLTE (above)

**Benchmark applied:** HOPEFX `/trade` order entry is a single form (6 of 73 source-level order-entry
features present in `/pages/Trading.tsx`) — measured against "separate in space the two actions with
asymmetric consequences".

## 7. Command-first surfaces for power users

- The ⌘K **command palette** is "the gold standard for power-user interfaces"; split-panel layouts
  with "every action reachable via keyboard shortcut" (Superhuman pattern). — [Gummble, Best Finance
  App Designs 2026](https://gummble.com/blog/best-finance-app-designs-2026)
- Progressive disclosure serves distinct roles from one product: casual layer, active-trader layer,
  API/data layer for institutional users — "no single user is forced through an interface designed
  for someone else". — [Avark, Prediction-market design guide](https://avark.agency/learn/prediction-market-design-patterns)

## 8. Anti-patterns recorded by the sources (used to justify "do not remove, add")

- "Stop hiding fees, rates, or coverage behind links. Hiding fees kills retention faster than
  anything else." — [Foundey, Fintech Dashboard Design 2026](https://foundey.com/blog/fintech-dashboard-design-2026)
- "Density is a choice, not a default" — calibrate to role; the anti-pattern is six screens to reach
  raw data (same source).
- Overload vs under-delivery: "Remove Non-Essential Elements … Focus on Actionable Insights" while
  still "providing options to view detailed data through drill-downs". — UXPin (above)

---

## How these map to the findings register

| Benchmark | HOPEFX finding it judges |
|---|---|
| §1 density | F-37 (prose lists instead of displays); anatomy `counts_content` per route |
| §2 colour | F-38 (19 light-theme pairs < 4.5:1; `--gain`/`--loss` among them) |
| §3 drill-down | pre-reset F-29 (0 of 48 clicks open a detail view), being re-measured by `browser/drilldown.mjs` |
| §4 institutional strip/panels | per-page depth judgments in the spec; `/dashboard` 7 canvases vs `/journal` 0 |
| §5 density modes / keyboard | order entry in `/trade`; `[data-density]` tiers exist for type only |
| §6 dangerous actions | order entry single-form (source-level) |
| §7 command surface | sidebar 68 entries vs 97 routes; `CommandPalette` present |
| §8 anti-patterns | justifies "add, do not remove" in the backlog |

**Citation note:** all URLs above were fetched 2026-10-12; quotations are their wording. Where this
audit quotes a number (5 regions, 28px row height, 4.5:1), the number is the source's, not measured
from HOPEFX — HOPEFX-side numbers always come from `anatomy/` or the source scans, and are labelled.
