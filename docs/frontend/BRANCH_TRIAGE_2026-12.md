# Frontend work on other branches — triage and port record

Started 2026-12-14 on branch `claude/frontend-completion` (from `main` at `6c00f46`).
The owner asked that frontend work sitting on other branches is read and not
skipped. This file records every remote branch with frontend changes not on
`main`, what happened to each, and — for the large October branch — each
behaviour test it carries. **Update the status column in the same commit as
the port.** Measuring commands are at the end; where this file and a command
disagree, the command is right.

## Branches

| Branch | Frontend content not on `main` | Disposition |
|---|---|---|
| `arena/8d64e6c8-hopefx-ai-trading` / `claude/project-thread-veregd` | commit `2c18518ff` (39 frontend files + backend): Orders rebuild, unknown-fill reconciliation, invalid-series charts, terminal position drill-down | **Ported** as `075b09ec6`. Its duplicate merge migration `90b86833ee33` was dropped (main's `84b09a0e15f5` merges the same parents); `a6d7e8f9c001` now revises `84b09a0e15f5` (Gate I: one head). Generated artifacts were taken from `main` and must be regenerated. 8 + 2 frontend test files pass; backend tests pending the Python install. |
| `arena/340fc2bc-hopefx-ai-trading` (= `claude/archive-arena-340fc2bc`) | 151 frontend files `main` never had (2026-10-19): workspace panels, 22 spatial scenes, saved views, AI intelligence console, 66 behaviour tests | **Porting item by item** (table below). Not merged whole: it predates ADR 0073 (one sidebar row = one page), directive 1 (AI Hub retired, AI goes in AI Core) and directive 3 (removed features are not restored as such). |
| `claude/save-w-conv` | `chat_core_resumes_after_reload` test; `useChatStream` session-label resume | **Superseded.** `main` resumes chats from server-side conversations (`serverHistory`, CLAUDE.md "Where is the chat UI"); the branch test fails only on the old endpoint shape. |
| `claude/backup-presence-port-*` (3) | React port of the presence world (`hub/world/*`) | **Superseded by owner decision 2026-12-01**: AI Core stages the owner's page as is; `hub/world/` is retired (`docs/ai/prototypes/presence-world/REMAINING.md`). |
| `claude/backup-agent-aeaebe7a879c58b48` | superadmin chat confirmation | **Already on main** (test identical and passing; `AIAssistantSection` evolved since). |
| `claude/backup-agent-a07f585fb1a325ba5` | `UnifiedChatPage`, ratchet fixes | **Superseded**: `UnifiedChatPage` deleted on purpose 2026-12-07; ratchets green on main. |
| `claude/save-nav-wt`, `claude/hf-adoption-2`, `claude/backup-agent-aa153aa4980503bf9`, `claude/backup-consolidate-*` | — | **Already on main** (0-line difference; main's `vite.config.ts` is the newer one). |

## October branch: behaviour tests

"Missing" lists the modules the test imports that `main` does not have.

| Test | Missing on main | Status |
|---|---|---|
| `a_console_mesh_names_every_source.test.tsx` | `hub/spatial/consoleScene`, `hub/spatial/drill` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_control_room_states_the_gate.test.tsx` | `hub/spatial/DrilldownInspector`, `hub/spatial/controlRoomScene`, `hub/spatial/drill` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_correlation_board_states_what_is_missing.test.tsx` | `hub/spatial/correlationScene`, `hub/spatial/drill` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_drilldown_reaches_the_floor_and_the_floor_has_a_reason.test.tsx` | `hub/spatial/DrilldownInspector`, `hub/spatial/drill`, `hub/spatial/registryScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_figure_answers_where_it_is_asked.test.tsx` | `components/figureAnswerRows` | **ported** — /dashboard CommandStrip figures open an in-place answer (FigureAnswerPanel) instead of linking away |
| `a_live_label_must_come_from_a_source.test.tsx` | `lib/feedClaims` | **ported** — news ticker, superadmin engine pill |
| `a_missing_quote_is_a_stated_absence.test.tsx` | `hub/spatial/drill`, `hub/spatial/watchScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_money_figure_may_not_call_itself_live.test.ts` | `lib/pnlFreshness` | **ported** `a13a3bc6e` — `/pnl` |
| `a_nuclear_board_separates_two_risks.test.tsx` | `hub/spatial/drill`, `hub/spatial/nuclearScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_null_ratio_is_unmeasured_not_zero.test.tsx` | `hub/spatial/analyticsScene`, `hub/spatial/drill` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_pnl_page_says_the_engine_has_not_started.test.tsx` | `hub/spatial/drill`, `hub/spatial/pnlScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_refusal_is_an_answer_not_a_failure.test.tsx` | `hub/spatial/autoScene`, `hub/spatial/drill`, `hub/spatial/provenance`, `hub/spatial/sessionBoard` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_replay_session_opens_to_its_bars.test.tsx` | `hub/spatial/drill`, `hub/spatial/replayScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_rule_that_never_fired_says_so.test.tsx` | `hub/spatial/alertsScene`, `hub/spatial/drill`, `hub/spatial/watchScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_settings_board_states_what_is_off.test.tsx` | `hub/spatial/DrilldownInspector`, `hub/spatial/drill`, `hub/spatial/settingsScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `a_timeframe_button_may_not_lie_about_its_data.test.ts` | `features/chart-bot/lib/timeframeState` | **ported** — /nuclear candle chart |
| `a_wallet_never_claims_an_unreconciled_balance.test.tsx` | `hub/spatial/DrilldownInspector`, `hub/spatial/drill`, `hub/spatial/walletScene` | **behaviour ported** to /wallet: sources_agree null reads "not compared", never agreement |
| `a_world_monitor_embed_may_not_call_itself_live.test.ts` | — | **ported** — /geopolitical embed label comes from the iframe load, not a literal LIVE |
| `account_route_matrix_contract.test.ts` | — | **rewritten to main decisions** — /account to /profile, /trading to /trade (ADR 0073), no bare Navigate on an alias |
| `ai_command_center_operates_live.test.tsx` | — | **ported, rewritten** — /intelligence instrument selector no longer offers GC futures/options; LIVE_SWEEP half not ported (needs October workspaces, directive 3). Follow-up removed every dead control on the page (1885ca6a1) |
| `ai_console_workspaces_are_routes.test.tsx` | — | **not ported** — October split /intelligence into routed workspaces; main keeps one page (directive 3) |
| `ai_jobs_show_the_kit_identity.test.tsx` | — | **already satisfied** — AI Core GovernedActionPanel pins kit id and digests and refuses a mismatch |
| `ai_surfaces_identify_themselves.test.tsx` | — | **owner decision** — needs a new AISurfaceBanner on 7 AI pages (new UI, directive 5): approve the October banner, rely on PageSurface + ModelRouteBadge, or AI Core only |
| `an_unmeasured_figure_is_a_dash_and_a_reason.test.tsx` | — | **ported** — superadmin Overview: null figures are a dash with the server reason (backend sends unmeasured); Infrastructure Details follow-up cdc95081d |
| `appearance_section_one_theme_authority.test.tsx` | — | **ported** — Settings > Appearance drives ThemeContext; a visitor with nothing stored still gets dark (main decision c7682c205) |
| `backtest_all_symbols.test.tsx` | — | **owner decision** — needs a backend feature port (api/backtesting.py, backtesting/symbol_history.py, multi_symbol_backtest.py); options: port backend + page, frontend-only against the current endpoint, or leave open |
| `canonical_redirect.test.tsx` | `components/CanonicalRedirect` | **ported** — CanonicalRedirect keeps query and hash on all 16 alias routes; detectors in the capability map, page walk and correction register recognise it |
| `drilldown_opens_the_record.test.tsx` | `pages/intelligence/workspaces/CapabilitiesWorkspace` | **not ported** — targets workspaces main does not have; AI Core has no such surface |
| `every_board_names_the_read_that_produced_it.test.tsx` | `hub/spatial/autoScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `five_boards_read_the_answer_the_page_holds.test.tsx` | `hub/spatial/autoScene`, `hub/spatial/drill`, `hub/spatial/provenance` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `hub_ai_operations_operate_live.test.tsx` | — | **not ported** — LIVE_SWEEP only; its subjects (Hub.tsx pages) were deleted by ADR 0073 |
| `intelligence_replay_risk_approvals.test.tsx` | `pages/intelligence/workspaces/ApprovalsWorkspace`, `pages/intelligence/workspaces/GovernanceWorkspace` | **not ported** — targets workspaces main does not have; AI Core has no such surface |
| `internal_links_navigate_client_side.test.ts` | — | **ported** — 15 raw internal anchors are router Links |
| `master_control_operates_live.test.tsx` | — | **not ported** — LIVE_SWEEP only; no source-truth half |
| `page_sweep_live.test.tsx` | — | **not ported** — opt-in live harness (LIVE_SWEEP, running backend); no fail-before/pass-after outcome |
| `resolve_paint_resolves_canvas_values.test.ts` | — | **ported** — lib/tokenColor resolvePaint |
| `route_metadata.test.ts` | `components/RouteMetadata` | **ported, rewritten** (route_metadata.test.tsx) — RouteMetadata sets canonical, og:url, title and robots per route; alias table pinned to App.tsx |
| `settings_null_fields_do_not_poison_forms.test.tsx` | — | **ported, adapted** — Profile crash already fixed on main (`withProfileDefaults`); `mergeOverDefaults` in `settings/types.ts` now serves 5 low-risk sections; admin `ip_whitelist: null` crash fixed narrowly; Trading, System and Admin keep their spread by name (risk fields: a default must not stand in for an unread value) |
| `symbol_universe_on_every_page.test.tsx` | `hooks/useTradeableSymbols` | **mostly already satisfied** — useTradeableSymbols exists; toSlashSymbol now converts XAU_USD; ~9 pages keep local lists (owner decision; OrderEntryForm is money path) |
| `the_ai_hub_shows_only_authority_it_can_derive.test.tsx` | `components/ai/TaskActivityScene`, `lib/taskActivity` | **owner decision** — AI Core BoundedAgentTrace draws a fixed 5-stage strip from literals; main test asserts it. Options: port the derived scene and its endpoints, drop the strip, or keep it |
| `the_ai_identity_banner_cannot_be_squeezed.test.tsx` | `components/ai/AISurfaceBanner` | **owner decision** — same missing banner as ai_surfaces_identify_themselves |
| `the_alerts_page_names_every_control.test.tsx` | — | **ported** — /alerts pause, delete and trade controls carry the alert name; AlertsWorkspace board not taken |
| `the_board_opens_the_body_the_page_already_received.test.tsx` | `hub/spatial/autoScene`, `hub/spatial/drill`, `hub/spatial/lastBodies`, `hub/spatial/liveBoard`, `hub/spatial/provenance` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_book_drills_to_the_gate_that_stopped_it.test.tsx` | `hub/spatial/drill`, `hub/spatial/ordersScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_book_is_a_record_tree_too.test.tsx` | `hub/spatial/drill`, `hub/spatial/positionsScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_chart_says_why_it_has_no_data.test.ts` | `features/chart-bot/utils/noDataReason` | **ported** — chart dashboard (CoreChart) |
| `the_checkout_board_will_not_quote_a_fallback_price.test.tsx` | `hub/spatial/autoScene`, `hub/spatial/drill`, `hub/spatial/provenance` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_console_shows_the_runners_own_history.test.tsx` | — | **not ported** — AI Core has no job-history view (no aiCoreApi.listJobs) |
| `the_desk_ends_in_the_payload_it_was_drawn_from.test.tsx` | `hub/spatial/deskScene`, `hub/spatial/drill` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_dock_asks_the_assistant.test.tsx` | `hub/PresenceAsk`, `hub/micBus` | **not ported** — hub presence overlay (directive 1); AI Core has no dock |
| `the_docs_open_where_the_reader_is.test.tsx` | — | **held, owner decision** — reader ported on work/b (7f636a984) with a confined /api/docs-library backend that needs no login; not integrated until the owner decides whether docs/*.md may be served without a token |
| `the_exchange_ledger_gives_every_board_depth.test.tsx` | `hub/spatial/autoScene`, `hub/spatial/drill`, `hub/spatial/provenance` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_mobile_board_separates_no_devices_from_a_failed_read.test.tsx` | `hub/spatial/autoScene`, `hub/spatial/drill` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_nuclear_feed_is_read_not_assumed.test.ts` | `features/chart-bot/lib/nuclearProtocol` | **ported** — /nuclear feed reader, transport label, page badge |
| `the_order_page_names_the_gate_that_decided_it.test.tsx` | — | **ported** — /orders/:id |
| `the_page_answers_in_place.test.tsx` | — | **ported** — /bot and /tca drill in place (MetricTile onActivate); /tca PayloadWorkspace board dropped (hub/spatial) |
| `the_page_reads_table_is_derived_and_current.test.ts` | `components/system/PageReads`, `generated/pageReads` | **excluded** — the table only feeds PageReads, a hub/spatial board (directive 1) also injected into /terminal; owner may choose a non-spatial consumer |
| `the_pricing_board_reads_the_catalogue_the_visitor_sees.test.tsx` | `hub/spatial/autoScene`, `hub/spatial/drill`, `hub/spatial/provenance` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_privacy_page_states_whose_policy_it_is.test.tsx` | `hub/spatial/autoScene`, `hub/spatial/drill`, `hub/spatial/sessionBoard` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_public_pages_keep_their_own_provenance.test.tsx` | `hub/spatial/autoScene`, `hub/spatial/drill`, `hub/spatial/provenance` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_scene_states_its_own_view.test.tsx` | `hub/spatial/SpatialScene` | excluded as a scene — directive 1 retired the AI Hub's spatial scenes; the *behaviour* is re-checked against the page it describes when that page's batch runs |
| `the_two_halts_are_never_one_light.test.tsx` | `hub/spatial/drill`, `hub/spatial/operationsScene` | **behaviour ported** to superadmin > Trading Engine (`lib/engineHalts.ts`): the banner said a green "Engine RUNNING" while paused or with the kill switch active. Scene-only pins not carried: module "not ready" drawing (this page shows no modules) and disabled-with-reason controls for non-admins (page is superadmin-only) |
| `the_wallet_attaches_a_card_where_it_stands.test.tsx` | — | **ported** — /wallet attaches a card in place (Stripe config read; pm_ token to the existing endpoint; no card data handled) |
| `voice_speech_ownership.test.ts` | — | **already satisfied** — main playback lease enforces it; test ported with stubs that fire onstart/onplaying (R-45) |
| `walk_forward_strategy_ab_states.test.tsx` | — | **ported** — /walk-forward runs in place; deploy and A/B refusals stated; PayloadWorkspace boards and useTradeableSymbols not taken |
| `wp10_saved_views_on_the_orders_blotter.test.tsx` | — | **ported, adapted** — /orders; branch test targets the old page, rewritten as `saved_views_on_the_orders_blotter.test.tsx`; store widened to the blotter's filters |

## Port notes

- Chart batch: `NuclearWorkspace` (the board above /nuclear) was not ported, because it renders a retired `hub/spatial` scene. `CoreChart` keeps main's `canvasColor` and `chartCoverage` (newer than the branch's `useTradeableSymbols`); it gains the theme dependency (charts repaint when light/dark flips) and the classified no-data reason.
- Colour ratchet: the `resolvePaint` test carries 13 fixture literals (16 colour tests already do). Twelve UI literals were tokenised in the same commit so the total still fell, 612 -> 607.

## Measure

```bash
git fetch origin
git cherry origin/main origin/<branch> | grep -c '^+'
git diff --name-only origin/main...origin/<branch> -- frontend/
```
