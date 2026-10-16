# OpenTerminal reference review and HOPEFX crosswalk

Date: 16 October 2026 (Africa/Lagos).
Reference: https://github.com/ErTasselli/OpenTerminal, pinned at `aed097c680cd8ec1c391ae06966babe7d6d91fc6`,
shallow source checkout at `/home/user/refs/OpenTerminal`. Licence: MIT (root `LICENSE`).
Policy this review serves: `docs/ai/REFERENCE_INTEGRATION_POLICY.md` (rules R-1..R-14).
Owner finding this consolidates: the OpenTerminal review of 16 October 2026.

**What this was:** a source review. **What it was not:** an installation, a runtime demonstration, a
penetration test or a dependency audit. No HOPEFX code or remote instruction was modified by the review.
Capabilities are graded with the vocabulary in the policy: advertised / source-confirmed / test-proven /
runtime-proven / not established.

**The classification that matters:** OpenTerminal is a **financial research dashboard**, not a shell
execution tool and not an OS terminal. It does not grant agents general code execution or multi-agent
orchestration, and its AI route is a context-fed Anthropic chat request that declares no callable tools.
It can inform a typed adapter and existing operational screens. It cannot be presented as an execution
feed, an MCP tool provider or an institutional data source.

## Findings verified in the pinned source by this programme

| Claim | Verification | Grade |
|---|---|---|
| 15 widget types, linked symbols, add/remove, persisted Zustand state | `web/store/terminal.ts` — `WidgetType` union has 15 members (`quote, chart, watchlist, news, heatmap, screener, crypto, macro, options, portfolio, ai, calendar, insider, tv, recap`) | source-confirmed |
| Cache is bounded and stale-on-error | `server/src/cache.ts` — `MAX_STORE_ENTRIES = 1000`, `MAX_STALE_ENTRIES = 1000`; expired fresh entry triggers a fetch; a **failed** fetch can return last-known data | source-confirmed |
| Stale data carries no freshness envelope | `cache.ts` — the stale path returns the value with **no timestamp of its own, no age limit, no stale flag, no background revalidation**. Stale-on-error, not stale-while-revalidate | source-confirmed |
| Provider fallback is sequential and in-process | `server/src/providers/registry.ts` — tries providers in order, keeps latency/failure statistics in process memory (reset on restart) | source-confirmed |
| The market API is broad | `server/src/routes/market.ts` — 23 routes (`grep -cE "\.(get\|post)\("`; note the file writes `.get(`/`.post(` without a `router.` prefix on the same line, which is why a naive `router\.(get\|post)\(` count returns 0) | source-confirmed |
| The AI route declares no tools | `server/src/routes/ai.ts` — a single Anthropic completion request; no `tools` field, so the model cannot call anything | source-confirmed |
| The gold proxy is labelled honestly | `providers`/macro map use `GLD` for gold and `UUP` for the dollar, and the label reads "Gold (GLD)" rather than "Gold" | source-confirmed |
| Portfolio is a manual tracker | `server/src/routes/portfolio.ts` — SQLite transaction log, average-cost positions, sells capped at held quantity during aggregation; prices and quantities are SQLite `REAL` | source-confirmed |
| Access control is a shared secret | `server/src/index.ts` binds localhost by default; portfolio and AI routes check one shared API key which the Next proxy injects | source-confirmed |
| Public data is delayed/indicative, with redistribution caveats | README states it, including that its "no API keys" claim concerns market-data setup while the optional AI feature needs credentials and may cost money | advertised |
| Nothing was run | No install, no server start, no request issued, no test executed against OpenTerminal | — |

## Crosswalk against HOPEFX capabilities

Status vocabulary: **existing** (HOPEFX has it and it works), **partial** (a foundation exists, the
complete workflow does not), **missing** (no equivalent found), **incompatible** (exists in a form that
must not be ported), **deferred** (recorded in the backlog, not authorized), **blocked** (an external
dependency is unavailable).

HOPEFX-side evidence is what was measured on this branch: the live route surface from
`GET /openapi.json` on the running stack, the page files on disk, and the policy tests. Where a claim is
about runtime quality rather than existence, it says so.

