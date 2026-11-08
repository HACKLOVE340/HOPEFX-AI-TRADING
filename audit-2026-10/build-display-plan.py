#!/usr/bin/env python3
"""
Build spec/DISPLAY-PLAN.md — what each page class should DISPLAY.

Why this exists: the brief's judgement is that the platform's pages read as
"written-down page names" rather than as an institutional pod's screens, and the
instruction that goes with it is explicit — *do not remove anything; add the
missing features, tabs, displays and feature-displays for the user*. This file is
that "add" list, in display terms, page class by page class.

Two kinds of content, kept apart on purpose:

  * MEASURED — the "what it shows today" line of every section is read from the
    committed captures at build time (anatomy/superadmin.json, links/links.json).
    Nothing in it is typed by hand.
  * PROPOSED — every panel, tab, control, drill-down, export and alert below is a
    proposal authored by this audit. Each panel names the backend endpoint(s)
    that would feed it. Those endpoint names are validated at build time against
    backend_uncalled.json / the OpenAPI inventory: a panel may not cite an
    endpoint the platform does not serve, and the script fails if one does.

Benchmarks are cited by name from RESEARCH-notebook.md / INSTITUTIONAL-BASELINE.md
(B1-B6); the same row tags the spec generator uses.

Output: spec/DISPLAY-PLAN.md
"""

import json
import os
from pathlib import Path
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "spec", "DISPLAY-PLAN.md")


def load(name, default=None):
    p = os.path.join(HERE, name)
    if not os.path.exists(p):
        return default
    return json.load(open(p, encoding="utf-8"))


