# Front-end outstanding inventory

Measured 2026-12-14 on `main` at `3b97a712`, against the code, not only the
documents. Sources read: `docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md` (§C, §D,
§G, Appendix B), `docs/audit/FRONTEND_HANDOVER.md` ("What is left"),
`docs/ai/MASTER_OUTSTANDING.md` §A31, and the open pull requests that touch
`frontend/` (#442, #448). The capability figure comes from
`python scripts/frontend_capability_map.py`, which wins over any number here.

Status words: **missing** (no code), **partial** (some code, short of the
standard), **disconnected** (built, not reachable or not wired to its route),
**done** (built, wired and tested).

## Built in this change (branch `claude/project-thread-pawqrh`)

| # | Item | Was | Now | Test |
|---|---|---|---|---|
| 1 | Global status strip (§C): mode, engine, kill switch, feed age, model age, connection, each from its own route, "Unavailable" with the reason otherwise | missing | done (desktop top bar) | `src/test/status_strip_reads_real_routes.test.tsx` |
| 2 | Environment banner (§C): live mode labelled loudly, from `GET /api/health/live` | missing | done | same |
| 3 | Order ticket sends `Idempotency-Key`, reused while an outcome is unknown (§A31 item 7, frontend half) | missing: no frontend order path sent the header | done for the order form, the chart bot and voice trading | `src/test/order_ticket_sends_one_idempotency_key.test.tsx` |
| 4 | `/wallet` names the balance's source, shows a disagreeing ledger beside it, and shows an unmeasured balance as "Unavailable" (Appendix B; BALANCE-SOURCE-SPLIT) | partial: `balance ?? 0` drew a failed lookup as $0.00 and always said "broker" | done | `src/test/wallet_balance_names_its_source.test.tsx` |
| 5 | `DataTable` totals row, CSV export and column chooser (§D1), opt-in; used on `/audit` and `/sub-accounts` | missing | done (row drawer still open) | `src/test/datatable_totals_export_and_columns.test.tsx` |
| 6 | CORS allows `Idempotency-Key` so a cross-origin frontend can send it | missing | done | — (one header in `core/middleware.py`) |

## Still open

### Shell (batch 0)
| Item | Status | Note |
|---|---|---|
| Status strip on the mobile bar | missing | the strip is mounted from the desktop `TopBar`; the mobile header is in `App.tsx`, which #442 also edits |
| Global account and instrument context (§C) | missing | |
| Page header refresh, export and last-updated (§C) | partial | title and job sentence exist |
| Per-page error boundary; reset without a full reload (§S1 L4) | missing | one app-wide boundary in `App.tsx` reloads the window |
| `DataTable` row drawer; remembering the column choice per user (§D1) | missing | totals, export and chooser are built |
| No self-triggered reload on an idle Tier 1 page (§H) | missing check | Playwright run owed |

### Money and risk (batches 1 to 4)
| Item | Status | Note |
|---|---|---|
| Money confirms restate every figure and name the action, e.g. "Sell 0.50 XAUUSD" (§D3) | built for the order ticket and the position card (close, partial close, hedge) | `lib/positionActions.ts`; other money buttons (close-all, superadmin) not yet checked |
| Prices at the instrument's precision from `/api/trading/symbols` (§D8) | partial | `usePriceFormatter` / `formatInstrumentPrice` in `hooks/useInstrumentSpecs.ts` (decimals of the pip size); used by the position card. Other pages still `toFixed(2)` a price |
| Live-order approval page | in PR #448 | not duplicated here |
| Orders blotter filters, position drill-down | in PR #442 | not duplicated here |
| Hedge labelled a close on netting venues (§A31 item 6) | built after the refusal | the Hedge button was dead (it called a `tradingApi.hedgePosition` that did not exist); it now confirms, sends an Idempotency-Key and, on the 409, says "close the position instead". The card cannot say so before the first press: no route reports whether the account nets |
| 30 s single-use WebSocket ticket replaces `?token=` (§A31 item 10) | missing | needs the backend endpoint first |
| React serves `/docs`, `/pricing`, `/status` (§A31 item 5) | missing | backend routing change plus the pinned tests |

### Pages and capabilities (batches 5 to 11)
| Item | Status | Note |
|---|---|---|
| Backend routes no page calls | **783 of 1,475** unowned (`frontend_capability_map.py`, 2026-12-16; `/api/saved-views` now owned by `/orders`) | largest: `/api/superadmin` 76, `/api/monetization` 38, `/api/admin` 34, `/api/chat` 29, `/api/portfolio` 25, `/api/trading` 25, `/api/ml` 23 |
| GraphQL operations with no client | 15 | |
| Drill-down from every summary figure (P6) | partial | |
| Loading, empty, error, stale and unavailable states on every page (P8) | partial | |
| Real data only outside the AI pages (P5) | partial | enforced on AI pages only |
| Appendix B targets for non-Tier-1 pages | missing | owed by each batch owner |

### Owner-asked surfaces and design (FRONTEND_HANDOVER §4, §5)
| Item | Status |
|---|---|
| AI room on the assistant page showing only real AI activity | missing |
| AI participants in Community with a visible badge | missing |
| Live news in Community, AI-tagged with attribution | missing |
| Motion, elevation and rounded transparency | missing |
| Density reaching every size (DENSITY-CANNOT-REACH) | done: `frontend_size_ratchet.py --check` reads 0 |
| Colour literals outside the token layer | partial: 607 literals in 83 files on `claude/frontend-completion` (`frontend_colour_ratchet.py --check`; 612 in 97 on `main`) |
| Generative UI: card bodies for the other 3 chat tools | partial |
| Camera consent stored and revocable (hard-coded `consented: true`) | missing; waits on the owner's consent design |

Out of scope here: the dashboard's Dependabot majors (React 19, recharts 3,
vitest 5), which are a separate job.
