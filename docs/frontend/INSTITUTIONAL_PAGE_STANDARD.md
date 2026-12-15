# Institutional page standard

- Status: in force from 2026-12-07 (owner instruction; details decided by the
  frontend agent and recorded here so the owner can overturn any of them).
- Decision record: [ADR 0073](../decisions/0073-one-sidebar-entry-is-one-page-grouped-navigation-replaces-the-hubs.md)
  covers navigation. Everything else in this file is a standard. It can be
  amended in a pull request that changes this file.
- Generated appendix: [CAPABILITY_MAP.md](CAPABILITY_MAP.md), produced by
  `python scripts/frontend_capability_map.py --write`.
- Each requirement is marked with one of three states:
  - **[ENFORCED]** a named check fails when the requirement is broken.
  - **[IMPLEMENTED]** the code exists, but no check holds it in place.
  - **[SPECIFIED]** written down, not yet built. Section G names the batch that
    owns it.

The owner's complaints were these. Pages were not independent and offered no
drill-down. The UI showed too little of what the backend can do. The sidebar
opened hub pages that held more pages. The platform should look and work like
an institutional terminal, with real data only. There should be one assistant
page per role. Work in progress was lost on refresh and on navigation.
Each section below answers one of these.

---

## 1. Institutional basis

The product is modelled on the terminals that trading desks use (Bloomberg
Launchpad, Refinitiv Workspace, the order and execution management systems
from FlexTrade, Charles River and Eze, and prime-broker portals). It copies four
habits they share. It does not copy their look.

1. **Blotters.** Orders, fills, positions, alerts and audit events are dense,
   sortable and filterable tables with a totals row. Each row opens the record
   behind it.
2. **Drill-through.** Every figure on screen links to the record that produced
   it. Examples: a P&L cell opens its fills, an exposure opens its positions, a
   refusal opens the risk decision. A number you cannot open is a claim.
3. **Linked context.** A page reads the shared account and instrument context
   when the user has set one. It never needs another page to set it first
   (contract rule P3).
4. **Workspace groups.** Navigation is grouped by job (trade, monitor risk,
   research, administer). It is not a menu of features.

## 2. The page contract

Every routed page meets all of these rules. A page that cannot meet a rule
records the exception in its row in Appendix B, with the reason.

| # | Rule | State |
|---|---|---|
| P1 | **One sidebar entry is one page.** A routed page is a row in exactly one sidebar group, or it is on the reasoned exemption list (flow steps, detail records, public pages). No route renders a page whose only content is links. | [ENFORCED] `frontend/src/test/sidebar_lists_every_page.test.tsx` |
| P2 | **A job sentence.** Each page has one sentence in `navDescriptions.ts` that says what it is for. The sidebar, the palette and the assistant's page catalogue all read it. | [ENFORCED] same test; `scripts/ai_platform_catalogue.py --check` |
| P3 | **Independent.** A page loads its own data. It works when opened cold from a deep link, a bookmark or a reload. It may read the global context but supplies its own default when that context is empty. | [SPECIFIED] Appendix B column "must not depend on" |
| P4 | **The standard frame.** Every page uses `PageShell`: header, width, footer and the related-pages footer. | [ENFORCED] `scripts/frontend_page_shell_ratchet.py --check`. One page is exempt, `/terminal`, by owner decision. |
| P5 | **Real data only.** A figure comes from a named route or shows "Unavailable" with the reason. No literal stands in for a live value. | [ENFORCED] for the AI pages by `ai_pages_show_no_fake_live_figures.test.ts`; [SPECIFIED] for the others |
| P6 | **Drill-down.** Each figure or row that summarises records opens those records in a detail drawer, a detail route (`/positions/:id`, `/orders/:id`) or a filtered blotter. | [SPECIFIED] |
| P7 | **Owns its capabilities.** The backend routes the page exists to expose are listed against it in Appendix A. A route that no page owns is a gap with a batch number. | [ENFORCED] as a measurement by `scripts/frontend_capability_map.py`. It does not block, because other lanes add routes. |
| P8 | **States.** Loading, empty, error, stale and unavailable are each shown and distinguishable (section D5). | [SPECIFIED] |
| P9 | **State continuity.** URL, draft and server state follow section S. Leaving a page and coming back, or reloading it, restores what the section says it restores. | [IMPLEMENTED] mechanism (section S3); per-page adoption in section G |
| P10 | **No colour, size or emoji literals.** | [ENFORCED] by the colour, size and emoji ratchets |
| P11 | **Every control is named.** | [ENFORCED] by `npm run lint` and `frontend/a11y-debt.json` |
| P12 | **Money actions confirm with the figures** (section D3). | [SPECIFIED]; the kill switch and controls already use `lib/controlConfirms.ts` |

### Definition of complete (template; Appendix B fills it per page)

```
Route / roles:            /orders · trader, admin, superadmin
Job (one sentence):       …
Owns (Appendix A):        GET /api/trading/orders, GET /api/trading/orders/{id}, DELETE …
Primary result:           the thing on screen that answers the job
Drill-downs:              row → /orders/:id; fill → fill record; refusal → risk decision
Actions:                  cancel working order (confirm with figures); export CSV
Live data:                order status changes (ws or poll ≤ 5 s), quote age
State continuity:         URL: status filter, symbol, sort · draft: none · server: none
Must not depend on:       another page having set the account or symbol
```

### Scoring checklist (score a page, 0–2 per line, 24 maximum)

1. It has a job sentence, and the page does that job above the fold.
2. It opens cold from a deep link, with no dependence on another page.
3. Every figure has a source, or shows "Unavailable" with the reason.
4. Each summary opens the records behind it.
5. Blotters follow D1: sort, filter, column chooser, export, totals, row detail.
6. Money and destructive actions restate the figures before confirming.
7. Loading, empty, error, stale and unavailable states are distinct.
8. Timestamps show their timezone. Prices and quantities use the instrument's
   precision.