# ── panel model ──────────────────────────────────────────────────────────────
# (title, what it displays, controls it carries, what it drills into, endpoints)
PROPOSALS = [
    dict(
        title="The analysis hub (`/analytics`) — the page the brief calls out",
        routes=["/analytics"],
        measured_from="/analytics",
        why=(
            "This is the clearest case in the audit. The sidebar's Analytics entry renders nine words and a "
            "list of the names of other pages: **1 in-page button, 0 tables, 0 canvases, 0 inputs, 0 declared "
            "tabs**, while the page issues 39 API calls whose results are not displayed anywhere. "
            "An institutional analysis desk does not show you a menu of its own screens; it shows the "
            "analysis — comparative, time-scoped, drillable, exportable."
        ),
        tabs=[
            "**Overview** — the pod strip plus the six panels below, all comparative.",
            "**Performance** — returns, drawdown, rolling Sharpe/Sortino, monthly heat table, trade-level distribution.",
            "**Exposure** — factor exposures, sector/venue concentration, correlation matrix with clustering, VaR contribution.",
            "**Execution** — slippage vs arrival, venue comparison, fill ratios, TCA outliers (TCA page folded in here, not linked out).",
            "**Research** — strategy candidates, walk-forward and Monte-Carlo summaries, notebook exports.",
            "**Calendar** — scheduled releases against open exposure, with a pre-event exposure delta.",
        ],
        panels=[
            (
                "Pod strip (pinned)",
                "Period P&L, MTD/YTD, realised vs unrealised, VaR 95 %, worst stress loss, open exceptions, data freshness.",
                "Time-range control (1D/1W/1M/YTD/custom), benchmark selector, currency toggle.",
                "Click any tile → the contributing trades/positions list, filtered, in place.",
                ["/api/performance/summary", "/api/portfolio/risk/factor-report", "/api/portfolio/rebalancer/status"],
            ),
            (
                "Performance panel",
                "Equity curve with drawdown ribbon, period table (day/week/month), rolling 30-day Sharpe, best/worst contribution.",
                "Range brush, overlay benchmark, log/linear axis, export PNG/CSV.",
                "Brush a period → the trades in that period, in place.",
                ["/api/performance/account/equity-curve", "/api/pnl/drawdown-curve", "/api/performance/account/weekly"],
            ),
            (
                "Risk panel",
                "VaR (3 methods) vs CVaR, utilisation against the eight configurable control bands (single-name, sector, top-5, cash, VaR, ES, days-to-liquidate, worst stress), breach history.",
                "Band editor with warning/critical thresholds, scenario picker, backtest window.",
                "Click a band → the positions driving it; click a breach → the event log rows.",
                ["/api/admin/risk-settings", "/api/portfolio/risk/factor-report", "/api/portfolio/factor/var"],
            ),
            (
                "Attribution panel",
                "P&L stacked by strategy/desk/symbol, factor attribution, net vs gross, cost drag.",
                "Group-by selector (strategy, symbol, venue, hour-of-day), contribution vs absolute toggle.",
                "Click a bar → its trades; click a factor → the exposure that produced it.",
                ["/api/portfolio/factor/attribute", "/api/portfolio/factor/exposures", "/api/tca/stats"],
            ),
            (
                "Correlation / co-movement panel",
                "Correlation matrix with hierarchical clustering, rolling correlation of the top pairs, diversification benefit.",
                'Window selector (30/90/250 d), asset-class filter, "show only > 0.7" quick filter.',
                "Click a cell → the two instruments' overlayed series and the position that links them.",
                ["/api/analysis/correlation", "/api/advanced/correlation", "/api/portfolio/allocator/correlation"],
            ),
            (
                "Execution quality panel",
                "Slippage distribution vs arrival price, per-venue fill ratios, latency percentiles, rejected-order reasons.",
                "Venue filter, side filter, session filter, saved views.",
                "Click a bar → the order in the blotter, in place.",
                ["/api/transparency/executions", "/api/tca/stats", "/api/tca/alerts"],
            ),
            (
                "Research queue panel",
                "Candidate strategies with walk-forward / Monte-Carlo status, promotion gates, last model card, drift alarms.",
                "Run/pause a study, open the report, promote/demote (with an explicit confirmation step).",
                "Click a row → that study's full report on this page, not a redirect.",
                [
                    "/api/backtesting/multi-symbol/latest",
                    "/api/ml/model-card",
                    "/api/ml/model-drift",
                    "/api/strategies/dynamic/health",
                ],
            ),
        ],
        notes=[
            "The 15 named pages this hub currently links to become **tabs or panels here**, not destinations: "
            'the brief\'s rule is that a link means "operate on that page", and a *name* of a page is not an operation.',
            'Fortress-style pinned strip and the "comparative by default" rule are baseline B6.3/B6.4 (RESEARCH-notebook: '
            "Fortress's AUM / daily P&L / VaR 95 % / open-order-count header strip; every panel comparative).",
        ],
    ),
    dict(
        title="Replay (`/replay`) — a session controller, not a signpost",
        routes=["/replay"],
        measured_from="/replay",
        why=(
            "Measured in the click sweep: five controls clicked, **zero produced a result on the page**, four "
            "navigated away (`/ai-chart`, `/journal`), one changed nothing. The page's own text is "
            '"Bar-by-bar historical replay with live strategy testing — enterprise tier" followed by '
            '"No replay sessions". The backend serves ten replay endpoints that no page calls — including '
            "`play`, `pause`, `resume`, `speed` and `stop`."
        ),
        tabs=["**Session** (the operating view)", "**Orders** (the session blotter)", "**Regimes**", "**Stress**"],
        panels=[
            (
                "Transport bar",
                "Play/pause, 1×/2×/5×/10× speed, step-one-bar, jump-to-timestamp, session clock and progress.",
                "Keyboard: space = play/pause, ←/→ = step, `[`/`]` = speed. Never binds Enter to a destructive action.",
                "—",
                [
                    "/api/replay/sessions/:id/play",
                    "/api/replay/sessions/:id/pause",
                    "/api/replay/sessions/:id/resume",
                    "/api/replay/sessions/:id/speed",
                    "/api/replay/sessions/:id/stop",
                ],
            ),
            (
                "Chart pane",
                "The replayed instrument at the session clock, with the strategy's trades and signals marked on the bars.",
                'Symbol/timeframe switch, indicator overlay picker, drawing tools, "follow clock" lock.',
                "Click a marker → that trade's detail drawer.",
                ["/api/trading/ohlcv/{symbol}", "/api/replay/sessions/:id/summary"],
            ),
            (
                "Strategy / session panel",
                "Which strategy is being replayed, its parameters, the current position, running P&L for the session.",
                "Parameter editor, save/load parameter sets, clone a session.",
                "Click a parameter → its definition and the last change.",
                [
                    "/api/strategies/dynamic/list",
                    "/api/strategies/dynamic/versions",
                    "/api/replay/sessions/:id/summary",
                ],
            ),
            (
                "Session blotter",
                "Every simulated fill with time, side, qty, price, slippage vs the replayed book, running equity.",
                "Column configuration, filter by side, sort, CSV export, saved views.",
                "Click a row → the fill's full context (book snapshot at that clock).",
                ["/api/replay/sessions/:id/orders", "/api/orders/advanced/:id"],
            ),
            (
                "Regime panel",
                "The market regime the replay is passing through (trend/range/vol bucket) with the strategy's behaviour per regime.",
                "Regime definition toggle, colour-blind-safe palette.",
                "Click a regime band → the trades taken inside it.",
                ["/api/replay/regimes", "/api/trading/regime"],
            ),
            (
                "Stress panel",
                "Historical stress windows replayed against the current parameter set: worst path, time-to-recovery, max drawdown.",
                "Scenario picker, run/pause, compare two runs side by side.",
                "Click a scenario → its equity path on the chart pane.",
                ["/api/replay/stress", "/api/replay/stress/:id"],
            ),
        ],
        notes=[
            'This is the brief\'s own example ("when you click replay it should display replay in the replay page"). '
            "Everything the page needs is already served; nothing above requires new backend work.",
        ],
    ),
    dict(
        title="Order entry (`/terminal`, `/trade`) — two surfaces, one book",
        routes=["/terminal", "/trade"],
        measured_from="/terminal",
        why=(
            "`/terminal` is the fullest page in the app (64 confirmed colour failures but 43 live controls and the "
            "density to carry a real trading screen) and `/trade` is where the ticket lives; neither exposes the "
            "advanced order types the backend serves — OCO, stop-limit, trailing stop, order health — and neither "
            "shows the order book, time & sales or footprint the backend also serves."
        ),
        tabs=[
            "**Ticket**",
            "**Book** (DOM + ladder)",
            "**Time & sales**",
            "**Orders** (working + history)",
            "**Risk** (pre-trade)",
        ],
        panels=[
            (
                "Buy and sell, side by side",
                "Two full tickets — not a toggle — each with qty, price, TIF, reduce-only, post-only and the resulting margin/risk impact.",
                "Quick qty (1R, 2R, % of equity), price ±tick, hotkeys per side, explicit arming for any one-click send.",
                "—",
                [
                    "/api/orders/advanced/stop-limit",
                    "/api/orders/advanced/trailing-stop",
                    "/api/orders/advanced/oco",
                    "/api/orders/advanced/active",
                    "/api/orders/advanced/health",
                ],
            ),
            (
                "Depth ladder",
                "Price / size / aggregate, imbalance shading, click-to-trade with the ticket price filled in.",
                "Tick aggregation, one-click arm, colour-blind-safe imbalance shading (never colour alone).",
                "Click a level → the order-flow profile at that price.",
                ["/api/dom", "/api/dom/:id/visualization", "/api/dom/:id/imbalance"],
            ),
            (
                "Order-flow panels",
                "Footprint per bar, cumulative delta, large-print markers, velocity.",
                'Bar size, session filter, threshold for "large".',
                "Click a footprint cell → the prints inside it.",
                [
                    "/api/orderflow/:id/footprint",
                    "/api/orderflow/:id/delta",
                    "/api/orderflow/:id/levels",
                    "/api/orderflow/stats",
                ],
            ),
            (
                "Time & sales",
                "Tape with aggressor colouring, size histogram, large-print highlights, velocity metrics.",
                "Filter by size, freeze/pause, sound-off default.",
                "Click a print → that order in the blotter (when identifiable).",
                [
                    "/api/timesales/:id/recent",
                    "/api/timesales/:id/aggressor",
                    "/api/timesales/:id/large",
                    "/api/timesales/:id/velocity",
                ],
            ),
            (
                "Pre-trade risk strip",
                "Post-trade exposure, margin after the order, limit utilisation against the control bands, kill-switch state.",
                "What-if qty, scenario stress of the pending order.",
                "Click a band → the positions that use it.",
                ["/api/risk/live-price/:symbol", "/api/admin/risk-settings", "/api/portfolio/risk/factor-report"],
            ),
            (
                "Working orders panel",
                "Open orders with % filled, remaining, age, modify/cancel in place, bulk cancel with confirmation.",
                "Saved filters, column config, drag-to-reprice.",
                "Click an order → its full lifecycle and audit trail.",
                ["/api/trading/orders", "/api/orders/advanced/active", "/api/orders/advanced/:id"],
            ),
        ],
        notes=[
            "Benchmark: OKX renders buy and sell forms side by side and never as a toggle (RESEARCH-notebook, adminlte "
            '2026 round-up) — "layout doing the work a confirmation dialog does badly"; Bloomberg-class density with '
            "colour never the only signal (lollypop.design 2026; edwson.com institutional design system).",
        ],
    ),
    dict(
        title="Blotter (`/orders`, `/positions/:id`, `/wallet`) — the record the platform cannot currently reach",
        routes=["/orders", "/positions/:id", "/wallet"],
        measured_from="/orders",
        why=(
            "F-44 measured zero links from any page into a record's own page: `/positions/:id` exists and nothing "
            "points at it. A blotter whose rows cannot be opened is a report, not a blotter."
        ),
        tabs=["**Working orders**", "**Fills**", "**Positions**", "**Cash & balances**", "**Audit**"],
        panels=[
            (
                "Blotter grid",
                "Clock time, symbol, side, type, qty, limit, filled, avg price, venue, TIF, reduce-only, status, strategy/PM attribution, slippage.",
                "Column configuration with named saved views, filter-group-sort, bulk actions, CSV/Excel export.",
                "**Row → `/positions/:id` / order detail, in place** (drawer) and by deep link.",
                ["/api/trading/orders", "/api/orders/advanced/:id", "/api/trades", "/api/billing/transactions"],
            ),
            (
                "Position detail (the existing orphan page)",
                "Open/closed legs, average price, margin, liquidation distance, related orders, realised vs unrealised split, lifecycle timeline.",
                "Partial close, amend stop/target, scale in/out — each with the risk delta shown before confirmation.",
                "Links to the instrument's own page and the strategy that opened it.",
                ["/api/trading/positions/{position_id}", "/api/portfolio/summary", "/api/orders/advanced/oco"],
            ),
            (
                "Cash & balances panel",
                "Balance, equity, margin used/free, per-currency lines, unsettled items, fee accruals.",
                "Currency filter, deposit/withdraw entry points (simulated in this build), reconciliation view.",
                "Click a line → its transaction list.",
                ["/api/trading/balance", "/api/billing/transactions", "/api/accounts/sub-accounts"],
            ),
            (
                "Sub-account / allocation panel",
                "Sub-accounts with weights, transfers between them, per-book performance.",
                "Create/transfer (with explicit confirmation), allocation table editor.",
                "Click a sub-account → its own blotter view.",
                ["/api/accounts/sub-accounts", "/api/accounts/sub-accounts/:id/transfer"],
            ),
            (
                "Audit trail panel",
                "Who changed what and when: order amendments, cancels, parameter changes, kill-switch events.",
                "Filter by actor/entity/time, export for compliance.",
                "Click an entry → the before/after state.",
                ["/api/superadmin/audit", "/api/admin/audit-log"],
            ),
        ],
        notes=[
            'Benchmark: the OMS/EMS literature\'s "unified parent+child blotter" with filter-group-sort and saved '
            "views (quodfinancial, horizontrading) — baseline B2.",
        ],
    ),
    dict(
        title="Portfolio & risk (`/portfolio`, `/performance`, `/pnl`, `/risk-calculator`, `/correlation`, `/analytics`)",
        routes=["/portfolio", "/performance", "/pnl", "/risk-calculator", "/correlation"],
        measured_from="/portfolio",
        why=(
            "`/portfolio` carries 44 pixel-confirmed contrast failures and no configurable risk control anywhere "
            "in the product (F-40: 0 of 82 components expose limit utilisation or days-to-liquidate). An "
            "institutional risk surface is a set of *bands* with warning/critical thresholds and a breach log, "
            "not a set of tiles."
        ),
        tabs=["**Exposure**", "**VaR & stress**", "**Attribution**", "**Liquidity**", "**Rebalance**"],
        panels=[
            (
                "Control bands table",
                "Eight configurable controls (single-name 8/10 %, sector 20/25 %, top-5 30/35 %, cash 5/10 %, VaR 2.0/2.5 %, ES 2.5/3.5 %, days-to-liquidate 1/3, worst stress 7/10 %) with live utilisation, green/amber/red.",
                "Threshold editor (with an audit entry), per-book overrides, alert routing.",
                "Click a band → the positions driving the breach and the trades that caused it.",
                ["/api/admin/risk-settings", "/api/portfolio/risk/factor-report", "/api/admin/risk-settings"],
            ),
            (
                "VaR / CVaR panel",
                "VaR by three methods, CVaR, rolling VaR, backtest traffic-light (Kupiec POF), exceedance chart.",
                "Confidence and horizon controls, method comparison, backtest window.",
                "Click an exceedance → the day's positions and P&L decomposition.",
                ["/api/portfolio/factor/var", "/api/risk/metrics", "/api/superadmin/reliability/metrics"],
            ),
            (
                "Stress panel",
                "Scenario grid (rate shock, vol shock, correlation→1, gap risk) with loss per book and per day.",
                "Scenario editor, run, save, compare with today's book.",
                "Click a scenario → the worst-contributing positions.",
                ["/api/portfolio/risk/factor-report", "/api/replay/stress"],
            ),
            (
                "Attribution panel",
                "Return decomposition by factor, sector, instrument, and by strategy vs implementation (gross/net/costs).",
                "Group-by, period, benchmark-relative toggle.",
                "Click a contributor → its trade list.",
                ["/api/portfolio/factor/attribute", "/api/portfolio/factor/exposures"],
            ),
            (
                "Liquidity panel",
                "Days-to-liquidate per name (position ÷ ADV), concentration by venue, open-order coverage of the book.",
                "ADV window, participation-rate assumption.",
                "Click a name → its order and fill history.",
                ["/api/portfolio/summary", "/api/timesales/stats"],
            ),
            (
                "Rebalance panel",
                'Target vs current weights, drift, proposed trades with cost estimate, one-click "preview" (never silent execution).',
                "Target editor, drift threshold, trade list export.",
                "Click a proposed trade → the ticket, pre-filled, in place.",
                [
                    "/api/portfolio/rebalancer/weights",
                    "/api/portfolio/rebalancer/status",
                    "/api/portfolio/allocator/weights",
                    "/api/portfolio/allocator/pods",
                ],
            ),
        ],
        notes=[
            "Benchmark: the CRO/KRI dashboards with green-amber-red bands and VaR/CVaR/backtesting triple "
            "(riskpublishing.com; zongmaow/portfolio-risk-dashboard; Abhipreneur/portfolio-risk-controls spec) — baseline B3.",
        ],
    ),
    dict(
        title="Market data (`/ai-chart`, `/watchlist`, `/news`, `/calendar`) — instruments, not pages",
        routes=["/ai-chart", "/watchlist", "/news", "/calendar"],
        measured_from="/ai-chart",
        why=(
            "The chart page is the only page with no confirmed colour failure — because its text sits over canvas — "
            "and it is also the page with no `h1` in the capture. What it lacks is comparative structure: context "
            "instruments, session/event context and a workspace that survives a reload (0 saved views anywhere in "
            "the product)."
        ),
        tabs=["**Chart**", "**Watchlist**", "**News & sentiment**", "**Calendar**", "**Screener**"],
        panels=[
            (
                "Multi-pane workspace",
                "Two-to-four panes, each with its own symbol/timeframe, linked by crosshair and zoom; layouts saveable and reloadable.",
                "Pane split/close, symbol drag between panes, layout save (named), Ctrl+K command palette for symbols and commands.",
                "Click a pane title → the instrument's own page (which should exist).",
                ["/api/trading/symbols", "/api/watchlist"],
            ),
            (
                "Instrument context strip",
                "Spread, session state, day range, ATR, next scheduled event, exposure in the book, open orders.",
                "Add to watchlist, add alert, open ticket — all in place (not navigation).",
                "Click exposure → the positions in that instrument.",
                ["/api/trading/prices", "/api/calendar/high-impact", "/api/trading/positions"],
            ),
            (
                "Sentiment panel",
                "Headlines scored, by instrument and by theme, with source attribution and a staleness stamp.",
                "Theme filter, threshold, mute a source.",
                "Click a headline → its full text and the instruments it moved.",
                ["/api/news/latest", "/api/news/geopolitical/signal", "/api/data-layer/sentiment"],
            ),
            (
                "Economic calendar strip",
                "Releases with consensus/prior/actual, impact, and the book's exposure at that time.",
                "Impact filter, hide past, timezone.",
                "Click an event → the price reaction and the strategy behaviour around it.",
                ["/api/calendar/high-impact", "/api/calendar/events"],
            ),
            (
                "Screener panel",
                "Instrument table scored by the platform's own signals (momentum, volatility, regime, liquidity) with sortable columns.",
                "Column config, saved screens, export.",
                "Click a row → the instrument's chart pane, in place.",
                ["/api/scanner/opportunities", "/api/scanner/scan", "/api/custom-indicators"],
            ),
        ],
        notes=[
            "Benchmark: OpenBB's command-first surface with inline charts and a widget workspace (autocomplete, "
            "Ctrl+K) and Kraken Pro's detachable, user-arranged panels — RESEARCH-notebook; §1.4 row 2.",
        ],
    ),
    dict(
        title="Strategy, ML and backtest (`/ai-strategy`, `/bot`, `/backtest`, `/strategy-builder`, `/intelligence`)",
        routes=["/ai-strategy", "/bot", "/backtest", "/strategy-builder"],
        measured_from="/ai-strategy",
        why=(
            "The strategy and ML pages list capabilities; the backend serves the operational half — training jobs, "
            "model cards, drift, A/B results, anomaly config, Monte-Carlo and shareable reports (15 `/api/ml` and "
            "8 `/api/backtesting` endpoints have no caller)."
        ),
        tabs=["**Live strategies**", "**Backtest & MC**", "**Models**", "**Experiments**", "**Anomaly**"],
        panels=[
            (
                "Strategy registry",
                "Every strategy with state (active/paused/paper), capital, today's P&L, health, version, last change.",
                "Activate/deactivate with an explicit confirmation, parameter editing, version pin, clone.",
                "Click a strategy → its own detail with trades, signals and parameters.",
                [
                    "/api/strategies/dynamic/list",
                    "/api/strategies/dynamic/active",
                    "/api/strategies/dynamic/activate",
                    "/api/strategies/dynamic/deactivate",
                    "/api/strategies/dynamic/versions",
                    "/api/strategies/dynamic/health",
                ],
            ),
            (
                "Backtest runner",
                "Parameter sweep or single run, progress, results table, equity vs benchmark, per-symbol breakdown, Monte-Carlo distribution, downloadable PDF and share link.",
                "Run/pause/stop, queue, parameter grid editor, compare two runs, promote a run into the registry.",
                "Click a run → its full report here (a report page, not a JSON file).",
                [
                    "/api/backtesting/multi-symbol",
                    "/api/backtesting/:id/monte-carlo",
                    "/api/backtesting/:id/report.pdf",
                    "/api/backtesting/:id/share",
                    "/api/backtesting/multi-symbol/latest",
                    "/api/backtesting/reconciled/investigation",
                ],
            ),
            (
                "Model registry panel",
                "Model cards (features, training window, metrics, owner), promotion state, drift monitors, calibration plots.",
                "Promote/rollback with an approval step, export a model card, open the training job.",
                "Click a model → its card and drift history.",
                [
                    "/api/ml/model-card",
                    "/api/ml/model-drift",
                    "/api/ml/training-jobs",
                    "/api/ml/training-jobs/:id",
                    "/api/ml/explain/:id",
                ],
            ),
            (
                "Experiment panel",
                "A/B tests between models/strategies with the metric under test, sample size, significance, and a verdict.",
                "Create an experiment, set the split, stop early (with the cost shown).",
                "Click an experiment → per-arm performance and the trades behind it.",
                ["/api/ml/ab-tests", "/api/ml/ab-tests/:id", "/api/ml/ab-tests/:id/result", "/api/ml/ab-tests"],
            ),
            (
                "Anomaly panel",
                "Anomaly model configuration, fit/retrain controls, scored alerts with feature attribution.",
                "Threshold editor, retrain, reset, export the alert list.",
                "Click an alert → the score breakdown and the window that triggered it.",
                [
                    "/api/ml/anomaly/config",
                    "/api/ml/anomaly/fit",
                    "/api/ml/anomaly/retrain",
                    "/api/ml/anomaly/flag",
                    "/api/ml/anomaly/score",
                    "/api/ml/anomaly/report/:id",
                ],
            ),
        ],
        notes=[
            "Benchmark: Freqtrade's single web UI running backtest/hyperopt/dry-run/live with profit plots and "
            "report export, and NautilusTrader's research-to-live parity — RESEARCH-notebook §1.4 rows 1 and 3.",
        ],
    ),
    dict(
        title="Operations and observability (`/observability`, `/operations`, `/system-status`)",
        routes=["/observability", "/operations", "/system-status"],
        measured_from="/observability",
        why=(
            "The capture shows 2 tables and 20 canvases but no time-range control, no variables and no drill-down — "
            "the pattern every Grafana-class operator expects is absent, so the panels cannot be interrogated."
        ),
        tabs=["**Live**", "**Incidents**", "**Capacity**", "**Data quality**", "**Change log**"],
        panels=[
            (
                "Time range + variables bar",
                "Global time range, refresh interval, environment/host/queue variables applied to every panel.",
                "Range picker with relative/absolute, auto-refresh, share a view with the variables baked in.",
                "—",
                ["/api/observability/metrics", "/api/health/live", "/api/health/ready"],
            ),
            (
                "Service health matrix",
                "Every service with status, latency percentiles, error rate, saturation, last deploy — sortable, colour+icon.",
                "Filter by status, pin a service, alert on a threshold from the panel itself.",
                "Click a service → its traces, logs and metrics in place.",
                [
                    "/api/superadmin/system-health/services",
                    "/api/health/deep",
                    "/api/admin/monitoring",
                    "/api/superadmin/engine/status",
                ],
            ),
            (
                "Incident timeline",
                "Open and closed incidents with duration, blast radius, timeline of events, owner.",
                "Acknowledge, annotate, link a post-mortem, export.",
                "Click an incident → its runbook and the metric that fired.",
                ["/api/admin/logs", "/api/superadmin/audit", "/api/chaos/status"],
            ),
            (
                "Data-quality panel",
                "Feed freshness per source, gaps, stale symbols, circuit-breaker states, last good tick.",
                "Per-feed mute, retry, threshold.",
                "Click a feed → its failure history and the pages affected.",
                ["/api/data-layer/feeds", "/api/data-layer/quality", "/api/superadmin/reliability/metrics"],
            ),
            (
                "Approval & change panel",
                "Pending approvals (deploys, parameter changes, promotions) with requester, diff and expiry.",
                "Approve/reject with a reason; two-person rule where configured.",
                "Click a request → the diff and the audit entry.",
                ["/api/safe-platform/approvals", "/api/admin/feature-flags", "/api/admin/audit-log"],
            ),
        ],
        notes=[
            "Benchmark: Grafana/Metabase/Superset operational pattern — time-range variables, per-panel drill-down, "
            "alerts from panels, saved views, column configuration, export (RESEARCH-notebook §1.4 row 4)."
        ],
    ),
    dict(
        title="Superadmin and compliance (`/superadmin`, `/master-control`, `/security`, `/kyc`, `/admin`)",
        routes=["/superadmin", "/master-control", "/security", "/kyc", "/admin"],
        measured_from="/superadmin",
        why=(
            "35 `/api/superadmin` and 20 `/api/admin` endpoints have no caller, including feature flags, maintenance "
            "windows, monitoring, KYC review, logs and broadcast. The screens exist as partial views; the operating "
            "controls behind them are not wired."
        ),
        tabs=["**Platform**", "**Users & KYC**", "**Risk controls**", "**Feature flags**", "**Audit**"],
        panels=[
            (
                "Platform control panel",
                "Engine state, maintenance mode, safe-mode, kill-switch state, deployment versions per service.",
                "Every state-changing control requires an explicit two-step confirm with a reason field; the kill-switch is never a single click.",
                "Click a service → its configuration diff.",
                [
                    "/api/superadmin/engine/status",
                    "/api/admin/maintenance",
                    "/api/kill-switch/status",
                    "/api/superadmin/engine/kill-switch",
                ],
            ),
            (
                "KYC / user review queue",
                "Applications with documents, risk score, checks, SLA clock, decision history.",
                "Approve/reject/escalate with a reason; bulk actions on filtered sets.",
                "Click an applicant → full file with links to their sessions and audit trail.",
                ["/api/admin/kyc/pending", "/api/admin/kyc/:id", "/api/superadmin/users", "/api/superadmin/audit"],
            ),
            (
                "Risk-control administration",
                "The control bands and their per-book overrides, with who changed what and when.",
                "Edit thresholds (audited), simulate the change against current exposure before saving.",
                "Click a control → its breach history.",
                ["/api/admin/risk-settings", "/api/admin/risk-settings", "/api/superadmin/audit"],
            ),
            (
                "Feature-flag panel",
                "Flags with state, scope (user/plan/percentage), owner, last change, kill-switch link.",
                "Enable/disable/override with an audit entry; schedule a change.",
                "Click a flag → its evaluation history.",
                [
                    "/api/admin/feature-flags",
                    "/api/admin/feature-flags/:id/enable",
                    "/api/admin/feature-flags/:id/disable",
                    "/api/admin/feature-flags/:id/override",
                ],
            ),
            (
                "Broadcast & communications panel",
                "User communications with audience, template, delivery status, rollback.",
                "Compose, preview, schedule, send (two-person rule for wide audiences).",
                "Click a broadcast → delivery report.",
                ["/api/admin/broadcast", "/api/ai-notifications", "/api/admin/activity"],
            ),
        ],
        notes=[
            'Baseline B4: the compliance pending-items badge in the nav and "make the dangerous action structurally '
            'hard" (Fortress; RESEARCH-notebook adminlte 2026).'
        ],
    ),
    dict(
        title="Community and signals (`/signals`, `/feed`, `/leaderboard`, `/marketplace`)",
        routes=["/signals", "/feed", "/leaderboard", "/marketplace"],
        measured_from="/signals",
        why=(
            "These pages are rich in cards and links but expose no filter state, no saved view and no way to act on a "
            "signal in place — every action leaves the page (the away-clicks in the sweep's `/signals`, `/feed`)."
        ),
        tabs=["**Feed**", "**Subscriptions**", "**Providers**", "**Performance**"],
        panels=[
            (
                "Signal stream",
                "Signals with instrument, direction, confidence, originating model/author, age, and a one-click paper trade that shows the ticket inline.",
                "Filter by instrument/direction/confidence, saved filters, mute an author, sort by age or score.",
                "Click a signal → its full rationale, the features that drove it, and its outcome so far.",
                ["/api/signals", "/api/signals/analytics", "/api/signals/engine", "/api/ml/explain/:id"],
            ),
            (
                "Signal performance panel",
                "Hit rate and expectancy per author/strategy/model, measured on closed outcomes, with sample sizes.",
                "Window, minimum sample size, benchmark comparison.",
                "Click a row → the signals behind the statistic.",
                ["/api/signals/summary", "/api/leaderboard/{trader_id}/stats"],
            ),
            (
                "Copy-trading panel",
                "Providers with risk metrics, fee, max drawdown, allocation controls, and the current mirror status.",
                "Allocate/deallocate with limits shown, pause copying, per-provider caps.",
                "Click a provider → their track record and your mirrored trades.",
                ["/api/copy-trading/status", "/api/copy-trading/masters", "/api/copy-trading/my-copies"],
            ),
            (
                "Leaderboard panel",
                "Ranked participants with the metric, period and sample size explicit; filters by instrument and style.",
                "Period/metric selectors, minimum trade count, exclude demo accounts.",
                "Click a participant → their equity curve, positions and disclosure.",
                ["/api/leaderboard", "/api/leaderboard/{trader_id}/stats"],
            ),
        ],
        notes=["F-41 measured these pages among the 37 that score 2 of 4 or lower on the institutional floor checks."],
    ),
    dict(
        title="Account, settings and mobile (`/account`, `/settings`, `/2fa-setup`, `/mobile`, `/profile`)",
        routes=["/account", "/settings", "/2fa-setup", "/mobile", "/profile"],
        measured_from="/settings",
        why=(
            "`/settings` is the second-largest surface in the capture (27 confirmed colour failures, 73 live controls) "
            "and still lists no obligation strip: 2FA state, KYC state, unsettled items, expiring sessions. `/mobile` "
            "inside the app shell is a marketing page (S-1)."
        ),
        tabs=["**Security**", "**Sessions & devices**", "**Notifications**", "**Data & export**", "**App**"],
        panels=[
            (
                "Obligation strip",
                "2FA state, KYC state, unsettled items, expiring sessions, outstanding invoices — always visible at the top.",
                "Fix-now links that open the relevant panel in place.",
                "Click an obligation → the control that clears it.",
                ["/api/2fa/status", "/api/kyc/status", "/api/billing/transactions", "/api/billing/invoices"],
            ),
            (
                "Session & device register",
                "Every active session with device, IP, last seen, location; revoke one or all.",
                'Revoke with confirmation, "sign out everywhere" that states the consequence.',
                "Click a session → its recent activity.",
                ["/api/auth/sessions", "/api/auth/logout-all", "/api/auth/sessions"],
            ),
            (
                "API-key panel",
                "Keys with scope, created, last used, expiry; create/rotate/revoke.",
                "Scope editor, copy-once display, rotation reminder.",
                "Click a key → its call log.",
                ["/api/settings/api-keys", "/api/superadmin/compliance/audit-trail"],
            ),
            (
                "Notification panel",
                "Channel matrix (in-app, email, webhook) × event type, with quiet hours and a test send.",
                "Matrix editor, test button, per-event severity.",
                "Click a channel → its delivery history.",
                ["/api/notifications/preferences", "/api/ai-notifications", "/api/alerts/active"],
            ),
            (
                "Data & export panel",
                "Download personal data and trade history; delete-account request with the consequences spelled out.",
                "Export (CSV/JSON), request deletion, cancel a pending deletion.",
                "—",
                ["/api/settings/privacy/export", "/api/settings/privacy", "/api/superadmin/gdpr/requests"],
            ),
            (
                "Mobile panel (replaces the marketing copy)",
                "Pair a device (QR), push-notification state, offline cache size, biometric-lock state, app version and update channel.",
                "Pair/unpair, re-send a push test, clear the local cache.",
                "Click a device → its last sync and notification history.",
                ["/api/mobile/sessions", "/api/mobile/push-token", "/api/notifications/preferences"],
            ),
        ],
        notes=["Baseline B5.1/B5.4/B4.4 — the obligation strip, the session register and the data export."],
    ),
    dict(
        title="The pod home (`/dashboard`, `/home`) — every tile comparative, every tile openable",
        routes=["/dashboard", "/home"],
        measured_from="/dashboard",
        why=(
            "The dashboard's 12 stat tiles are the right instinct with the wrong depth: each shows one number with "
            "no comparison, no time context and no way to open the record behind it (2 of 82 components link to a "
            "detail route — F-40)."
        ),
        tabs=["**Pod**", "**Risk**", "**Activity**"],
        panels=[
            (
                "Header strip (pinned)",
                "AUM/equity, day P&L, MTD, VaR 95 %, open-order count, open incidents, data freshness — sticky across the shell.",
                "Time range and benchmark selectors that apply to every panel below.",
                "Click any figure → the panel that decomposes it.",
                [
                    "/api/portfolio/summary",
                    "/api/trading/performance/summary",
                    "/api/risk/metrics",
                    "/api/orders/advanced/active",
                ],
            ),
            (
                "Stat tiles, comparative",
                "Every tile gains a prior-period comparison, a sparkline and a delta with direction semantics (text + arrow, never colour alone).",
                "Click a tile to expand its panel; long-press for the definition and the source endpoint.",
                "Click → the trades/positions behind the number.",
                ["/api/performance/summary", "/api/pnl/drawdown-curve", "/api/portfolio/summary"],
            ),
            (
                "Open risk panel",
                "Exposure vs the control bands, largest single-name and sector positions, margin headroom.",
                "Threshold view, what-if scenario.",
                "Click a breach → the positions.",
                ["/api/admin/risk-settings", "/api/portfolio/risk/factor-report"],
            ),
            (
                "Activity panel",
                "Orders, fills, signals and alerts in one merged, filterable timeline (the user's own actions first).",
                "Filter by type, symbol, source; mark all read.",
                "Click an item → the record it refers to.",
                ["/api/trading/orders", "/api/signals", "/api/alerts/active", "/api/superadmin/audit"],
            ),
        ],
        notes=["Baseline B6: pod strip, comparative-by-default, definitions on demand."],
    ),
]


