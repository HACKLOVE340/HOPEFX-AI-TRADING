# R-10 audit — Apache ECharts — HOPEFX AI Hub deep inspection

**Audit scope:** exactly R-10 from `/home/ubuntu/upload/Pasted_content_07.txt` against branch `arena/eeb9ce1b-hopefx-ai-trading` in `/home/ubuntu/HOPEFX-AI-TRADING`.

**Method and safety:** read-only repository inspection. No code, dependency, environment, or configuration changes were made. No dependencies were installed, no test suite was executed, no live provider call was made, and no live trade was placed. The pre-existing untracked audit files `audit/reference-01.md` through `audit/reference-09.md` were not modified.

## 1. Reference identity and local record

The supplied reference index identifies:

- **ID:** `R-10`
- **Title:** `Apache ECharts — HOPEFX AI Hub deep inspection`
- **Exact local record named by the index:** `docs/ai/research/2026-10-17/deep/10-52.md`
- **Index evidence:** `/home/ubuntu/upload/Pasted_content_07.txt:626-630`
- **Local-record result:** **Missing in this checkout.** `docs/ai/research/2026-10-17/deep/10-52.md` does not exist. The related `docs/ai/research/` tree contains general research files such as `REFERENCE_RESEARCH.md`, `DESIGN_REFERENCES_2026-10-23.md`, `PINNED_REFERENCE_GAP_MAP_2026-10-23.md`, and `REFERENCE_REPOSITORIES_2026-10-18.md`, but no R-10 local record. Missing research evidence is not evidence that ECharts is implemented.

The completion plan requires the chain `reference → capability → route/adapter → authorization → live provider → observable evidence → canary test → UI truth state` and says that configuration or documentation alone cannot establish completion (`/home/ubuntu/upload/Pasted_content_08.txt:11-17`). It requires one row per reference with implementation paths, routes, tests, runtime requirements, status, and verification level (`Pasted_content_08.txt:29-42`).

## 2. Upstream sources from the supplied index

The index’s R-10 block supplies the following upstream URLs. The source text is presented as a concatenated URL field and wraps the `echarts` path across a line break; the URLs below preserve the supplied repository, revision, and file targets while separating them for auditability:

1. `https://github.com/apache/echarts`
2. `https://github.com/apache/echarts/blob/34f4d927eafe251f26f63afd3aeefa30f2feba30/LICENSE`
3. `https://github.com/apache/echarts/blob/34f4d927eafe251f26f63afd3aeefa30f2feba30/NOTICE`
4. `https://github.com/apache/echarts/blob/34f4d927eafe251f26f63afd3aeefa30f2feba30/src/component/dataZoom/DataZoomModel.ts`
5. `https://github.com/apache/echarts/blob/34f4d927eafe251f26f63afd3aeefa30f2feba30/src/component/dataZoom/dataZoomAction.ts`
6. `https://github.com/apache/echarts/blob/34f4d927eafe251f26f63afd3aeefa30f2feba30/src/core/echarts.ts`
7. `https://github.com/apache/echarts/blob/34f4d927eafe251f26f63afd3aeefa30f2feba30/src/echarts.common.ts`
8. `https://github.com/apache/echarts/blob/34f4d927eafe251f26f63afd3aeefa30f2feba30/src/echarts.ts`
9. `https://github.com/apache/echarts/blob/34f4d927eafe251f26f63afd3aeefa30f2feba30/src/visual/aria.ts`
10. `https://github.com/apache/echarts/blob/34f4d927eafe251f26f63afd3aeefa30f2feba30/test/candlestick-case.html`
11. `https://github.com/apache/echarts/tree/34f4d927eafe251f26f63afd3aeefa30f2feba30/licenses`

Cross-index evidence also maps `apache/echarts` to `R-10, R-67` at `/home/ubuntu/upload/Pasted_content_07.txt:1262`; this audit covers R-10 only.

## 3. Capability interpretation

R-10 is an upstream reference for a browser charting/rendering capability. The relevant reference-informed capability boundary is an Apache ECharts-based interactive visualization layer for HOPEFX, potentially including candlesticks, data zoom/actions, chart lifecycle, accessibility/ARIA support, and the associated Apache licensing/notice obligations.

The repository does have substantial chart functionality, but it is implemented with a different library and therefore is not evidence of Apache ECharts integration:

- `frontend/src/components/CandleChart.tsx:1-12` explicitly identifies itself as a `lightweight-charts` candlestick wrapper and imports `createChart` and `CandlestickSeries` from `lightweight-charts` (`:10-17`).
- `frontend/src/components/LineChart.tsx:1-12` explicitly identifies itself as a `lightweight-charts` line-series wrapper and imports `LineSeries` from `lightweight-charts` (`:8-16`).
- `frontend/src/components/charts/AIChart.tsx:1-15` describes an AI-overlaid candlestick chart using `lightweight-charts`, imports candlestick, line, and histogram series from that package (`:16-21`), and calls the trading OHLCV/AI-analysis APIs (`:8-14`).
- `frontend/src/components/charts/EquityCurveChart.tsx:1-8` states it is rendered with `lightweight-charts` v5 and has no Recharts dependency; it imports `createChart`, `AreaSeries`, and `HistogramSeries` from `lightweight-charts` (`:7-11`).
- `frontend/src/features/chart-bot/components/CoreChart.tsx:1-8` identifies the chart engine as TradingView Lightweight Charts and imports its candlestick, histogram, line, marker, and crosshair APIs (`:7-24`).