9. Back and forward, reload and return restore the state section S lists.
10. It is keyboard-operable and every control has a name.
11. It uses the shell frame and tokens only.
12. Every capability in Appendix A for this page is reachable from it.

Sixteen is the bar for "complete". Anything below it goes to a batch in
section G.

### The 30-method tiered page test checklist

Copied verbatim from the top of `PAGE_TRUTH_TABLE.md` (the browser-measurement
agent's file, measured 2026-12-07 on origin/main `d47aaaf5e`; session scratchpad,
not in the repository). Only this checklist and its tiering are copied; the
table's per-route verdicts are evidence, not a standard, and are summarised in
the Audit input table instead.

Run these, in this order, on every page. Record a result per method per page; "NOT RUN" with the reason, never blank, never inferred as pass.

| # | Method | What to do | Pass means |
|---|---|---|---|
| 1 | Cold deep-link independence | Fresh context, session restored from cookie + persisted store, go straight to the URL with nothing else visited | Page renders its own data; nothing sends the user elsewhere to finish |
| 2 | Network truth | Record path, status, latency, size of every `/api` call; diff response fields against what is rendered; compare to `/openapi.json` | Every material field the backend returns is shown or deliberately omitted; no 4xx/5xx on the happy path |
| 3 | Backend capability gap | List routers/GraphQL/WS in the same domain that no page surfaces | None, or each is justified |
| 4 | Control wiring | Click every button/tab/toggle (mutations mocked); record request / navigation / dialog / DOM change | No control produces NO-EFFECT |
| 5 | Drill-down depth | summary -> detail -> history/export reachable | Each level exists where the backend has it |
| 6 | States | loading, empty, backend-error (inject 500 on every `/api` call), at 1280 / 1920 / 390 | Each state is explicit and truthful; no endless spinner; no horizontal scroll |
| 7 | Live behaviour | WS opened? frames? polling? does the text change | Live where it claims live; staleness visible |
| 8 | Existing automated evidence | Which vitest/pytest names the page; behaviour or render-only | Behaviour test exists |
| 9 | Data correctness | Rendered vs API; recompute derived figures; sign/unit/rounding | Equal |
| 10 | Cross-page consistency | Same figure on two pages equals | Equal |
| 11 | Role/permission | Server refuses what the UI hides; plan gate | Server-side refusal |
| 12 | Tenant isolation | Two users, each only own data | Isolated |
| 13 | Session/auth lifecycle | Expiry, refresh, logout, revoked token | Clean re-auth, no data flash |
| 14 | Input validation/boundaries | 0, negative, huge, string, XSS, empty | Refused with a precise message |
| 15 | Safety interlocks visible | kill switch, halted, stale price/model, paper vs live, confirmations, idempotency | Visible on the page that can act |
| 16 | Error taxonomy | 400/401/403/404/409/422/429/500/502/504/timeout each worded differently | Distinct, actionable text |
| 17 | Performance | latency, payload, render cost | No call over 1 s on the happy path |
| 18 | Resilience | offline, slow, WS drop, backend restart, partial failure | Degrades visibly, recovers |
| 19 | State persistence | reload, sidebar away-and-back, back/forward, filters in URL, 3 min idle (does the page reload/remount/reset itself), in-flight work survives leaving | State kept; no self-refresh |
| 20 | Tables/blotters | sort/filter/search/columns/pagination/CSV/totals/timezone | Present where the data is tabular |
| 21 | Charts | data correctness, timeframe, zoom, tooltips, empty | Correct and honest |
| 22 | Time/locale | timezone, formats, DST | Consistent, labelled |
| 23 | Accessibility | names on controls, keyboard, focus, contrast | No unnamed control |
| 24 | Visual/layout | both themes, three density tiers, widths | No overflow, tokens only |
| 25 | Content truthfulness | no hard-coded/fake live figures; copy matches behaviour | Every figure sourced or "Unavailable" |
| 26 | Navigation/wayfinding | no page inside a page; tab title; breadcrumbs | One purpose per page |
| 27 | Auditability | action leaves an audit/ledger entry visible | Entry exists |
| 28 | Security surface | no secrets / other users' ids in DOM or responses; unsafe HTML; protected state-changing calls | Clean |
| 29 | Console/runtime health | console errors, page errors, memory growth over 2-3 min | Clean |
| 30 | End-to-end job | e.g. place a paper order, see it in positions, P&L, history | Whole job completes |
| P | Persistence columns (owner-reported class) | after reload / after sidebar away-and-back / after back-forward / after 180 s idle (self-reload? remount? full-document requests?) / in-flight action survives leaving / chat: conversation after navigate-away, reload, relogin and where it is stored | Nothing the user typed or started is lost; nothing refreshes itself |

Tiering used: Tier 1 (trade/terminal, orders, positions, risk, engine, account/balance, both assistant pages, main dashboard): all 30. Tier 2 (analytics, backtesting, ML/AI, admin/superadmin consoles): 1-10, 15-20, 26, 29, 30. Tier 3 (rest): 1-4, 6, 16, 26, 29. Persistence (P) was applied to every page that was driven in a browser.

---

## N. Navigation — [ENFORCED] (ADR 0073)

- **N1.** There are ten labelled, collapsible groups. Groups start expanded,
  and a collapsed group is remembered per browser. The group that holds the
  current page is always open. Search, favourites and recents stay.
- **N2.** The old hub paths redirect: `/analytics` goes to `/performance`,
  `/community` to `/leaderboard`, `/account` to `/profile` and `/operations`
  to `/admin`.
- **N3.** `pages/Hub.tsx` is deleted. `navConfig.ts` has no `hub` field and no
  `HUBS`.
- **N4.** `VITE_HUB_ENABLED` no longer hides a sidebar row.
- **N5.** `navConfig.ts::itemVisibleToRole` is the one visibility rule. The
  command palette reads the same `NAV_ITEMS`.

### E. Role information architecture (the sidebar trees, in order)

**Trader** (signed in), 59 rows:

