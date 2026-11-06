# Institutional baseline — what a professional pod surface contains

The yardstick for the per-page "is it enough?" verdicts. Every row is drawn from an external
reference (cited) or from the audit's own evidence, and every HOPEFX-side claim names the
instrument that measured it. The baseline is the audit's synthesis: it is not a vendor spec,
and a page failing a row is a **gap against the baseline**, not automatically a bug.

Companion files: `RESEARCH-notebook.md` (layout/density/colour sources), `depth/SUMMARY.md`
(measured floors), `links/per-page-links.json` (rendered links and controls per page).

---

## B1 — Trading / order-entry surface (`/trade`, `/terminal`)

| Institutional requirement | Source | HOPEFX: measured |
|---|---|---|
| Both sides of the order form **visible at once**, never a buy/sell toggle | OKX pattern, AdminLTE 2026 | both sides present (`Buy` / `Sell` buttons, `domcheck.mjs`) |
| Buy/Sell forms tinted toward their direction, separated in space | same | one shared form; symbol/side selection is a toggle group |
| Price ladder / market depth with cumulative size bars | Ed Chen design system (order book, HD density) | absent — no `<canvas>`/ladder in content on `/trade`, `/terminal` (anatomy) |
| Advanced order types: market, limit, stop, **stop-limit**, trailing, bracket, OCO/OTO/OUO, iceber, TWAP | Quod Financial (order types), NautilusTrader (OCO/OTO/OUO, TIF) | UI exposes Market/Limit/Stop; stop-limit, OCO, iceberg, TWAP absent from the UI (`page-source-features.tsv`, re-run) |
| Time-in-force: GTC / IOC / FOK / GTD / DAY / AT_THE_OPEN / CLOSE | NautilusTrader TIF set | no TIF control in the UI |
| Reduce-only / post-only / iceberg flags | NautilusTrader | backend has `/api/orders/advanced/*` with **zero front-end references** (`fe_call_paths.json`) |
| Modify / cancel-replace in place, without re-entry | OMS guide (cancel/replace) | no modify/cancel wrapper in the UI |
| Pre-trade risk shown at the point of entry (margin, exposure, limit utilisation) | OMS pre-trade controls | margin/equity tiles present; limit utilisation not shown at entry |
| Keyboard-first: every field reachable without a mouse, shortcuts for size presets, Enter never bound to SEND without arming | Ed Chen design system | partial — `1–9` symbol, `B`/`S` pre-fill, `Esc`; no size presets, no arming model |
| Position/P&L strip visible while working the order | Fortress institutional header strip | present on `/trade` (balance/equity/margin/P&L tiles) |

## B2 — Order management / blotter (`/orders`, `/positions`, `/wallet`)

| Institutional requirement | Source | HOPEFX: measured |
|---|---|---|
| **Order blotter as the single pane of glass**: parent orders **and their child slices** | Reddit r/biztt OMS 2026 | no blotter: `/orders` content has **0 tables** (anatomy), 5 controls |
| Columns: symbol, side, qty, limit price, **venue**, filled qty, avg price, **% filled**, broker, PM attribution | same | absent |
| Filterable / groupable / sortable, with saved views | same + Grafana/Metabase pattern | no filter or sort control on `/orders` (links pass: `filters=0`) |
| Real-time status: open, partially filled, filled, cancelled, rejected | Horizon OMS guide | status text only; no per-order lifecycle view |
| One-click route / quick price-quantity adjustment / cancel-replace | same | absent |
| Bulk list handling, grouping, pre-defined baskets | r/biztt | absent |
| Post-trade allocation across accounts, approval workflow (create → validate → release) | Quod Financial, TS Imagine | not surfaced on the order surfaces |
| Audit trail of every order action | Quod Financial | `/audit` exists as a separate page; not linked from the blotter |

## B3 — Portfolio & risk analytics (`/portfolio`, `/analytics`, `/risk-calculator`, `/reliability`)

| Institutional requirement | Source | HOPEFX: measured |
|---|---|---|
| Executive risk strip: AUM, invested value, annualised vol, **beta**, 99 % VaR, Expected Shortfall, worst stress loss, **open exceptions** | GitHub `portfolio-risk-controls` (Power BI dashboard spec) | `/portfolio` shows 1 801 chars, 0 tables, 0 canvases (anatomy): none of these |
| **Limits framework with warning/critical bands** and utilisation ("within tolerance / approaching / breach") | same (8 configurable controls) + riskpublishing KRI table | absent from the UI; kill-switch and max-DD exist as backend controls |
| Stress testing: hypothetical shocks, historical replay, custom shock, **largest loss contributors** | same + MSCI RiskMetrics guide | absent from the UI |
| VaR methodology transparency: parametric vs historical vs Monte Carlo; **backtesting** (Kupiec POF, exception counts) | MSCI guide, zongmaow dashboard | absent |
| Benchmark-relative analytics: cumulative vs benchmark, drawdown, **tracking error**, relative VaR | Power BI spec; riskpublishing (relative VaR limits) | no benchmark comparison on `/analytics` or `/portfolio` |
| Liquidity: **days-to-liquidate** per position | Power BI spec control set | absent |
| Concentration: single-name, sector, top-5, cash | same | absent |
| Correlation / factor decomposition, diversification benefit | MSCI guide table | absent |
| Attribution: performance attribution by strategy/desk, P&L stacked by desk | Fortress template | absent |