Thus the adjacent capability is implemented in part as a general chart surface, but the R-10-specific ECharts capability is not evidenced.

## 4. Implementation, dependency, and configuration evidence

### ECharts-specific evidence absent

Repository searches over frontend, backend, tests, docs, configuration, manifests, and lockfiles found no `echarts`, `ECharts`, Apache ECharts import, ECharts adapter, ECharts option schema, ECharts dataZoom action, ECharts ARIA configuration, ECharts license/notice integration, or R-10 marker. In particular:

- `frontend/package.json:46-49` declares `lightweight-charts` (`^5.1.0`) and does not declare `echarts`.
- `frontend/package-lock.json:30,8368-8370` records `lightweight-charts` and its registry resolution; no ECharts package is recorded.
- `requirements.txt:142` and `requirements-ci.txt:107` contain Plotly for Python-side/static report use, not Apache ECharts; there is no ECharts Python or frontend package declaration in the inspected manifests.
- No ECharts-specific setting, CDN URL, bundle, provider key, feature flag, or environment variable appears in `.env.example`, `.env.production.example`, `pyproject.toml`, `requirements*.txt`, or frontend configuration. The absence is based on repository search; no external deployment system was inspected.
- The indexed local research record `docs/ai/research/2026-10-17/deep/10-52.md` is absent, so there is no checked-in R-10 design decision, license note, or adapter contract to cite.

### Adjacent chart implementation

The repository has real chart components and data plumbing, but they are not ECharts:

- `frontend/src/components/CandleChart.tsx:33-118` creates a chart, configures theme/grid/time scale, observes resizing, loads OHLC data, and updates the current candle from ticks.
- `frontend/src/components/LineChart.tsx:35-129` creates line series, updates theme and data, fits/scrolls the time scale, and renders a legend.
- `frontend/src/components/charts/AIChart.tsx:29-46,116-171` defines the AI chart model and creates candlestick, volume histogram, and moving-average series through Lightweight Charts.
- `frontend/src/components/charts/EquityCurveChart.tsx:37-129` creates area and drawdown histogram series, applies range selection, filters/deduplicates points, and renders equity/performance metrics.
- `frontend/src/features/chart-bot/components/CoreChart.tsx:139-208` provides a chart-bot surface with symbol/timeframe/indicator controls and an OHLCV query; it uses Lightweight Charts rather than ECharts.
- `frontend/src/features/chart-bot/services/chart-api.ts:1-8,36-67` is the chart-bot REST client. It normalizes OHLCV timestamps and fetches `/trading/ohlcv/{symbol}`; this is data plumbing, not an ECharts adapter.

## 5. Routes and user-facing surfaces

### Chart routes/surfaces that exist

The frontend route registry exposes adjacent chart surfaces:

- `frontend/src/App.tsx:77-79` lazy-loads `ChartDashboard` from `frontend/src/features/chart-bot` and `AIChartDashboard` from `./pages/AIChartDashboard`.
- `frontend/src/App.tsx:617-620` registers the `Chart Bot` and `Chart Dashboard` workspace entries, both gated by the `ai-chart` feature key.
- `frontend/src/pages/AIChartDashboard.tsx:7-13,22` describes a grid of `AIChart` panels and imports the Lightweight Charts-backed `AIChart` component.
- `frontend/src/pages/TraderTerminal.tsx:23,218` uses `CandleChart`.
- `frontend/src/pages/Portfolio.tsx:43` uses `EquityCurveChart`.
- `frontend/src/pages/TradingDashboard.tsx:152` lazy-loads `EquityCurveChart`.

### Backend data/analysis routes that serve those surfaces

The relevant data contracts are existing HOPEFX trading/chart endpoints, not ECharts routes:

- `api/trading.py:3016-3026` defines the authenticated `GET /api/trading/ohlcv/{symbol:path}` route.
- `api/trading.py:4108-4125` defines `POST /api/trading/ai-analysis` for chart-click analysis.
- `api/trading.py:4619-4634,4747-4763,4773-4782` define chart-bot data endpoints for support/resistance, trendlines, and patterns.
- `api/trading.py:4945-4960` defines an equity-curve alias used by the chart-bot frontend.
- `api/performance.py:419-435` defines the equity-curve data route used by the dashboard chart.

No route exposes an ECharts renderer, ECharts option/action adapter, ECharts-specific chart session, or ECharts asset bundle. Existing routes should not be described as R-10 implementation merely because they return data consumed by another chart library.