| Group | Rows |
|---|---|
| Trading | Dashboard · Trading Terminal · Trade · Terminal · Orders · Watchlist · Alerts · Bot · Journal |
| Portfolio & Analytics | Portfolio · Performance · P&L · TCA · Transparency |
| Risk | Risk Calculator · Prop Firm · Correlation |
| Markets & Research | Calendar · News · Signals · Geopolitical · Research · Replay |
| Strategy Lab | Backtest · Walk-forward · A/B Testing · Strategy Builder · Indicators · Pattern Detector |
| AI | **Assistant** · AI Workspace · Intelligence · Nuclear |
| Community | Leaderboard · Copy Trading · Marketplace · Teams · Community Rooms · Affiliate |
| Account | Profile · Settings · Wallet · Notifications · KYC · Sub-accounts · Elite · Upgrade · Support · Academy · Mobile App · Docs · System Status |

**Admin** sees the trader tree plus the **Operations** group: Admin · Audit ·
Security · Auto-heal · Observability · ML Ops · Red Team · Support Console ·
White-label.

**Superadmin** sees the admin tree without the trader Assistant row, plus the
**Super Admin** group: AI Core · Master Control · Reliability · **Admin
Assistant** (added with the chat change). Every superadmin-only area sits in
this one group and nowhere else. Plan-locked rows stay visible and route to
`/upgrade`. A locked row never disappears.

### Merge proposals (not done; each needs its own change)

| # | Proposal | Why |
|---|---|---|
| M1 | Merge `/trade`, `/trading-terminal` and `/terminal` into one ticket-and-chart workspace with layouts | three pages do the same job |
| M2 | Merge `/performance` and `/pnl` | both are realised P&L over time |
| M3 | Fold `/positioning` into `/portfolio` | it is a fragment of positions |
| M4 | Fold `/dashboard/reliability` into `/reliability` | duplicate |
| M5 | Split `/master-control` (50 owned and 199 shared capabilities in Appendix B) into one page per area: users, trading engine, ML, security, financial, flags, logs | a tabbed container is a hub with extra steps |
| M6 | Split `/intelligence` (14 workspaces), `/ai-workspace` and `/ai-core` the same way | as M5 |

---

## C. Global shell

| Element | Specification | State |
|---|---|---|
| Status strip | A persistent strip under the top bar showing the paper or live mode, the engine state, the kill switch, the market-data feed age, the model age and the connection. Each item names its source route (`/health`, `/api/kill-switch/status`, `/api/ml/health`, the `/ws/live` socket state). An item that cannot be measured shows "Unavailable" with the reason. It is never green by default. | [ENFORCED] `components/system/StatusStrip.tsx`, mounted from the desktop `TopBar`; `src/test/status_strip_reads_real_routes.test.tsx` (2026-12-14). The mobile header does not show it yet |
| Environment banner | Paper is labelled quietly and live is labelled loudly. The mode comes from the server, never from a build flag. | [ENFORCED] `LiveBanner` in `StatusStrip.tsx`, same test (2026-12-14) |
| Global context | The account and instrument are held in the store. A page reads them but always has its own selector with a sensible default (P3). | [SPECIFIED] batch 0 |
| Command palette | Searches pages and actions from `NAV_ITEMS`. | [IMPLEMENTED] `components/CommandPalette.tsx` |
| Notifications entry | In the top bar, reading `/api/notifications` and `/ws/notifications`. | [IMPLEMENTED] |
| Page header | Title, job sentence, last-updated time, refresh and export, all in `PageShell`. | partial: title and job are [IMPLEMENTED]; refresh, export and last-updated are [SPECIFIED] |
| User / role menu | In the top bar. | [IMPLEMENTED] |

## D. Interaction patterns

- **D1. Blotter.** Use `components/DataTable.tsx`. It must offer sort,
  per-column filter, a column chooser (choice kept per user, section S), CSV
  export of the rows on screen, a totals row for money columns, and either
  pagination at 50 rows or virtualisation above 500. A row opens the detail
  drawer, never a modal. [IMPLEMENTED 2026-12-14, opt-in: `Column.total` draws a
  totals row over every row, `exportFilename` adds a CSV export, `columnChooser`
  adds a column chooser (not yet remembered per user);
  `src/test/datatable_totals_export_and_columns.test.tsx`. Adopted on `/audit`
  and `/sub-accounts`. SPECIFIED: the row drawer.]
- **D2. Drawer, modal or inline.** A drawer shows a record and keeps the
  blotter visible. A modal is only for a decision that blocks: a confirmation,
  or an unrecoverable choice. Inline expansion is for at most three extra
  fields. A detail route (`/orders/:id`) exists for anything that must be
  linkable.
- **D3. Money and destructive confirmation.** Use `ConfirmDialog` and
  `lib/controlConfirms.ts`. The dialog restates the exact figures: symbol,
  side, size in lots and units, price or "market", the stop, the risk in
  account currency, and the account. The confirm button names the action
  ("Sell 0.50 XAUUSD"). Typed text never fires a control.
- **D4. Forms.** Validate on blur and on submit. Show the error under the field
  and in a summary at the top. A server refusal is shown verbatim with its
  reason. Never clear the form on error.
- **D5. States.** `Skeleton` while loading, `EmptyState` (which says why it is
  empty and what to do), `ErrorBanner` (which names the route and the status),
  `StaleDataNotice` and `DataAge` (the age of the data, beside it), and
  "Unavailable" with the reason. No state shows as a blank panel.
- **D6. Charts.** `lightweight-charts` with a range selector and tooltips. A
  flat or empty series is labelled as such (`lib/barQuality.ts`), not drawn
  silently. Time conversion goes through `lib/chartTime.ts` only.
- **D7. Time.** Every timestamp shows its timezone. Relative time is used only
  beside an absolute time.
- **D8. Precision.** Prices use the instrument's precision from
  `GET /api/trading/symbols`. Quantities are shown in lots and units. Money
  uses two decimals in the account currency. Never `toFixed` a price with a
  literal.