def render_measurements():
    anat = load("anatomy/superadmin.json", {})
    links = load("links/links.json", {})
    spec = load("spec/page-specs.json", {})
    A = {r["route"]: r for r in anat.get("routes", [])}
    L = {p["route"]: p for p in links.get("pages", [])}
    S = {p["route"]: p for p in spec.get("pages", [])}
    return A, L, S


def measured_line(route, A, L, S):
    a = A.get(route)
    if not a:
        return "_no capture for this route_"
    c = a.get("counts_content", {}) or {}
    L.get(route) or {}
    api = a.get("api") or {}
    chars = a.get("chars_innerText") or 0
    calls = api.get("calls")
    calls_n = calls if isinstance(calls, int) else len(calls or [])
    heads = "; ".join((a.get("headings") or [])[:6]) or "none"
    return (
        f"**Measured now** — {chars:d} content characters; {c.get('buttons', '?')} in-page controls, "
        f"{c.get('links', '?')} links, {c.get('tables', '?')} tables ({c.get('table_rows', '?')} rows), "
        f"{c.get('canvases', '?')} canvases, {c.get('inputs', '?')} inputs, "
        f"{c.get('tabs_declared', '?')} declared tabs; {calls_n:d} API calls in the capture; "
        f"headings: {heads}."
    )