## 6. Tests and verification evidence

Relevant tests verify adjacent chart/data truth behavior, not Apache ECharts:

- `frontend/src/test/chart_time_is_one_conversion.test.ts:1-16,33-101` verifies shared timestamp conversion, millisecond/second detection, ISO parsing, flooring, and refusal of invalid values for chart consumers.
- `frontend/src/test/the_chart_says_when_a_candle_is_not_a_candle.test.ts:1-26,31-145` verifies OHLC bar quality, degenerate/impossible bars, duplicate/out-of-order timestamps, and unusable timestamps; it explicitly discusses the requirements of `lightweight-charts`.
- `frontend/src/test/the_chart_says_when_a_candle_is_not_a_candle.test.ts:146-205` verifies that a structured OHLCV 503/refusal reaches the operator with feed/timeframe context.
- `frontend/src/test/dashboard_heading_outline.test.tsx:33-44` mocks `lightweight-charts` because the chart library touches canvas in jsdom; this is direct evidence that the tested dashboard chart dependency is Lightweight Charts, not ECharts.
- `frontend/src/test/screenshot_batch_fixes.test.tsx:126` reads `components/charts/AIChart.tsx`, and `frontend/src/test/pages_portfolio_performance.test.tsx:521-613` covers dashboard/page behavior; neither establishes ECharts.

No unit, component, integration, route, end-to-end, or canary test was found for an ECharts import, ECharts option construction, dataZoom interaction, ECharts lifecycle/disposal, ECharts accessibility/ARIA behavior, ECharts license/notice packaging, or an ECharts browser render. No tests were executed during this audit, so the verification level is based on static inspection only.

## 7. Runtime requirements and blockers

A real R-10 ECharts implementation would require, at minimum:

- an explicit product decision that Apache ECharts is required rather than the current Lightweight Charts stack;
- a declared frontend dependency/version and lockfile entry, or a documented approved vendored/bundled strategy;
- an adapter defining HOPEFX chart data, options, actions, lifecycle/disposal, resizing, and interaction contracts;
- accessible chart behavior, including keyboard/fallback semantics and the ECharts ARIA approach where applicable;
- integration with the existing authenticated OHLCV/equity/analysis APIs while preserving source, freshness, unavailable, and stale-data truth states;
- route/feature authorization consistent with the existing `ai-chart` gating and authenticated trading/chart endpoints;
- Apache license/NOTICE/license-directory obligations recorded in repository notices and release/dependency audit evidence;
- component and browser tests for render, data updates, zoom/actions, resize/disposal, empty/loading/error states, accessibility, and no-false-success behavior;
- a controlled browser smoke/canary proving the actual ECharts bundle loads and renders, without placing trades.

Current blockers are repository-local: the indexed R-10 record is missing, no ECharts dependency or adapter exists, and no ECharts-specific tests or runtime evidence exist. Provider credentials are not inherently required for the chart library itself, but live market-data/feed availability is required to prove live chart data; the existing backend explicitly has unavailable-data handling at `api/trading.py:2877-2912,3176-3184`.

## 8. Disposition

- **Status:** `reference-only`
- **Verification level:** `static`
- **Rationale:** R-10 is present as an upstream reference in the supplied index, but its named local record is absent and the repository contains no Apache ECharts dependency, import, adapter, route, configuration, or ECharts-specific test/canary. The repository does contain adjacent interactive chart functionality built with `lightweight-charts`, plus chart data and truth-state tests. That adjacent functionality does not establish Apache ECharts integration, so `implemented` or `partial` would overstate the R-10 capability.

## 9. Missing work / next action

1. Restore or intentionally recreate `docs/ai/research/2026-10-17/deep/10-52.md`, including the reference decision, exact upstream revision, Apache license/NOTICE obligations, and whether R-10 is required or informative.
2. Decide whether HOPEFX should adopt ECharts. If not required, retain the explicit `reference-only` disposition and document why the existing Lightweight Charts implementation is the chosen product architecture.
3. If ECharts is required, add a bounded frontend adapter and declared dependency through the manifest/lockfile, rather than treating existing Lightweight Charts components as substitutes.
4. Define ECharts chart contracts for candlestick/equity/overlays, dataZoom/actions, resize/disposal, ARIA/accessibility, and explicit loading/empty/stale/unavailable/error states.
5. Reuse the existing authenticated OHLCV, AI-analysis, chart-bot, and equity-curve API contracts only through an adapter that preserves authorization, freshness, and refusal semantics; do not claim live data from chart rendering alone.
6. Add unit/component/browser tests and a no-trade browser canary for actual ECharts bundle loading, candlestick rendering, dataZoom, resize/disposal, accessibility, feed refusal, and recovery. Record commands and outcomes in the matrix.
7. Add Apache license/NOTICE evidence to the repository’s dependency/license audit before release.

No live trades were placed, no dependencies were installed, no files outside this report were edited, and no runtime capability beyond the cited static repository evidence is claimed.