- **D9. Keyboard.** `Cmd/Ctrl-K` opens the palette and `/` searches the
  sidebar. The kill-switch hotkey is unchanged. Blotters support arrow keys
  and Enter, which opens the row.
- **D10. Messages.** A toast is for success and for background events. An
  error that the user must act on is shown inline, next to the thing that
  failed.

---

## S. State continuity — the "work is lost" defect class

### S1. Causes found in this tree

| # | Cause | Where | Status |
|---|---|---|---|
| L1 | All page state is held in component `useState`, so it is destroyed when the route changes. Filters, tabs, selection, results and drafts go with it. | every page | Tier 1 is converted in this change (section G). The rest are batched. |
| L2 | The chat conversation is held in the `useChatStream` component state. Leaving the assistant drops it. The server holds history only in process memory (`api/chat.py` `_agents`) and has no read route, so nothing can reload it. | `components/chat/core/useChatStream.ts`; `api/chat.py` | the frontend half is fixed in this change; the backend contract is S4 |
| L3 | **Self-triggered reload: stale chunk.** After a deploy, opening any page that has not been visited yet hits a missing chunk, and `tryChunkReload` calls `window.location.reload()`. Everything unsaved is lost. | `frontend/src/lib/chunkReload.ts:39,43` via `App.tsx:245` | tamed: drafts persist (S3), so the reload no longer loses them |
| L4 | **Self-triggered reload: error boundary reset.** One page render error replaces the whole app, and "Reset" calls `window.location.reload()`. | `frontend/src/App.tsx:225-258` | [SPECIFIED] batch 0: one boundary per page, and reset re-renders that page without a reload |
| L5 | **Forced navigation: session end.** A definite refresh rejection calls `window.location.replace('/login?next=…')`. This is correct when the session has really ended. The draft survives for the same user and is cleared on logout or when the user changes. | `frontend/src/hooks/useApi.ts:341-345,404,416` | kept on purpose |
| L6 | Scroll position is not restored on back or forward. | app shell | fixed in this change (S3) |

No `key` on the router outlet, no service-worker update reload and no
store-reset on websocket reconnect were found by
`grep -rnE "location\.reload|location\.(assign|replace)|key=\{(location|pathname)|serviceWorker"`.
That search is a candidate list. It is not a runtime proof, which is the
browser agent's job.

### S2. Where each kind of state lives

| State | Lives in | Restored on back/forward | on reload | on re-login |
|---|---|---|---|---|
| Filters, tab, sort, selected entity, range, symbol | URL query (`useUrlState`) | yes | yes | yes, from a link |
| Unsent drafts (order ticket, forms), column choices, layout | per-user store (`usePersistedDraft`, store key `drafts`) | yes | yes | **no**: cleared on logout or a user change |
| Chat conversations and their list | server, per user and session (S4). Until then, a per-user store copy. | yes | yes | only once S4 lands |
| Scroll position | session storage per history entry | yes | yes | no |
| In-flight chat stream | a module-level controller outside the component | the reply keeps streaming and is there on return | no: the request ends with the page | no |

**Never restored as live:** an order ticket comes back as a marked **unsent
draft** and never submits itself. Its draft is cleared when the submit is
sent, not when it succeeds, so a reload while the outcome is unknown cannot
offer the same order again. The idempotency key and any confirmation state
are never stored. A restored price is fetched again, and a stale one is
labelled. No token, password or secret is ever stored by these mechanisms.

### S3. The mechanism, [IMPLEMENTED] in `frontend/src/lib/continuity.ts`

- `useUrlState(key, default)` keeps one value in the query string, with
  `replace` history. The default value is never written to the URL.
- `usePersistedDraft(scope, initial)` keeps a value in the existing zustand
  store under `drafts["<userId>:<scope>"]`. That store is already persisted to
  `localStorage` as `hopefx-store`, so no second state library is added. The
  hook refuses any value with a field shaped like a secret (password, token,
  key, OTP, card, PIN, idempotency). `clearAuth()` empties it, and another
  user's key is never read.
- Each assistant conversation is stored under
  `chatThreads["<userId>:<profile>:<conversationId>"]`, written by
  `components/chat/core/useChatStream.ts`. Leaving the page no longer aborts
  the reply that is streaming, which finishes into the store. **Stop**
  still works on return. Persisted conversations keep the last 100 turns,
  drop image previews, and label a reply that a reload cut off.
- `useScrollRestoration()` is mounted once in `App.tsx` and restores the
  scroll position on back and forward.

**Adopted in this change (Tier 1):**

| Page | What now survives leaving and reloading |
|---|---|
| order ticket (`OrderEntryForm`, on `/trade`, `/trading-terminal`, `/terminal`) | an unsent ticket, restored and marked, which never submits itself. It is cleared when the order is sent. |
| `/orders` | tab and page, in the URL |
| positions (`PositionsTable`, on `/trade` and `/portfolio`) | filters, search and sort. These are per user and never include a selection or an action. |
| `/risk-calculator` | symbol, risk %, stop, target and leverage. The balance and entry price are read live again. |
| `/assistant` and every surface on the chat core | the conversation, and a reply that was still streaming |
| every page | scroll position on back and forward |

`/dashboard` has no input state of its own, and gets scroll restoration only.
`/bot` engine state is server state and is read again on return.

**Evidence:** `npx vitest run src/test/state_continuity.test.tsx` passes 10
of 10. On the previous tree 5 failed: draft restore, per-user and logout,
persisted to storage, ticket restore, and the reply that finishes after
navigation. The other 5 hold on both trees and are positive controls.
**Not yet proven in a browser.** The "no self-triggered reload while idle"
check is owed (section H).

### S4. What the backend must provide for chat (owner: the chat/backend lane)

The existing routes are `POST /api/chat`, `POST /api/chat/stream`,
`DELETE /api/chat/history`, `/status`, `/notices` and `/feedback`. **There is
no route that reads history or lists conversations**, and history is held in
process memory, so it is lost on restart. "After logging in again" needs all of
the following:

- `GET /api/chat/conversations` returns `[{session_id, title, updated_at,
  message_count}]` for the caller only.
- `GET /api/chat/conversations/{session_id}/messages?before=&limit=` returns
  `[{id, role, content, created_at, citations?, model?}]`, scoped to the
  caller. A 404 does not distinguish "missing" from "not yours".
- `DELETE /api/chat/conversations/{session_id}`.
- Durable storage keyed on (authenticated `sub`, `session_id`). It must survive
  a restart and must never be shared across users (CLAUDE.md
  "CHAT-SHARED-HISTORY").

The superadmin assistant needs the same routes under its own profile.

---

## Chat: one conversation page per role — [IMPLEMENTED, two gaps]

**Rule.** Each role has one conversation UI and one history. Image input,
lookups, model route, feedback and (for the superadmin) commands are modes or
tools inside it. Every other place that used to hold an assistant chat is now a
launcher or a link that opens that page. Community rooms (`/chat`) are people
talking to people, not the assistant, so they stay a separate page.

| Role | The page | What it is |
|---|---|---|
| Member, admin | `/assistant` | `pages/AIAssistant.tsx`, on `components/chat/core/` |
| Superadmin | `/admin/assistant` | `pages/AdminAssistant.tsx`, wrapping `pages/superadmin/AIAssistantSection.tsx` whole. A superadmin who opens `/assistant` is redirected here |

Where every earlier surface went (MERGED, not deleted):

| Earlier surface | Its conversation | Now |
|---|---|---|
| `/ai-workspace?tab=assistant` and `/ai-assistant` | session `assistant` | redirect to `/assistant` |
| Floating support widget | session `support` | a launcher that fires `OPEN_ASSISTANT_EVENT`; the shell opens the role's page. Its four suggestion chips are gone (minor gap) |
| Ask AI on `/intelligence` | session `command-center` | a link to `/assistant`, model route badge kept |
| `UnifiedChatPage` AI tab | its own off-core send, a decorative model picker | `/assistant` (the page file is deleted) |
| `UnifiedChatPage` admin panels | — | already Master Control tabs; nothing lost |
| `UnifiedChatPage` rooms | — | `ChatPage` at `/chat`, titled Community Rooms |
| Master Control `ai-assistant` tab | `AIAssistantSection`: commands, read-only lookups, CONTROL confirmation cards, capability dashboards | moved whole to `/admin/assistant`; the tab is now a link to it |
| Generation Workbench follow-up | per `generationId` | **GAP**: still its own `<AIChat>`, because a follow-up is bound to one generation and the assistant page has no generation context yet |
| Presence panel voice | — | **GAP**: still its own voice path |

**UnifiedChatPage inventory** (1,138 lines, deleted in this change; every
capability has a home):

| Capability in UnifiedChatPage | Now |
|---|---|
| AI chat (`aiAssistantApi.send`, off-core, session per page) | `/assistant` on the chat core (streaming, images, feedback, model route) |
| Model picker (Auto / Hosted / Ollama) and Agent/Chat mode toggle | dropped: both were decorative, never sent with the message. The real route is shown by the core's model-route badge |
| Suggestion cards, intro message, new chat, sidebar search | `/assistant` has its own suggestions and new conversation |
| Community rooms: list, history, live WebSocket, send | `/chat` (`ChatPage`). The live frame is read in the server's nested shape; UnifiedChatPage read it flat and crashed (M-01) |
| Mark a room read on open (`chatApi.markRead`) | added to `ChatPage` in this change (it was missing there) |
| Admin panels: overview, users, ml-ai, audit, security, trading, financial, feature-flags, logs, platform, reliability | Master Control tabs of the same names (`overview`, `users`, `ml-ai`, `audit-trail`, `security`, `trading-engine`, `financial`, `feature-flags`, `logs`, `platform`, `reliability`) |

**AIAssistantSection** (5,149 lines) moved whole, so all of its tabs are
on `/admin/assistant`: AI Chat, Model Chain, Budget, Capabilities, Evals,
Council, Departments, Telemetry, Call History, Cache, Self-Context, Agents,
Tasks, Proposals, Diagnostics, Integrations, Model Health, Schedules, Memory,
Notices, Presence, Market Intel, Agent Thread, Defensive, Review Queue, Vision,
Agent Mode, Task Runner, Nucleus, Workspace, Verification, Authority, Instances,
Orchestration (34).

Not merged and why: `AIAssistantSection` keeps its own streaming instead of the
chat core. Moving it onto the core is a change to the superadmin command path
(CONTROL cards, confirmation), which needs its own review. Images, model route
and feedback are on the core already, on `/assistant`.

History survives navigation and reload in the browser (S3). A server-side
history that survives a new device needs the S4 contract.

**Owner action (corpus pins).** The navigation change regenerated
`ai/assistant/platform_pages.json`, and the routing rows changed
`docs/REGISTRY.toml`. Both are content-pinned in
`ai/assistant/corpus_pins.toml` (`hopefx.assistant:page_catalogue`,
`hopefx.assistant:document_registry`), so the assistant's corpus gate drops
them, and logs an ERROR, until someone other than this branch's author re-approves
the new hashes. This branch does not edit the pins: approving its own text is
the thing the pin exists to stop.

---

## G. Migration plan and batches

The shared pieces have to land first: the status strip and environment banner,
`DataTable` with a column chooser, totals and a row drawer, a per-page error
boundary, and the S3 hooks (already in place).

Batches are split so that **no two batches touch the same file**.