| OpenTerminal capability | HOPEFX today | Status | What would close it |
|---|---|---|---|
| Workspace composition, 15 widget types, linked symbols, saved layouts (`store/terminal.ts`, `Workspace.tsx`) | HOPEFX has its own approved workspace and intelligence workspaces (86 page modules under `frontend/src/pages/`, 20 AI workspaces under `pages/intelligence/workspaces/`). The owner's approved redesign stands. | **incompatible by design** | Nothing. Adapting individual *patterns* (synchronised symbol, panel-level provenance) is allowed; a second layout engine is not (R-13). |
| Charts, quotes, OHLCV | `/api/trading/ohlcv/{symbol}`, `/mobile/api/v2/quotes/{symbol}`, `AIChartDashboard.tsx`, charts module | **existing** | — |
| Watchlist | `Watchlist.tsx`, `/api/ai-notifications/watches` (7 routes) | **existing** | — |
| News and news calendar | `NewsSentiment.tsx`, `/api/news/*` (13 routes incl. `/api/news/calendar`) | **existing** | — |
| Economic calendar | `EconomicCalendar.tsx`, `/api/calendar/*` (8 routes) | **existing** | — |
| Macro research | `/api/data-layer/macro`, and 9 macro routes | **partial** | A typed agent-facing macro tool with the R-3 provenance envelope. |
| Crypto sentiment | `NewsSentiment.tsx`, `/api/advanced/cot-sentiment` and 5 more sentiment routes | **existing** | — |
| Research workflows / notebooks | `ResearchPage.tsx`, `/api/research/notebooks` (10 routes) | **existing** | — |
| Screener | Live route surface has **no** screener endpoint (the two `screen` matches are journal screenshot routes) | **missing** — REF-04 | A screener built on committed or entitled data, with provenance. Deferred under the freeze. |
| Heatmap | No heatmap route or page found | **missing** — REF-04 | Same as above. |
| Options chain | No options route or page found | **missing** — REF-04 | Would need an entitled options feed first (R-7). |
| Insider activity | No insider route or page found | **missing** — REF-04 | Same as above. |
| Provider health / fallback observability | HOPEFX has health checking and feed configuration; a *per-feed, durable* latency/failure surface was not established here | **partial** — REF-03 | Durable per-feed health, shown in the UI, honest about restarts (OpenTerminal's resets on restart). |
| Cache with stale-on-error | HOPEFX's own data paths and their freshness handling | **incompatible** | Do **not** port the stale-on-error behaviour without an envelope (R-4/R-5). |
| AI assistant widget (active symbol + best-effort quote into one Anthropic call) | HOPEFX's own gateway, streaming, memory and cancellation, with the policy-bound tool layer | **incompatible** | Nothing to port. Importing a second AI stack would be R-9/R-13. |
| Portfolio tracker (SQLite REAL, manual) | HOPEFX's ledger, paper broker and accounting | **incompatible** | Nothing. Not a broker, not a ledger (R-9). |
| Shared-secret route auth + localhost bind | HOPEFX per-user authorization with tenant separation | **incompatible** | Nothing. Never a tenant security model (R-8). |
| Next.js/Express/SQLite stack | HOPEFX is React/Vite + FastAPI/SQLite/Redis | **incompatible** | Deliberate adapters or ports only; no framework replacement. |

**Net result: no OpenTerminal component is adopted by this review.** Four capabilities are genuine gaps
(macro tooling at agent level, screener, heatmap, provider health), all recorded as deferred work under
the feature freeze rather than built now, and three patterns are explicitly classified as incompatible
so they cannot be absorbed by accident during a later change. That is the honest outcome of a gap
analysis: the useful part is what HOPEFX should *not* inherit, and the deferred list is where the
additions live if the owner authorizes them.

## What HOPEFX must never inherit from this reference

1. `cached()` returning last-known data with no age and no flag (R-4, R-5).
2. `GLD`'s price reaching a gold execution or risk decision (R-6).
3. One shared secret standing in for per-user authorization (R-8).
4. The SQLite REAL portfolio tracker in place of the ledger (R-9).
5. A second AI stack beside the gateway (R-9, R-13).
6. Any claim that this dashboard provides code execution, MCP tools or execution-grade data.