## B4 — Operations / observability (`/observability`, `/system-status`, `/operations`, `/audit`)

| Institutional requirement | Source | HOPEFX: measured |
|---|---|---|
| Time-range control + variables on every panel | Grafana/Metabase/Superset pattern | `/observability` has 2 tables and 20 canvases with **no time-range control** |
| Drill-down from every panel into the underlying records | same | no drill-down (drill-down pass) |
| Alert rules authored from the panel that shows the symptom | same | unknown — needs the alerts/settings probe |
| Saved views, column configuration, export | same | column configuration absent repo-wide (`column config` = 0 hits) |
| Runbook link per alert | SRE practice (Google SRE book) | 46-term vocabulary scan: `runbook` appears **on no page** |

## B5 — Compliance & governance (`/audit`, `/master-control`, `/admin/*`, `/2fa-setup`, `/kyc`)

| Institutional requirement | Source | HOPEFX: measured |
|---|---|---|
| Pending obligations surfaced **in navigation** with a badge | Fortress template (compliance badge) | no badge mechanism on nav rows |
| Approval workflows with maker/checker on privileged actions | Quod Financial OMS | not surfaced |
| Regulatory text attached to the control it governs | Ed Chen design system (ESMA/FCA/MiFID II as variants) | absent |
| Immutable audit trail with actor, before/after, timestamp | Quod Financial OMS | `/audit` logs exist; `AuditLog` is one of only three pages using `DataTable` |

## B6 — Cross-surface (every page)

| Requirement | Source | HOPEFX: measured |
|---|---|---|
| Density as a requirement: several live regions per screen | Binance pattern (5 regions) | `/dashboard` 7 canvases; most pages 0–1 data surfaces (`depth/SUMMARY.md`) |
| Drill-down / progressive disclosure as the core interaction | Dashboard guides (DesignStudioUIUX, AufaitUX, UXPin) | pending measurement; pre-reset run said 0 of 48 clicks opened a detail view |
| Command palette for power users, incl. non-navigation commands | Superhuman ⌘K pattern | palette exists; scope unknown (navigation vs commands) |
| Every metric carries comparative context (vs benchmark, prior period, target) | Vault/Fortress templates | mostly absolute values |
| Explicit state handling: loading, empty, error, denied | Ed Chen (spinner/when-not-to), UXPin | 10 of 13 pages captured no state marker (anatomy, partial run) |
| Contrast ≥ 4.5:1 for all text | Lollypop (WCAG 2.1 AA for trading platforms) | 35 failing token pairs (`contrast-audit.py`); enforcement gap in tests (F-38) |
| Colour reserved for direction, never the only signal | AdminLTE, Ed Chen | gain/loss tokens reserved correctly; light-theme values fail AA |

---

## How to use this file

A page's "is it enough?" verdict cites rows by ID (e.g. "fails B2 rows 1–4"). Rows are *requirements
of the class of surface*, so a page that is not that class of surface is judged only against rows for
its own class plus B6. Where a row cannot be measured with the current instruments it says so rather
than being scored.

## Sources (fetched 2026-10-12)

- OMS/EMS capability matrix (pre-trade compliance, unified blotter parent+child, TCA, allocation):
  <https://www.quodfinancial.com/ems-vs-o-ems-vs-oms-which-trading-system-architecture-fits-your-desk/>
  and <https://www.quodfinancial.com/what-is-an-order-management-system-oms-a-complete-guide-for-institutional-trading-desks/>
- OMS core features (order entry/routing, real-time tracking, compliance, allocation, reporting):
  <https://www.horizontrading.io/what-is-an-order-management-system-oms/>
- OMS vs EMS vs OEMS roles and limits: <https://tsimagine.com/insights/oms-vs-ems-vs-oems-trading-systems/>
- Order blotter as "single pane of glass" with parent/child slices, bulk/basket workflow, embedded
  compliance: <https://www.reddit.com/r/biztt/comments/1r2hwc9/why_the_order_management_system_oms_is_the_quiet/>
- Institutional portfolio risk dashboard panels (executive risk overview, 8 configurable controls with
  warning/critical bands, stress scenarios with largest loss contributors, days-to-liquidate,
  sector/top-5 concentration, VaR/ES at 99 %): <https://github.com/Abhipreneur/portfolio-risk-controls>
- Risk dashboard tabs incl. VaR methodology comparison, Kupiec backtesting, stress replay:
  <https://github.com/zongmaow/portfolio-risk-dashboard>
- KRI target/warning/breach table, relative VaR, tracking error, model backtesting exceptions:
  <https://riskpublishing.com/best-portfolio-risk-management-tools-compared/>
- VaR parameters, stress-loss limits by risk type, scenario loss attribution:
  <https://www.msci.com/resources/research/technical_documentation/RMGuide.pdf>
- Market/enterprise risk dashboard contents (VaR, stress, exposure by class, sensitivity, volatility;
  aggregate exposures, appetite thresholds, KRI summary): <https://staging.friends-library.org/highlight/seven-risk-dashboards-every-bank-needs>
- Grafana/Metabase/Superset operational pattern, Fortress/Vault/Binance/OKX/TradingView layout patterns,
  Ed Chen institutional design system (density modes, keyboard-first order entry, regulation as variant),
  WCAG 2.1 AA 4.5:1 for trading data: see `RESEARCH-notebook.md` (same collection date).