| Batch | Pages | Files (exclusive) | Gaps against B, D and S |
|---|---|---|---|
| 0 Shell | — | `App.tsx` shell region, `components/system/StatusStrip.tsx` (new), `components/system/PageShell.tsx`, `components/DataTable.tsx`, `components/system/PageErrorBoundary.tsx` (new) | status strip, banner, global context, header refresh/export/updated, per-page boundary (L4), DataTable D1 |
| 1 Trade | `/trade`, `/trading-terminal`, `/terminal` | those pages, `components/panels/OrderEntryForm.tsx`, `components/terminal/*` | D3 figures in confirm, D8 precision, M1 merge, URL symbol and timeframe |
| 2 Orders & positions | `/orders`, `/orders/:id`, `/portfolio`, `/positions/:id`, `/positioning` | those pages, `components/panels/PositionsTable.tsx`, `lib/positions.ts` | D1 blotter, drawer, M3 merge, export, totals |
| 3 Risk & engine | `/risk-calculator`, `/prop-firm`, `/correlation`, `/bot` | those pages | risk decision drill-through, engine state from `/health`, kill switch D3 |
| 4 Account & money | `/wallet`, `/profile`, `/settings`, `/kyc`, `/sub-accounts`, `/upgrade`, `/notifications` | those pages | D4 forms, D3 money confirms, S2 drafts |
| 5 Dashboard & analytics | `/dashboard`, `/performance`, `/pnl`, `/tca`, `/transparency` | those pages | drill-through from every figure, M2 merge, 25 unowned `/api/portfolio` capabilities |
| 6 Markets & research | `/calendar`, `/news`, `/signals`, `/geopolitical`, `/research`, `/replay`, `/watchlist`, `/alerts`, `/journal` | those pages | URL state, blotters, 19 unowned `/api/geospatial` |
| 7 Strategy lab | `/backtest`, `/walk-forward`, `/ab-testing`, `/strategy-builder`, `/indicators`, `/pattern-detector` | those pages | 17 unowned `/api/backtesting`, long-job status on return (S2) |
| 8 Community | `/leaderboard`, `/copy-trading`, `/marketplace`, `/teams`, `/chat`, `/affiliate` | those pages | 38 unowned `/api/monetization` |
| 9 Operations | `/admin`, `/audit`, `/security`, `/auto-heal`, `/observability`, `/ml-ops`, `/red-team`, `/support-console`, `/whitelabel` | those pages | 34 unowned `/api/admin`, 18 `/api/security` |
| 10 Super admin | `/master-control`, `/ai-core`, `/reliability` | those pages and `pages/superadmin/*` | M5/M6 splits, 74 unowned `/api/superadmin`, 15 GraphQL operations with no client |
| 11 AI | `/ai-workspace`, `/intelligence`, `/nuclear` | those pages | M6 split, `ai_pages_show_no_fake_live_figures` stays green |

### Audit input (PAGE_DEFECTS, measured 2026-12-07) and where each finding goes

Priority 0 is a backend authorization defect and is routed separately. It is
listed here so no batch is planned around it.

