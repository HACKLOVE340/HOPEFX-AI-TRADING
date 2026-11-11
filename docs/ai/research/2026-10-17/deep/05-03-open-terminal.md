# OpenTerminal — deep inspection

- **HOPEFX AI Hub rank:** 5
- **Inspection date:** 2026-10-17
- **Repository:** [ErTasselli/OpenTerminal](https://github.com/ErTasselli/OpenTerminal)
- **Inspected revision:** `aed097c680cd8ec1c391ae06966babe7d6d91fc6`
- **Decision:** **Adapt as a finance-terminal workspace reference; do not adopt as a production market-data, portfolio, execution, or AI subsystem.**

## What it is

OpenTerminal is a local, Bloomberg-inspired workspace rather than a brokerage or execution platform. Its monorepo combines a Next.js 15 / React 19 / TypeScript web app with an Express / TypeScript API, SQLite via `better-sqlite3` in WAL mode, and an optional Anthropic assistant. The UI is built around `react-grid-layout`, Zustand persistence, TanStack Query, `lightweight-charts`, D3 treemaps, and Recharts. The repository describes the intent as dark, dense, keyboard-driven, free/public-data terminal software. [1] [2] [15]

The information architecture is unusually close to a useful HOPEFX terminal reference. The source contains chart, quote, watchlist, news, screener, heatmap, crypto, macro, options, portfolio, calendar, insider, TV, recap, and AI widgets. Workspace headers can link a widget to the global active symbol or pin it to its own symbol; the global symbol flows through the linked widgets. A 12-column grid supports drag, resize, add, remove, and local layout persistence. [5] [6]

The command palette and shortcuts are central to the interaction model: Cmd/Ctrl-K opens search; Alt-1 through Alt-9 add common widgets. Charting supports candles, bars, line, and area modes, eight ranges from 1D to MAX, volume, and SMA/EMA/VWAP/Bollinger/RSI/MACD overlays. The chart deliberately disables mouse-wheel zoom in favor of drag, pinch, and range buttons. [2] [7]

## Source-level architecture and API findings

### Data provider layer

The provider layer is modular and intentionally replaceable. The README identifies Nasdaq public quote/chart/options endpoints, Yahoo Finance and Stooq fallbacks, TradingView scanner/search, Yahoo and Google News RSS, CoinGecko/Binance, FRED, Forex Factory, ECB, FINRA, and SEC-related providers. The market router composes these providers with explicit fallback chains and TTL/stale caches. [2] [4]

Important quality boundary: the README explicitly says these are public endpoints, including reverse-engineered or widely used endpoints, and **not officially licensed feeds**. It labels prices delayed/indicative and not execution-grade. It also says the sources may be incomplete or wrong, are intended for personal/educational use, and can have personal/research-only or anti-redistribution terms. This is a hard boundary for HOPEFX: the provider layer is a useful adapter seam, not a permissible source for execution-grade valuation or live trading decisions. [2]

The API includes more than the headline README list:

- `/api/quotes` accepts at most 150 symbols per request. For misses, source comments document a worst-case fan-out of up to 150 crypto requests, roughly 300 Nasdaq calls, one batched Yahoo request, up to 20 Yahoo chart fallback calls, up to 20 Stooq calls, and one TradingView fundamentals batch. [4]
- `/api/history/:symbol` uses Nasdaq, then Yahoo, then Stooq, with Binance for recognized crypto symbols and FRED daily data for VIX. [4]
- `/api/search`, `/api/news`, `/api/econ-calendar`, `/api/options/:symbol`, `/api/crypto`, `/api/crypto/global`, and `/api/crypto/orderbook/:symbol` are exposed. [4]
- `/api/macro` combines FRED Treasury/VIX data and ETF proxies; the EU branch uses ECB yield/policy/inflation series and US-listed ETF proxies. [4]
- `/api/heatmap`, `/api/screener`, and `/api/sectors` use TradingView scans. The source requests up to 1,500 rows, returns up to 150 heatmap rows or 500 screener rows, and performs client-side filtering/sorting for screener controls. [4]
- `/api/recap`, `/api/calendar`, and `/api/earnings-history/:symbol` provide templated recap, earnings calendar, and earnings-surprise/next-day-move views. [4]

Caching is pragmatic but not a market-data correctness model: quote TTL is 1 second, history 20 seconds, news 60 seconds, with stale last-known values retained in bounded LRU maps. The server rate-limits market routes to 240 requests/minute/IP and AI to 10 requests/minute/IP. [3] [4]

### Portfolio and authentication

The portfolio is a local SQLite transaction logger. It validates symbol, BUY/SELL, quantity, price, and timestamp, then calculates positions using an **average-cost** method rather than FIFO. It has no fills, orders, broker reconciliation, realized/unrealized mark source, tax lots, permissions model, user/tenant key, or audit trail. SQLite is initialized with a default `Main` portfolio and persists in a local data directory. [10] [12]

The API key is a single shared secret. If `API_KEY` is absent, the upstream server generates one and writes it to its own data directory; portfolio and AI routes require `X-Api-Key`, while market routes remain keyless but rate-limited. The bundled Next route proxy forwards the key server-to-server so it is not sent to the browser. The API binds to `127.0.0.1` by default and restricts CORS to the configured web origin. Deliberate exposure requires `API_HOST`, `API_KEY`, and `WEB_ORIGIN`; TLS is expected to terminate in an external reverse proxy. [3] [11] [13]

These are sensible local defaults, but they are not an identity, entitlement, secrets, or audit architecture for HOPEFX multi-user operation. In particular, do not map OpenTerminal's portfolio database onto a canonical HOPEFX ledger.

### Optional assistant

The AI route sends the browser-held message history plus a best-effort context object containing the active symbol and one quote. It uses the Anthropic SDK, defaults to `claude-opus-4-8`, sets `max_tokens: 16000`, enables adaptive thinking, and adds a system instruction not to provide personalized investment advice or tell users what to buy or sell. The assistant is unavailable without server credentials. [9]

The implementation is a useful pattern for **symbol-scoped contextual explanation**, but it is not an AI Hub control plane: there is no HOPEFX model gateway, prompt/version registry, policy decision point, retrieval/provenance contract, tool authorization, conversation persistence, user-level quota, response evaluation, or audit event. It also trusts the posted `messages` and `context` shape after only checking that `messages` is a nonempty array. Any production adaptation must route through the canonical HOPEFX AI gateway and attach explicit data freshness, source, entitlement, and advice-policy metadata.

## Actual runtime/build observations

I cloned revision `aed097c680cd8ec1c391ae06966babe7d6d91fc6` and ran the documented install/build/test paths in the sandbox.

- `npm install --no-audit --no-fund` completed and added 310 packages; npm emitted a deprecation warning for `recharts@2.15.4`.
- The server TypeScript build completed successfully.
- The Next.js production build completed successfully on Next 15.5.25, including static `/` and dynamic `/api/[...path]` routes.
- `npm test` did **not** complete cleanly: Vitest reported 7 test files passed and 24 of 26 tests passed, but the run exited 1 because `db.test.ts` encountered an unhandled `Worker exited unexpectedly` error. Re-running with one worker produced the same failure pattern.
- A direct import of the built database module (`server/dist/db.js`) segfaulted with exit code 139 in this sandbox. Since `db.ts` opens `better-sqlite3` at module import, the API process could not reach its listen callback. I therefore could not observe a live `/api/status`, quote response, browser page, or remote/public runtime. The inability to start is a **sandbox/runtime observation**, not proof that every supported host fails; it does mean runtime readiness was not demonstrated here.
- No browser accessibility audit, mobile-device test, network load test, or real data freshness validation was performed. Those remain **not observed** rather than passing.

## Mobile, accessibility, and performance assessment

### Mobile

The source favors desktop terminals. Global CSS sets `html, body { overflow: hidden; }`, the shell is `h-screen`, the grid is fixed at 12 columns, and the default widget sizes assume a wide viewport. There is no observed responsive breakpoint layout, mobile navigation, PWA/mobile manifest, or alternate compact information architecture. Screener, options, and calendar default to 12-column widths. The chart has pinch/touch drag support, but that is not equivalent to mobile workspace support. [6] [7] [8]

On a phone, dense tables, drag handles, tiny controls, and multiple independently scrolling panels are likely to be difficult. HOPEFX should extract the information model and create a responsive single-symbol/mobile flow rather than shrink this grid.

### Accessibility

There are some positive basics: native inputs, selects, buttons, and tables are used; the command palette focuses its input; a watchlist input exposes `aria-invalid`; and the chart library has touch handling. However, source inspection found no WCAG conformance statement, accessibility test, or axe/pa11y check in CI. [2] [3]

Specific risks include clickable table rows implemented as `<tr onClick>` without keyboard activation, D3 heatmap leaves activated by mouse click only, a clickable ticker rendered as a `<span>`, glyph-only link/remove controls whose accessible names depend on titles, sortable table headers implemented as clickable `<th>` rather than buttons with `aria-sort`, no observed live-region strategy for one-second quote updates, and reliance on green/red color for movement. Focus styling is limited to an amber border change and the global input outline is removed. These findings do not prove formal non-conformance, but there is no evidence to claim WCAG support.

### Performance and scale

The design has useful local optimizations: shared TanStack query keys in the browser, per-symbol API cache reuse, stale values during provider outages, bounded LRU caches, and isolated provider modules. The tradeoff is polling and fan-out: quote and watchlist widgets refetch every second, heatmap every 3 seconds, screener every 20 seconds, and 1D charts every 8 seconds. Full-market scans can request 1,500 rows; the browser then builds a D3 treemap or renders dense tables. The architecture uses ordinary HTTP polling, not streaming/websocket market data. [4] [7]

For HOPEFX, the polling cadence and fan-out must be replaced by the canonical market-data gateway, server-side subscription aggregation, freshness/quality flags, backpressure, visibility-aware polling, virtualization, and an explicit UI budget. Do not let every widget independently poll a provider.

## Licence and attribution

OpenTerminal is MIT-licensed with copyright notice `Copyright (c) 2026 OpenTerminal contributors`. The MIT text permits use, modification, distribution, and sublicensing, provided the copyright and permission notices remain in copies or substantial portions; it is provided without warranty. [14]

MIT covers the repository code, not the legal right to redistribute or commercialize every upstream data response, logo, news item, font, video, or provider endpoint. The README disclaims affiliation with Nasdaq, Yahoo, TradingView, FRED, Binance, CoinGecko, and other providers and directs users to respect each provider's terms. Any HOPEFX fork or copied component should retain the MIT notice and add a third-party notices file. A production data layer must independently clear provider licensing, redistribution, delayed-data, attribution, and commercial-use terms. [2]

The chart dependency is `lightweight-charts`; the repo disables its attribution logo in chart options, so this setting and the dependency's current attribution/licence requirements should be reviewed before copying the chart implementation. [7] [15]

## Integration estimate and limits

These estimates assume HOPEFX already has canonical identity, instrument, market-data, portfolio/risk, news/research, AI gateway, observability, and design-system services. They are for adapting the workspace ideas, not importing the public-data backend.

1. **Reference extraction and UX mapping: 1–2 engineer-weeks.** Map the widget taxonomy, global-symbol event, linked/pinned panels, command palette, layout persistence, and keyboard intent to the existing HOPEFX terminal shell.
2. **Production workspace prototype: 2–4 engineer-weeks.** Implement a responsive grid/stack with HOPEFX components, symbol context, loading/error/stale states, and a first chart/quote/news slice.
3. **Canonical data adapters and provenance: 3–6 engineer-weeks.** Replace Nasdaq/Yahoo/TradingView/FRED/RSS calls with canonical gateways, normalize instruments and currencies, attach entitlement/freshness/source IDs, and provide server-side fan-out control.
4. **Security, tenancy, portfolio, and AI integration: 3–6 engineer-weeks.** Replace the shared key and local SQLite with HOPEFX identity/authorization, canonical portfolio/risk services, secret management, audit events, and the HOPEFX AI gateway/policy layer.
5. **Mobile, accessibility, performance, and release hardening: 3–6 engineer-weeks.** Add responsive breakpoints/mobile flow, keyboard semantics, screen-reader names, live-region policy, virtualization, load tests, observability, and dependency/security review.

A narrow, read-only workspace reference is therefore approximately **8–14 engineer-weeks**. A production-grade multi-user HOPEFX terminal surface is more realistically **12–24 engineer-weeks**, before any order-entry or execution workflow. Treat these as planning ranges; the major uncertainty is how much of the canonical HOPEFX shell and service contracts already exist.

Hard limits of the inspected project are: no execution/order routing, no licensed execution-grade feed, no websocket stream, no multi-tenant authorization, no canonical audit trail, local single-node SQLite, average-cost rather than FIFO accounting, no Black-Scholes Greeks, no price alerts, no PostgreSQL alternative yet, no demonstrated mobile mode, and no demonstrated WCAG conformance. The README also acknowledges unresolved dependency advisories and external TLS/reverse-proxy requirements. [2]

## Recommendation for HOPEFX AI Hub

**ADAPT — Rank 5.** Adopt the **information architecture and interaction patterns**:

- global active symbol plus explicit linked/pinned panels;
- chart + quote + news + watchlist as a coherent symbol workspace;
- optional screener/heatmap/options/macro/calendar panels;
- keyboard command palette and shortcut-first navigation;
- draggable/resizable desktop workspace as an enhancement over the canonical shell;
- clear stale/error/provider-source affordances.

Replace or reject the parts that conflict with canonical HOPEFX systems:

- **Replace all public/indicative provider calls** with the canonical HOPEFX market-data gateway and security master. Preserve provider/source, timestamp, delay, confidence, and entitlement metadata.
- **Replace the local portfolio tracker** with the canonical portfolio, positions, risk, and audit services. Do not treat its average-cost P&L as execution or accounting truth.
- **Replace the Anthropic direct call** with the canonical HOPEFX AI gateway, policy controls, model routing, retrieval/tool permissions, prompt versioning, evaluation, and audit logging. Keep the idea of symbol-scoped context, but include only authorized, provenance-tagged data.
- **Replace shared API-key/local-file security** with canonical identity, tenant isolation, secrets, rate limits, and observability.
- **Rebuild mobile and accessibility behavior** instead of carrying over the desktop-only 12-column grid and mouse-oriented interactions.

This is a strong **workspace reference**, not a source of truth for prices, positions, compliance, execution, or investment advice.

## References

[1]: https://github.com/ErTasselli/OpenTerminal/tree/aed097c680cd8ec1c391ae06966babe7d6d91fc6 "OpenTerminal inspected revision aed097c"
[2]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/README.md "OpenTerminal README"
[3]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/server/src/index.ts "OpenTerminal API bootstrap"
[4]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/server/src/routes/market.ts "OpenTerminal market routes"
[5]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/web/components/Workspace.tsx "OpenTerminal workspace component"
[6]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/web/store/terminal.ts "OpenTerminal terminal store"
[7]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/web/components/widgets/ChartWidget.tsx "OpenTerminal chart widget"
[8]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/web/app/globals.css "OpenTerminal global CSS"
[9]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/server/src/routes/ai.ts "OpenTerminal AI route"
[10]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/server/src/routes/portfolio.ts "OpenTerminal portfolio route"
[11]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/server/src/auth.ts "OpenTerminal API-key auth"
[12]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/server/src/db.ts "OpenTerminal SQLite initialization"
[13]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/web/app/api/%5B...path%5D/route.ts "OpenTerminal Next API proxy"
[14]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6/LICENSE "OpenTerminal MIT license"
[15]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/aed097c680cd8ec1c391ae06966babe7d6d91fc6/package.json "OpenTerminal package metadata"