def main():
    uncalled = set(load("backend_uncalled.json", []) or [])
    {u.rstrip("/") for u in uncalled}
    A, L, S = render_measurements()

    # Validate every endpoint a proposal cites against the AUTHORITATIVE inventory:
    # `api-inventory.json`, captured with `GET /openapi.json` from the running build
    # (its `source` field says so). The first version of this check compared
    # citations against the uncalled list plus the frontend's call sites and
    # rejected 47 real endpoints that the frontend already uses — a validator that
    # does not hold the whole inventory invents defects of its own.
    inv = load("api-inventory.json", {}) or {}
    paths = inv.get("paths") or []
    if not paths:
        print("api-inventory.json missing or empty — capture it with: curl -s http://127.0.0.1:8000/openapi.json")
        return 4

    def norm(ep):
        ep = ep.strip().rstrip("/")
        ep = re.sub(r"\{[^}]+\}", "*", ep)
        ep = re.sub(r":[A-Za-z_]+", "*", ep)
        return ep.lower()

    known = {norm(x) for x in paths}
    bad = []
    for prop in PROPOSALS:
        for panel in prop["panels"]:
            for ep in panel[4]:
                if norm(ep) not in known:
                    bad.append(ep)
    if bad:
        print("PROPOSAL CITES ENDPOINTS THAT DO NOT EXIST:")
        for b in sorted(set(bad)):
            print("  ", b)
        return 3

    L_out = [
        "# Display plan — what each page class should show, and what feeds it",
        "",
        "Companion to `INSTITUTIONAL-PAGE-SPEC.md`. That document scores what exists against the institutional",
        "baseline; this one says what to **add** — panels, tabs, controls, drill-downs, exports and alerts — in the",
        "terms the brief asks for (very deep design depth, very rich rendered output, nothing removed).",
        "",
        '**Provenance.** Every "Measured now" line is read at build time from `anatomy/superadmin.json` and',
        "`links/links.json` (superadmin, 12 s settle, content-scoped). Every panel below is a **proposal** by this",
        "audit, not a measurement. Every endpoint a panel names is validated at build time against the platform's own",
        "inventory (`backend_uncalled.json` + the frontend's called paths) — a panel may not cite an endpoint that does",
        "not exist, and this generator fails if one does.",
        "",
        "**The rule underneath all of it** comes from the brief: a page must be operable on its own, and a link means",
        '"operate on that page". A panel that only tells you a page exists is not a display. Where the platform',
        "already serves the data and the page does not show it, the endpoint is named so the gap is actionable —",
        f"{len(uncalled):d} backend endpoints currently have no caller at all.",
        "",
        "---",
        "",
    ]

    for prop in PROPOSALS:
        L_out.append("## {}".format(prop["title"]))
        L_out.append("")
        L_out.append("Routes: {}".format(", ".join(f"`{r}`" for r in prop["routes"])))
        L_out.append("")
        L_out.append(measured_line(prop["measured_from"], A, L, S))
        L_out.append("")
        if prop.get("why"):
            L_out.append(prop["why"])
            L_out.append("")
        if prop.get("tabs"):
            L_out.append("**Tabs to add:** " + " · ".join(prop["tabs"]))
            L_out.append("")
        L_out.append("| Panel | What it displays | Controls | Drill-down (stays on the page) | Fed by |")
        L_out.append("|---|---|---|---|---|")
        for name, what, ctrl, drill, eps in prop["panels"]:
            L_out.append(
                "| **{}** | {} | {} | {} | {} |".format(name, what, ctrl, drill, ", ".join(f"`{e}`" for e in eps))
            )
        L_out.append("")
        for n in prop.get("notes", []):
            L_out.append("- " + n)
        if prop.get("notes"):
            L_out.append("")
        L_out.append("---")
        L_out.append("")

    # Generated appendix: the uncalled inventory, grouped, so nothing is missed.
    from collections import defaultdict

    groups = defaultdict(list)
    for p in sorted(uncalled):
        parts = [s for s in p.split("/") if s]
        key = parts[1] if len(parts) > 1 else parts[0]
        groups[key].append(p)
    L_out += [
        f"## Appendix — the {len(uncalled):d} backend endpoints with no caller, by domain",
        "This is the raw material for the panels above: capability that exists, is tested by the platform's own",
        "suite, and cannot be reached from any page. Sorted by domain, largest first.",
        "",
        "| Domain | Endpoints | Examples |",
        "|---|---|---|",
    ]
    for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        ex = ", ".join(f"`{x}`" for x in v[:4])
        L_out.append(f"| `{k}` | {len(v):d} | {ex} |")
    L_out.append("")
    L_out.append("Full list: `backend_uncalled.json` (F-36 has the method and the 1 062-endpoint denominator).")
    L_out.append("")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    Path(OUT).write_text("\n".join(L_out) + "\n", encoding="utf-8")
    print(
        f"wrote {OUT} — {len(PROPOSALS):d} proposals, "
        f"{sum(len(p['panels']) for p in PROPOSALS):d} panels, all endpoint citations validated"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