| ID | Finding | Status on this branch | Batch |
|---|---|---|---|
| S-01 | 11 `/api/security/heal/*` and `/api/security/av/*` GET routes answer a starter trader (file paths, YARA matches) | **P0, backend.** The frontend no longer polls the self-healer for a trader (`useSecurityHealStatus` is operator-only), which removes the shell's own call, not the exposure | backend (security routers) |
| T-01 | Order-ticket quantity and the portfolio filter reset after leaving and returning | FIXED and tested: the /trade ticket pre-filled by a signal now keeps a draft keyed by that pre-fill, and the /portfolio trade-history filters persist (`state_continuity.test.tsx`, both new cases failed on the previous commit) | 1, 2 |
| T-02 | ~75 shell API calls a minute against 120/minute/user | FIXED and tested: 74 → 46 calls a minute idle, measured with fake time (`shell_polling_fits_the_rate_limit.test.tsx`); polling stops while the tab is hidden | 0 |
| O-01 | Cold deep link with a valid refresh cookie but empty storage goes to /login | FIXED and tested: AuthGuard asks the refresh cookie once (`cold_deep_link_tries_the_refresh_cookie.test.tsx`, failed on the previous commit) | 0 |
| O-02 | All non-auth calls 500 → user ends on /login | NOT REPRODUCED in code. The interceptor and AuthGuard end a session only on a definite 401/403. The harness reused a storage state whose refresh token the preceding normal run had already rotated, so the error run presented a revoked token. Guard test `a_server_error_never_signs_anyone_out.test.ts`. Re-measure with a fresh login per run before acting further | 0 |
| R-01 | Risk strip shows "—" where `/api/trading/risk` measured 0.0 | FIXED and tested: the `risk_update` frame replaced the snapshot and erased the REST zeros; daily loss also read dollars, not percent (`frontend/src/lib/riskSnapshot.ts`, `risk_strip_shows_measured_zero.test.ts`) | 3 |
| T-05 | Dashboard shows `Run: python ml/train_with_macro.py` | FIXED and tested in the client (`frontend/src/lib/userFacingNote.ts`). The backend note in `api/ml.py` still says it | 5 |
| M-01 | A live Community message crashed the receiver | FIXED by the consolidation: the flat-frame reader was in UnifiedChatPage (deleted); ChatPage reads the server frame, pinned by `community_rooms_read_the_server_frame.test.tsx` | 8 |
| C-01, C-02 | Conversation lost on navigate, reload, re-login; reply in flight lost | Client half DONE (commit 10ef2dfa5: conversation in the persisted store per user, stream not aborted on unmount). Server half wired 2026-12-07 on `claude/assistant-chat-history`: `/assistant` (`AIChat serverHistory`) and `/admin/assistant` (`AIAssistantSection` chat panel) read the saved conversation from `GET /api/chat/conversations/{id}`, send `conversation_id` on every turn, remember the id the first `status` frame assigns (only the id is in browser storage), fetch a `pending` reply again every 3 s (at most 50 times) until it finishes, and list saved conversations to resume, rename or delete. "Clear" on `/assistant` deletes the saved conversation and starts a new one (the old `DELETE /chat/history` left the saved messages in place); on `/admin/assistant` the button is now "New conversation". Not saved server-side: `/admin/assistant` lookup answers and control cards (made in the browser, not by the model). `src/test/assistant_history_comes_from_the_server.test.tsx` (6/6 red before), `src/test/admin_assistant_history_comes_from_the_server.test.tsx` (2/2 red before). The model badge on `/assistant` (not on `/admin/assistant`, which has none) now lists every `/api/chat/status` candidate with its state and the one answering (`src/test/model_badge_lists_every_candidate.test.tsx`, red before), and saved replies show the model that answered. Review fixes (pull request 433, Codex): server-backed threads persist only their id; a history poll during a local send is rescheduled; Clear forgets a deleted conversation before creating its replacement; the admin buffered retry keeps the selected conversation and is skipped once the server accepted the turn; admin "New conversation" waits for a cancelled reply (`src/test/assistant_history_review_fixes.test.tsx` 3/3 red before, `src/test/admin_assistant_history_review_fixes.test.tsx` 3/3 red before). Second review round (Codex at `83a0276db`): `/assistant` re-reads the conversation instead of re-sending when a stream drops after the server accepted the turn; both pages refuse a send while a new conversation is being created; saved replies carry `experience_event_id` (migration `7f896d29f196`) so a reloaded reply can be rated; an admin refresh keeps local lookup and control results; an empty conversation is named by its first prompt on the server; admin "New conversation" replaces the transcript only after the create succeeds (`src/test/assistant_history_second_review.test.tsx` 3/3 red before, `src/test/admin_assistant_history_second_review.test.tsx` 3/3 red before, `tests/unit/test_assistant_saved_replies_keep_feedback_and_titles.py` 5/6 red before). Mocked API only: no browser reload against a running API was performed | 11 + backend |
| T-10 | /trade "Trade History" tab does nothing | FIXED and tested 2026-12-07; confirmed on the production build the same day. Browser run (Playwright, vite + `run.py --mode api`): the tab is NOT covered (`elementFromPoint` at its centre is the tab itself), the click switches the tab and fires `GET /api/trading/trades`. The cause was the failure branch: with every authenticated call answering 503 (token-revocation store unreachable — Redis down in the audit environment), the app-wide retry policy kept the panel on a skeleton ~14 s (2+4+8 s) and then said only "Failed to load trade history". The tab now retries only requests that got no answer and shows the server's reason at once; a not-yet-enabled query shows a skeleton, never "No closed trades yet". `src/test/trade_history_tab_answers_the_click.test.tsx` (503 case red on the previous tree). With Redis up the same click renders "No closed trades yet" | 1 |
| T-07 | /trading-terminal `15m` button does nothing; others 503 | FIXED and tested 2026-12-07. Browser run: the button is not covered; the click fires `GET /trading/ohlcv/...?timeframe=15m` three times (hook `retry: 2`), each a 503 `ohlcv_unavailable` naming `available_timeframes: ["1d","1w"]`, and the panel showed "Loading…" through the retries then a generic empty state. No intraday feed is licensed (directives 91, 105), so the fix is the reason, not data: a server answer is no longer retried, the empty state quotes the server, offers "Show 1d", and a refused timeframe's button carries the reason in its `title` and a marker. `src/test/terminal_timeframe_says_why_it_is_empty.test.tsx` (3/3 red before) | 1 |
| — | /portfolio `3M` control does nothing | FIXED and tested 2026-12-07. Browser run: the control selects and `/performance/account/equity-curve` answers 200 with points, but the Equity Curve body was blank under EVERY range: `EquityCurveChart` created its chart in a mount-once effect while the curve was still empty (no container yet), so the chart never existed. It is now created when the first points arrive, the container has a 260px floor, and a range holding no points says so. `src/test/portfolio_range_control_draws_the_curve.test.tsx` (3/3 red before) | 2 |
| T-03 | Dashboard shows default regime figures (Ranging, 50 %, Medium) beside "Insufficient data" | FIXED and tested 2026-12-07. `api/trading.py::get_regime_status` starts from defaults and returns them unchanged with `data_source: "fallback"` when it fetched fewer than 20 bars. The panel now shows a figure only when the payload says it was measured (`regime_router`, or `bars_analyzed >= 20` and not fallback); everything else is "Unavailable" with the server's reason. Also fixed: the server sends `trend: "bullish"/"bearish"` and the panel only knew "up"/"down", so a measured trend always read "→ Neutral". `src/test/regime_panel_shows_unmeasured_as_unavailable.test.tsx` (3/3 red before). Backend: the endpoint read yfinance `GC=F` (futures) for XAUUSD, which CLAUDE.md says must not stand in for spot; PR #428 (merged 2026-12-07, `fce36dd36`) replaced it with the platform's own spot bars or `null` plus a reason | 5 |
| A-01 | /admin: "Invalid Date", raw JSON, ML accuracy 0.0 % as a measurement | FIXED and tested 2026-12-07 (data half). `api/admin.py::_normalise_audit_row` sends `id` and `timestamp`; the page read `event_id` and `created_at`, and `new Date(undefined)` prints "Invalid Date" rather than throwing. Rows now read the serializer's names, a bad date shows "—", and `detail` JSON is summarised as `key: value · …`. `/admin/overview` defaults `ml_model_accuracy` to 0.0 when no evaluation exists, so 0 is shown as "Unavailable — no evaluation recorded"; `flagged_accounts` is in the server's `unmeasured` list and gets its own "Unavailable" tile instead of the claim "No flagged accounts". `src/test/admin_panel_reads_the_audit_serializer.test.tsx` (3/3 red before). Production-build browser run (same day): no "Invalid Date", no raw JSON, ML tile reads "Unavailable — no evaluation recorded". Follow-up 2026-12-07 for PR #428, which makes `/admin/overview` send `null` plus `unmeasured_reasons[field]` for every unmeasured KPI: the "Total Users" and "Trades Today" sub-labels interpolated the value and would print "null active (24h)" / "null open positions". Every KPI now goes through `measuredFigure` / `unmeasuredReason` in `AdminPanel.tsx`: a null sub-label reads "Unavailable — <server reason>", a main value that falls back to "—" carries the reason as its `title`, and the ML and flagged tiles show the server's reason when it sends one. `src/test/admin_overview_null_is_unavailable_with_reason.test.tsx` (3/3 red before; the first on a literal "null") | 9 |
| A-02 | /admin tiles Auto-Heal, Whitelabel, System Status, Super Admin errored on click | NOT A DEFECT, measured 2026-12-07 on the production build: each tile navigates (`/auto-heal`, `/whitelabel`, `/system-status`, `/master-control`), no page errors. "Super Admin" matches two buttons (the sidebar group toggle and the tile), which is the likely source of the deep run's click-error | 9 |
| T-11 | Several `/ws/live` sockets per page (32 on /master-control) | FIXED and tested 2026-12-07. Measured with Playwright on this branch, superadmin, healthy backend, 38 s per page: ONE `/ws/live` per page load on /ai-workspace?tab=assistant, /admin, /master-control (12 section tabs clicked) and /trading-terminal — the shell's `useWebSocket` is mounted once, so a shared reference-counted socket would change nothing. The audit's counts were sequential reconnects: its harness reused a rotated refresh token (O-02), the server closed each socket with 4001, and the hook reset its backoff in `onopen`, so a server that accepts the upgrade and then closes got a new socket EVERY SECOND, indefinitely (unit measurement: 60 sockets in 60 s; browser counts in `docs/audit/evidence/frontend-ws-per-page-2026-12-07.json`, whose `maxConcurrent` is not meaningful because Playwright does not report closes on navigation). Now the backoff resets only after a socket stayed up 5 s, and a 4001/4003/4403 close stops reconnecting (REST polling carries the page) until the session's token changes. After: 1 socket in 60 s on a refused token; an ordinary 1006 drop still reconnects with backoff. `src/test/live_socket_does_not_loop_on_auth_refusal.test.tsx` (the 4001 case red before: 60). Not changed: /support opens a second `/ws/live` for its own `support_queue` channel (`useSupportQueue`) | 0 |
| M-02…M-09 | Community backend gaps (DM recipients, flood control, `reply_to` dropped, online ids, support room) | backend lane | 8 + backend |

Tier 1, in priority order: trading, orders, positions, risk, engine, account,
dashboard, assistant. Each batch owner writes the hand targets for their pages
into Appendix B and scores them against the checklist.

## H. Acceptance checks

| Check | Command |
|---|---|
| Every route is in exactly one sidebar group or the reasoned list; no hub; every row has a job sentence | `npx vitest run src/test/sidebar_lists_every_page.test.tsx` (13 of 15 failed on the previous tree) |
| Every page uses the shell | `python scripts/frontend_page_shell_ratchet.py --check` |
| One assistant page per role; no other surface holds an assistant conversation | `npx vitest run src/test/one_assistant_page_per_role.test.tsx` (5 of 5 failed on the previous tree) |
| State continuity mechanism | `npx vitest run src/test/state_continuity.test.tsx` (5 of 10 failed on the tree before 10ef2dfa5; the 2 audit T-01 cases failed on 806a4d570) |
| Shell polling within the rate limit | `npx vitest run src/test/shell_polling_fits_the_rate_limit.test.tsx` (2 of 3 failed on the previous tree: 74 calls/min) |
| A cold deep link tries the refresh cookie | `npx vitest run src/test/cold_deep_link_tries_the_refresh_cookie.test.tsx` (2 of 2 failed on the previous tree) |
| No self-triggered reload on an idle Tier 1 page | OWED: a Playwright run that watches for a `load` or `beforeunload` event over N minutes idle |
| Capability ownership (measurement) | `python scripts/frontend_capability_map.py` · `pytest --noconftest tests/unit/test_frontend_capability_map.py` |

---

## Appendix A — Backend capability map

[CAPABILITY_MAP.md](CAPABILITY_MAP.md), generated. Measured on 2026-12-07:
**1,429 capabilities**. 396 are owned by one page, 265 are called by several
pages with no single owner, 8 are reached only by the shell, and **760 are
UNOWNED**. The count excludes the 1,325 `/api/v1/*` aliases and the server's
SPA-shell GETs. The script prints today's figure, and that figure wins over
this sentence.

## Appendix B — per-page definition of complete

The generated columns (route, roles, job sentence, owned and shared counts)
are in CAPABILITY_MAP.md under "Per routed page". The hand-written targets for
Tier 1 are below. For every other page, **the target is owed by its batch
owner**, and none has been invented here.

| Route | Primary result | Drill-downs | Actions | Live data | URL state | Draft | Must not depend on |
|---|---|---|---|---|---|---|---|
| `/trade` | ticket with the risk cost shown before submit | position → `/positions/:id`; refusal → risk decision | place (D3), close, partial close, modify | quote and quote age, positions | symbol, side | unsent ticket (marked, never auto-submits) | a symbol set elsewhere |
| `/orders` | order blotter | row → `/orders/:id` → fills and risk decision | cancel a working order (D3), export | status changes | status filter, symbol, sort | — | — |
| `/portfolio` | open positions with marks | position → `/positions/:id`; exposure → positions | close and modify (D3) | marks, P&L | sort, selected position | column choice | — |
| `/risk-calculator` | size from stop and risk | limit → `/trading/risk-limits` | none that move money | quote | symbol | inputs | — |
| `/bot` | engine state | refusal → decision ledger | start, pause, stop (D3) | engine state, fills | — | — | — |
| `/wallet` | ledger balance against the broker balance (both shown) | transaction → record | deposit and withdraw (D3) | balance | tab | unsent withdrawal (never auto-submits) | — |
| `/dashboard` | balance, open risk, what moved | each tile → its page with the filter applied | none | equity, risk | range | — | — |
| `/assistant` | the conversation | citation → source page | send, attach an image, voice | streaming reply | conversation id | unsent message | server history (S4) |
