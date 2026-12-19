# HOPEFX AI Trading — Architecture Reference

> For the full system architecture see [`docs/architecture.md`](docs/architecture.md).
> This file documents canonical module locations and resolves naming ambiguities.
>
> **It does not say what to work on.** For that run `python scripts/backlog_report.py`,
> and read [`docs/ai/MASTER_OUTSTANDING.md`](docs/ai/MASTER_OUTSTANDING.md) for the
> decisions only the owner can make. [`CLAUDE.md`](CLAUDE.md) routes every other question.

---

## Canonical Module Map

## Confirmed AI surface hierarchy

This is the canonical ownership and interaction model for the AI surfaces. It
does not change routes, authentication, authorization, or any permission.

1. **The human owner/superadmin is the ultimate authority.** AI systems may
   observe, analyse, explain, and propose within existing policy, but they
   cannot grant themselves or anyone else permission.
2. **AI Hub is the platform coordinator and primary interface, for the Super
   Admin alone.** It organises platform context, capability discovery, evidence,
   and navigation for the operator-facing experience. No other role reaches it,
   on the server or in the UI (AI_HUB_DECISIONS D5).
3. **AI Core is a backend capability, model, and evidence service.** It feeds
   the Hub with model routing, capability metadata, telemetry, and evidence;
   it is not the ultimate authority or the primary product interface.
4. **AI Assistant is one conversational interface.** It is a trader and user
   surface at `/assistant` (`/ai-assistant` redirects there), backed by AI
   Core. The superadmin's one assistant page is `/admin/assistant`. Every other
   place that held an assistant chat is now a launcher or a link to the role's
   page (2026-12-07, `docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md`, Chat). It
   is not part of the AI Hub and is not a separate authority.

The `/ai-core` route and its auth guard remain unchanged; the assistant routes
keep their guards, and the Hub page was replaced by grouped navigation (ADR 0073). This hierarchy describes responsibility and presentation,
not a new grant of access.

The measured Python package boundary is [`package_register.toml`](package_register.toml).
Each top-level package declares its owning **domain**, tier, canonical or shim
status, current permitted import edges, and forbidden importers. The AST gate in
[`scripts/ci/gate_package_ownership.py`](scripts/ci/gate_package_ownership.py)
rejects a new package, new cross-package import, or forbidden edge in pre-commit
and CI; its tests inject each defect. Existing edges are a measured baseline,
not an endorsement of each dependency. Individual maintainers are not assigned
by this register and remain a governance decision.

When two directories appear to serve the same purpose, use the **canonical** one.
The legacy directory is kept as a compatibility shim and must not receive new code.

| Domain | Canonical | Legacy / Shim | Notes |
|--------|-----------|---------------|-------|
| Backtesting | `backtesting/` | `backtest/` | `backtest/` re-exports from `backtesting/` |
| Strategies | `strategies/` | `strategy/` | `strategy/` = live ML engine; `strategies/` = backtestable classes |
| Data pipeline | `data_layer/` (access) | — | `data/` is live streaming/serving (real-time price engine, scheduler, DOM, tick feed, time & sales), 20 production importers; `market_data/` is broker-side feeds. **The boundary is decided — ADR 0013, 2026-09-09.** It is a rule, not a refactor: a module on the wrong side stays there until there is a reason beyond tidiness. This row previously said the boundary was undocumented (F216/F217), which stopped being true when the ADR was accepted. |
| Customer support | `support/` (decide, record, draft) · `api/support.py` (HTTP) | — | `support.triage` decides **who** answers and whether a human must; `support.tickets` records the thread and refuses an AI resolution of an escalated ticket; `support.answering` drafts a reply from given facts or says it cannot. `ai/departments/` holds the eleven specialists it routes to. None of `support/` can send or act — a test asserts the surface stays free of `send`/`reply`/`execute`/`place_order`/`close_position`/`refund`. |
| WebSocket | `api/ws_live.py` | **never create a top-level `websocket/`** | The old standalone server is **deleted**. Recreating that package shadows the `websocket-client` library for the whole project and silently disables the REST fallback in `market_data/mt5_live_feed.py` (audit S13-02a) |

---

## AI/trading runtime boundaries

Canonical orders and compatibility HTTP callers converge on `api/trading.py`.
Fill side effects require measured execution; acknowledgement is separate from
fill. `brokers/base.py` normalizes measured fields only; `execution/trade_executor.py`
retains uncertain intents and tracks confirmed exposure with provisional price
when needed. `core/signal_engine.py` preserves protective brackets and actual executed
quantity. Frontend acknowledgement wording is shared in `frontend/src/lib/utils.ts`.
Durable memory reads SQL through `ai/memory/tiers.py`; working memory stays local.
`ai/jobs/runner.py` owns admission and atomic terminal transitions. Chat deadlines
are enforced by `ai/assistant/agentic.py`; gateway policy is refreshed per resolve,
with readiness deduplicated only within that operation. These are not an end-to-end
inference-speed or live-venue certification. See the 2026-10-06 audit evidence.
`ai/jobs/durable.py` adds resumable multi-step tasks (SQLite checkpoints, per-step
idempotency keys, retry classification, budget escalation) beside the runner, and
`ai/skills_learning/` turns verified experience into approval-gated candidate skills.
Neither the durable runner nor `ai/skills_learning/` has a production caller;
`api/admin_jobs.py` uses the durable STORE alone as its run record.

## Key Entry Points

| File | Purpose |
|------|---------|
| `app.py` | FastAPI application factory, startup/shutdown lifecycle |
| `hopefx_engine.py` | Standalone trading engine entry point (NuclearStreamer → Brain → Risk → Broker) |
| `data_layer/feeds/brokers/` | Broker feed pipeline for the data plant: read-only adapters per broker, one quote schema, quality checks, per-feed candles, cross-checks, SQLite store and replay. Off unless `BROKER_FEED_ENABLED=true`; see `docs/ai/data-plant/BROKER_FEED.md` |
| `data_layer/orchestrator.py` | `MarketDataOrchestrator` — all price data, microstructure, and ML features flow through here |
| `data_layer/history/` | Broker price history in our own append-only SQLite store: per-broker bars M1..MN1 with source tag, resumable backfill to each broker's first bar, gap repair, cross-broker consolidation. Off by default (`BAR_BACKFILL_ENABLED`); `docs/ai/data-plant/BROKER_HISTORY.md` |
| `strategies/strategy_brain.py` | 5-phase signal pipeline: MTF fusion → ML → regime → routing → confidence |
| `core/decision/HOPEFXDecisionEngine.py` | Central 5-phase decision pipeline: Signal → ML Enrichment → Risk Gate → Execution → Post-Trade |
| `core/startup_factories.py` | Component factory functions wired into FastAPI startup sequence |
| `ml/inference_engine.py` | Live inference: feature build → stale check → drift check → predict |
| `ml/trainers/` | CPU trainers for the learning loop (`get_trainers()` → `ml.loop.interfaces.Trainer`): sklearn direction model with purged walk-forward (`direction.py`), numpy PPO on `ForexTradingEnv` (`rl_policy.py`), optional-GPU detection (`hardware.py`). Writes artifacts and metrics; registers nothing |
| `core/shared_rl_advisory_wiring.py` | Assigns the signal engine's shared-PPO advisory hooks at startup when `SHARED_RL_ADVISORY_ENABLED` and `SHARED_RL_ADVISORY_TENANT_ID` are set; recommendation-only sink, no order path |
| `ml/train_advanced.py` | Offline training: XGBoost + LightGBM + RF + ET stacking, walk-forward CV |
| `scripts/retrain_model_bundle.py` | Isolated six-year/two-year-OOS candidates for the exact approved D1 symbol set; validates source/artifact digests and never promotes |
| `scripts/ci/shard_tests.py` | Splits the hosted pytest suite into N file shards after pytest's own collection (a `-p` plugin), balanced on `scripts/ci/test_durations.json`; `--verify` refuses a missing, overlapping or lossy partition before the `coverage` job combines shard data and enforces the 70% floor (`tests.yml`, `ci.yml`) |
| `scripts/ruff_ratchet.py` | Holds the repository's `ruff check .` debt (`docs/RUFF_DEBT.json`, measured with the pinned ruff 0.16.0): per-file counts may only fall, new files must be clean, a file at zero leaves the record; another ruff version is UNMEASURED. Pre-commit hook `ruff-ratchet` |
| `scripts/ci/local_container_ci.sh` | Local pre-merge gate (owner decision 2026-12-14): CI's 8 test shards (each with its own postgres:16 + redis:7), the coverage job and the gates, in clean Docker containers from a fresh clone; PASSED/FAILED/UNMEASURED per job. Image: `scripts/ci/local_container_ci.Dockerfile`. CI stays the final check. See `docs/LOCAL_CI.md` |
| `scripts/local_ci.py` | Owner-controlled CI while GitHub billing is blocked: runs the ci.yml jobs locally per interpreter, PASSED/FAILED/UNMEASURED per job, hash-chained (optionally HMAC-signed) records in `docs/audit/evidence/local-ci/`; the capability registers accept `local-ci:` runtime evidence only when it verifies. See `docs/LOCAL_CI.md` |
| `scripts/ci/package_model_bundle.py` | Deterministic, review-only bundle archive; explicitly unauthenticated and not eligible for activation. See `docs/runbooks/model-bundle-promotion.md` |
| `ml/component_skill.py` | The one rule for how much any prediction component may influence a decision: its measured out-of-sample skill over the base rate (`ml.oos_skill`), **0 until it passes — never a constant, never a floor**. Weights come from `ml/component_skill_ledger.json` (strategies/agents, bound to source identity) or the model registry (`active_model_weight`). Used by `StrategyBrain`, `HOPEFXBrain`, `InferenceEngine`, the signal engine, `HOPEFXDecisionEngine` Phase 2 and the nuclear agent |
| `scripts/measure_component_skill.py` | Writes that ledger by scoring every strategy on clean 2018–2026 daily XAUUSD (offline, ~50 s); `--check` verifies recorded weights match the rule and every strategy's source is unchanged since measurement (run by the test suite). `--symbol SYM` / `--all-symbols` write `ml/component_skill_ledger.<SYM>.json` from that symbol's development rows (before 2024-07-10); `ml.component_skill.component_weight(name, symbol=...)` reads the symbol's own ledger and weighs 0 when there is none |
| `scripts/measure_symbol_data.py` | Measures every registered daily series (bars, span, off-session bars, OHLC violations, per-year quality) and derives each `CLEAN_SINCE` date with one stated rule → `docs/audit/evidence/symbol-data-quality-2026-11-29.json`; plan in `docs/ai/DATA_PLAN_MULTI_SYMBOL.md` |
| `ml/cached_series.py` | The committed daily CSVs, loaded with their age and OHLC integrity attached. Returns `CachedSeries`, never a bare DataFrame — deliberately **not** wired into the live path, so cached history cannot satisfy a freshness check. Multi-symbol since 2026-11-29: XAUUSD plus the approved D1 exports for EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, BTCUSD, ETHUSD; `clean_since(symbol)` per symbol (raises for an unknown one); weekend stubs dropped for weekday markets; close-only series (XAGUSD) refused. `DirectionDataset.from_cached` cuts every symbol before the frozen test split (2024-07-10) |
| `scripts/predict_offline.py` | Run the model on that cached series with no market feed. Defaults to `CLEAN_SINCE` (2020+); `--full-history` opts into the pre-2020 bars |
| `monetization/durable_state.py` | T0-07 (2026-11-27): Stripe webhook events (`stripe_webhook_events`, PK consumer+event_id; a claim is a lease, `claimed` then `done`, taken over after `lease_expires_at`, fenced by a per-claim `claim_token`, released on failure; 2026-12-06) and the trial end date (`users.trial_ends_at`, read by `_plan_of_record`). Migrations `v2s3t4r5i6p7` then `w3l4e5a6s7e8` deploy first |
| `security/owner_account.py` | The pinned owner account (ADR 0062 item 6): root-owned `/etc/hopefx/owner_account`, fail closed, no env var, no caller yet |
| `core/router_registry.py::_require_on_every_route` | Attaches a dependency to every route of a router at registration (T0-02 token requirement on `/api/dom`, `/api/timesales`, `/api/stream`, `/api/news`) |
| `frontend/src/lib/performanceProvenance.ts` · `frontend/src/lib/riskDisclosure.ts` | T0-05: provenance labels for performance figures; the shared general risk warning (interim copy-trading notice, pending counsel) |
| `security/authorized_scan/` | Authorised security scan runner — defensive, staging-only. `scope.py` (registered + staging + deployment allowlist), `approvals.py` (two-person, expiring, single-use), `store.py` (persisted kill switch, hash-chained audit), `checks.py` (read-only probes under a budget), `runner.py` (re-checks all three at run time, consumes the approval before any traffic), `api.py` (`/api/superadmin/scans`, 2FA). Operator guide: `docs/SECURITY_SCANS.md` |
| `api/superadmin/fill_reconciliation.py` | Clears a broker-confirmed fill that arrived with no price (owner policy 2026-11-20). `GET /api/superadmin/trading/unknown-fills` lists unknown-price positions and blocked symbols (a failed read is 503, never an empty list); `POST /api/superadmin/trading/unknown-fills/reconcile` calls `TradeExecutor.reconcile_unknown_fill` with the principal as actor, an enumerated source, a reason, and a price inside `UNKNOWN_FILL_RECONCILE_MAX_DEVIATION_PCT` (default 5%) of the last mark. `require_superadmin_2fa`, audited. The block it lifts guards `execute_signal` only: UNRECONCILED-FILL-BLOCK-BYPASSABLE |
| `scripts/drift_guard_report.py` | Whether the feature-drift guard is live (stats loaded, coverage above floor, buffer filled) and what its z is made of. Splits features over the threshold into zero-filled and genuinely drifted, because `DRIFT_BLOCK` acting on the first halts trading for a feed outage. Reports; changes nothing |
| `scripts/clamp_ohlc.py` | Reconstruct impossible OHLC bars into a *separate* file with a provenance sidecar recording every edit. Never overwrites the source |
| `scripts/model_provenance_report.py` | Whether every committed model artifact still hashes to its recorded digest, which directories the integrity gate actually guarantees, and which loaders reach a check at all. Reports; repairs nothing, and never recomputes a mismatched checksum |
| `scripts/adr.py` | Architecture Decision Records (Group 3 Ch 6) — numbered, immutable, two-options-minimum. `--check` runs in pre-commit; immutability is enforced against git |
| `ai/ledger/decisions.py` | The Decision Ledger (Group 3 Ch 7) — one schema for every actor's operational decisions. **Refusals are entries, not absences**, and each names the control that refused |
| `api/ai_core.py` | Read-only AI Core evidence surface: chain, budget, telemetry, capability readiness, and defensive intelligence. It never mutates state |
| `api/ai_core_actions.py` | Separately governed AI Core action surface: allowlisted gateway explanations, operator-scoped review tasks, human decision records, fixed read-only ToolBus calls, and presence capability status. No shell, broker, credential, or external-target action |
| `ai/job_runner_client.py` · `api/ai_core_jobs.py` | Typed bridge to the private `hopefx-ai-job-runner`: signs fixed paper/local job manifests server-side, binds ownership to the operator, and exposes status/cancellation without exposing the runner secret or a terminal |
| `ai/core/review_store.py` | Capped operator-scoped review-task persistence through the database key-value store with an explicit process-local fallback and durability flag |
| `frontend/src/lib/positions.ts` · `frontend/src/components/panels/PositionsTable.tsx` | Shared position sorting/filtering/measurement and reviewed close scope. The panel uses only per-ID closes for a displayed batch, revalidates before every send and never clears failed/unattempted rows (audit F-143). |
| `frontend/src/components/chat/core/` | The one chat core every chat surface shares (2026-11-23): `useChatStream` (conversation, stream with send fallback, Stop keeps the partial answer, one send/clear lock), `ChatMessageList`, `ChatComposer` + `useChatAttachments`, `renderText`, `types`. `components/ai/AIChat.tsx` is a thin wrapper over it; colours are the `--chat-*` tokens. `npx vitest run src/test/chat_core_contract.test.tsx` |
| `frontend/src/components/ai/GovernedActionPanel.tsx` | AI Core's bounded explanation/review/presence controls: model attribution, review decisions, read-only ToolBus action, opt-in speech/haptics, and local avatar-form selection |
| `frontend/src/hub/stage/OwnerPageStage.tsx` + `api/presence_world_page.py` | AI Core's Presence tab: the owner's presence world page, unchanged (sha256 pin), superadmin only, framed full size; three@0.186.1 from local `node_modules` via a scoped service worker; the old presence (`PresencePanel`) is only its fallback. `docs/ai/presence/STAGING_THE_OWNER_PAGE.md` |
| `ai/ledger/outcomes.py` | Outcome and failure memory (Group 3 Ch 8) — attaches what actually happened to a stated prediction, and feeds `ai/core/calibration.py` the `resolve()` it never had |
| `DEPLOYMENT.md` · `docs/LOCAL_DEVELOPMENT.md` | The deployment hub (one guide per target) and the macOS/Windows guide. `.env` generators: `scripts/bootstrap_dev.py` (local), `scripts/bootstrap_env.py` and `deployments/gen_env.sh` (server, held equal to `deployments/vps_bootstrap.sh` by `test_vps_env_generators_agree.py`). CI deploys via `.github/workflows/deploy.yml` → `deployments/deploy.sh` → `docker-compose.yml` |
| `deployment/change_records.py` | Change records (Group 2 Ch 6) — generated from git, risk tier derived from paths. A `core`-tier change should carry an `Expected-Effect:` commit trailer. **Warns, does not block** (ADR 0012); `CHANGE_RECORD_ENFORCE=1` makes it block. `--report` measures the KPI |
| `frontend/vendor/braces/PATCH.md` | Private, hash-attested build dependency patch and upstream compatibility corpus; not an upstream release. Registry npm audit does not assess local file contents, so CI also runs `npm run security:patches`. |
| `scripts/ci/gate_dependency_audit_report.py` | Fails closed on missing/error/inconsistent audit evidence before applying the existing published-fix policy; retains unfixed entries explicitly. |
| `tests/unit/test_ci_lock_carries_published_security_fixes.py` | Holds `requirements-ci.lock.txt` and both manifest floors at or above every published fix the production lock carries (dnspython, opentelemetry-api, soupsieve); record in `docs/audit/DEPENDENCY_SECURITY_2026-12-04.md`. |
| `scripts/refresh_security_lock.py` | Applies only an approved delta from a complete constrained resolution, preserving unrelated numerical pins and OS markers; atomic output and refusal tests. |
| `api/performance.py::_on_default_pool_loop` · `database/async_connection.py::AsyncConnectionPool.owner_loop` | Synchronous performance readers schedule on the engine's owner loop, never a new worker loop; public closed-trade aggregates are uncapped and distinguish missing outcomes. |
| `risk/manager.py` | Pre-trade gate, GARCH VaR, CVaR, Kelly sizing, kill switch, prop firm enforcement. `add_threshold_listener` lets observers hear the amber warning (60% of the drawdown limit, now evaluated on the production `update_equity` path) and any halt — after the decision, never part of it |
| `risk/vol_targeting.py` | Volatility-targeting sizing factor, pure (no I/O): trial T10's recipe — daily Garman-Klass variance plus the squared overnight gap, floored at 1e-8 → Log-HAR h=1, purged expanding walk-forward refitted every 63 sessions from the first bar on/after 2012-01-01 (embargo 5, ≥250 rows, Duan smearing, level floor) → target = median of the 252 most recent forecast vols, current included → `clip(target / forecast, 0, 2.0)`. `RiskManager.size_order` applies it before the caps only when `RISK_VOL_TARGETING_ENABLED` is true (default false); any failure is factor 1.0 + ERROR, including a flat (floored) bar in the latest 22 sessions (`fallback:floored_recent_bars`), so a dead feed cannot size up. **Stays off:** T10 failed on drawdown on 2026-12-06. Reads bars through an injected `daily_bar_provider`, which nothing wires |
| `risk/vol_target.py`, `risk/vol_target_trim.py`, `api/vol_target_trim_runner.py` | Portfolio volatility target that can only REDUCE paper size (ADR 0072, design `docs/risk/VOL_TARGET_LAYER_DESIGN.md`). EWMA covariance (com 60, no forward fill) of daily log returns; largest quantity that keeps portfolio vol <= `allocator_target_volatility` (ceiling 0.10) and the order's Euler contribution <= `position_sizing_volatility_target` (ceiling 0.01). Last cap in `RiskManager.size_order`; `409` with `max_allowed_quantity` on `POST /api/trading/orders` (`api/trading.py::_check_portfolio_vol_target`); both superadmin config write routes validate the keys (422) and record old -> new in the decision ledger. The trimmer partially closes positions when vol rises (reduce-only, rate-limited, suspends on an unknown outcome; released by `POST /api/superadmin/risk/vol-target/trim/release` in `api/superadmin/vol_target_trim.py` or `scripts/vol_target_trim_release.py`). `core/vol_target_engine_feed.py` gives the shared engine its daily bars (cache) and paper book. `VOL_TARGET_PAPER_ENABLED` and `VOL_TARGET_TRIM_PAPER_ENABLED` default false; `/health` reports `components.vol_target` and `components.vol_target_trim`. Anything unmeasured refuses. |
| `execution/oms.py` | OMS: 9 order states, GTC/IOC/FOK/GTD/DAY, OCO/bracket |
| `execution/smart_router.py` | Microstructure-aware broker routing with OFI alignment and circuit breakers |
| `monitoring/trade_logger.py` → `api/superadmin/trading_oversight.py` | Persisted shared-engine CSV fills, read only by the audited operator route and shown by `EngineFillHistory.tsx`. Personal history retains per-user ownership. |
| `api/server.py` | FastAPI router aggregator — mounts all sub-routers |
| `api/admin_jobs.py` | Superadmin heavy jobs (`/api/admin/jobs`): a FIXED set — retrain (`ml/train_with_macro.py`), multi-symbol backtest (`backtesting/multi_symbol_backtest.py`), reports (`scripts/backlog_report.py`, `model_provenance_report.py`, `drift_guard_report.py`, `schema_migration_check.py`), Monte Carlo (`scripts/reconcile_backtest.py --mc-runs 200|1000`), documentation figures (`scripts/doc_metrics.py --check|--sync`). Constant argv, enumerated options only, scrubbed env, own process group killed on timeout/cancel, `require_superadmin_2fa` on every route, start/finish in the superadmin audit chain. Each run is also recorded in a `DurableTaskStore` file (`HOPEFX_ADMIN_JOBS_STORE`); a run whose owning process died is marked failed/`interrupted` and never resumed. Not a terminal: no free-form code or arguments |
| `docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md` | Current AI safety remediation plan: no-backdoor boundary, inference/order-control fixes, provider-neutral VPS profile, internal runner-network design, and verification gates. Planning only; it does not authorize production deployment or model activation |
| `docs/audit/plans/2026-12-07-generative-ui-audit.md` | Read-only Generative UI audit: what exists (deterministic tool-result cards, six read-only chat tools, job stores), what is missing (schema, registry, validator, renderer, UI-event audit), small-model output risk, security map, first slice, and sandbox code execution from chat (PROPOSED ADR 0074). No product code |
| `api/admin_jobs.py` → `draft_improvement` | AI-drafted code proposals (ADR 0022): the one job with free text (`prompt`). One gateway call (`reasoning` role, file paths only as context), reply written to gitignored `drafts/<run_id>.md` and returned. No subprocess, no apply, no git, no auto-merge — a human does everything after the draft |
| `docs/security/TERMINAL_DESIGN.md` · `docs/security/OWNER_SELF_APPROVAL.md` | Owner decision 2026-11-12 (ADR 0059): designs for a sandboxed superadmin terminal (isolated runner container, never the app host, off by default) and owner-only self-approval with 2FA step-up. **Not implemented**; the admin jobs above remain the only superadmin execution path today |
| `api/support.py` | Customer support desk: the customer's own thread and the operator queue. Router-level auth on both; every customer read checks ownership (an opaque ticket id authorises nothing) |
| `api/community_chat.py` · `api/community_store.py` · `database/community_models.py` | Community chat (`/api/chat/rooms`, `/dm`, `/online`, `/search`, `/moderation/*`, `/ws/chat/{room}`). Durable in the database (migration `cm1a2b3c4d5e`, every row tenant-scoped); Redis only for presence and cross-worker pub/sub fan-out (per process without Redis, reported by `GET /api/chat/community/status`). Every room route goes through `_room_for`; "support" is each customer's own room; private rooms are members-only. Limits (length, attachments, flood, reaction allow-list, `reply_to`), reports, mute/ban with expiry, slow mode, tombstones, and an audit row committed with every moderation action. Moderator and support-staff rights are explicit grants a superadmin makes (never by account role; to itself only with a fresh TOTP step-up, marked `self_approved`); only a superadmin with the moderator grant sanctions an admin or superadmin; a global ban never reaches the user's own support room (owner decisions 2026-12-07). A revoked grant closes the sockets it kept open (`_reauthorise_local`, on every worker); `post()` re-checks access in its own write and each sender's sends are serialised before the flood count (`_sender_lock`); a pending invite is listed with `invited: true` (Codex review of PR #438). Inviting needs a real owner/moderator membership, a staff target needs the moderator grant in every scope, and each open socket re-checks its access every `COMMUNITY_WS_RECHECK_S` (independent review of PR #438). A banned moderator moderates nothing where the ban applies, a room ban demotes them, a banned user cannot be invited, and a failed re-check closes with 1013 (no evicted frame) so the client reconnects (second independent review). A platform moderator banned from a room does not moderate it: `_moderated_room_ids` returns an explicit `RoomScope` (third independent review). `tests/unit/test_community_banned_moderators_lose_moderation.py` · `tests/unit/test_community_foundation.py` · `tests/unit/test_community_staff_powers_are_granted.py` · `tests/unit/test_community_revoked_grants_close_sockets.py` · `tests/unit/test_community_store_write_path_is_rechecked.py` |
| `api/ws_live.py` | The **only** WebSocket surface. Holds the JWT auth gate. Never create a top-level `websocket/` package |
| `core/pickle_scan.py` | The one static pickle scanner (`pickletools`, never unpickles; stdlib only). `ai/supply_chain/pickle_scan.py` re-exports it for the report-only paths, and `ml/__init__.py::load_artifact` runs it before every unpickle, refusing only on a denylisted callable (owner decision 2026-11-24) — it lives in `core` because `ml` may not import `ai` (`package_register.toml`). `pytest tests/unit/test_model_load_refuses_denylisted_pickle.py` |
| `core/error_details.py` | The stdlib-only home of `safe_error` (exception class name + log reference to the client, full traceback to the log under logger `api.error_details`). `api/error_details.py` re-exports the same function; `ml/__init__.py` imports it from here so `import ml` never runs `api/__init__` (FastAPI). `pytest tests/unit/test_exception_info_exposure.py tests/unit/test_ml_package_imports_without_web_framework.py` |
| `core/side.py` | The one side vocabulary (MASTER_OUTSTANDING §A9). `normalise_side()` maps every accepted spelling — `buy`/`long`, `sell`/`short` in any case, any `OrderSide`/`Side` enum member — to exactly `'BUY'` / `'SELL'` and **raises** on anything else, never defaulting. `database.models.TradeSide` applies it on every bind to `trades.side` (the `orderside` ENUM); the position reconciler, `brokers.base.Position` and the position repository's SQL read its alias sets rather than keeping copies |
| `core/contract_spec.py` | The one versioned contract spec (`CONTRACT_SPEC_VERSION`, owner decision 2026-11-29, D6/D7): a lot per instrument — XAUUSD = 100 oz, XAGUSD = 5,000 oz, BTCUSD/ETHUSD = 1 coin (owner, 2026-11-30), FX = 100,000 base units — and a per-row `paper_margin_rate`. XAUUSD `paper_margin_rate` is 0.05, OANDA's published retail gold margin ("Non-major forex & gold 20:1 5.00%", https://www.oanda.com/uk-en/trading/spreads-margin/, retrieved 2026-12-07, recorded on the row as `margin_rate_source`; owner decision §A33.4); every other row keeps the 0.02 paper PLACEHOLDER and says so (`margin_rate_is_placeholder`). Commission is unchanged (no OANDA page states a gold CFD commission). With `units_per_lot` / `units_to_lots` / `lots_to_units`. Platform quantities are instrument units; an instrument with no row raises `UnknownInstrumentError`. Read by paper commission (`PaperTradingBroker._deduct_commission`), paper margin and REST margin. `margin_required` reports margin in the account currency (USD): USD-quoted rows use units x price, USD-base rows (USDJPY, USDCHF, USDCAD) use the units, and crosses (EURGBP, EURJPY, GBPJPY) need a live quote->USD rate and otherwise raise `MarginConversionUnavailable`, which the paper broker reads as no free margin (Codex P2 on PR #434; `tests/unit/test_margin_is_in_the_account_currency.py`). `pnl_to_usd` applies the same rule to paper unrealized and realized P&L, which were booked in the quote currency as if dollars. A cross with no live quote→USD rate (`usd_conversion_currency`) has every paper order refused before the fee and fill (`ConversionRateUnavailable`, REST 409 `conversion_rate_unavailable`), and an open cross whose rate disappears has unknown P&L (`None`, left out of equity, `AccountInfo.pnl_unmeasured_symbols`) — owner decision, OWNER_DIRECTIVES 110, MASTER_OUTSTANDING §A33.5; `tests/unit/test_paper_pnl_is_in_the_account_currency.py`. Spec version `2026-12-07.2`. **Fee change (owner decision, kept 2026-11-30):** the default paper fee `commission_per_lot=3.5` (`brokers/__init__.py`) is now $3.50 per 100-oz gold lot ($0.035/oz); before D6 it was divided by 100,000 and charged $0.0000035/oz, so paper P&L is now lower by the realistic fee |
| `database/backup.py` | Scheduled snapshots. SQLite uses the online backup API — a file copy loses WAL content |
| `database/restore.py` | Verify-before-restore, and six fail-closed refusals. See [`docs/runbooks/database-restore.md`](docs/runbooks/database-restore.md) |
| `ai/hub/capabilities.py` | The capability registry — 233 rows, each with an evidence locator `verify()` resolves |
| `docs/architecture/capability-adapters.md` | CA-01 source of truth for the external capability-adapter boundary: inventory, trust boundaries, secret flow, deployment limits, and the required `ToolBus` → broker → reviewed adapter path. It records architecture only; no external adapter is claimed runnable |
| `docs/architecture/model-tiers.md` | Hardware-gated model tiers S < M < L < XL: `ai/gateway/tiers.py`, `hardware.py`, `tier_router.py`, `gpu_launcher.py`. Additive and unwired; L/XL are registered but not run; launcher emits intents only and is off unless `TIER_LAUNCHER_ENABLED=true` |
| `ml/model_manifest/manifest.json` | Pinned (commit sha, licence, licence-file evidence, per-file size and hash) references to 10 third-party Hugging Face model repos (incl. two `quantised_runtime` GGUF repos) and 8 evaluation/safety/preference datasets (all `download_approved: false`); metadata only, weights are never committed. Built by `scripts/build_model_manifest.py`, fetched (dry-run default, free-space refusal, hash-verified, `--include`/`--exclude` file selection) by `scripts/fetch_model_manifest.py`, licence evidence shown by `scripts/show_manifest_licence.py`, mapped to registered `TierModel`s by `ai/gateway/manifest_tiers.py`. Unwired |
| `docs/architecture/model-eval.md` | Frozen, hash-pinned eval set and deterministic harness for the model tiers (v2: `ai/evals/model_eval_set_v2.py`; active 2026-12-14 re-freeze, citation lines only: `ai/evals/model_eval_set_2026_12_14.py` (superseding the 2026-12-13 and 2026-12-08 ones), power math `ai/evals/eval_power.py`, BM25 no-model baseline `ai/evals/retrieval_baseline.py`): `ai/evals/model_eval.py`, `model_eval_set.py`. Records to `TierRegistry` from `held_out` only; additive, unwired; one model measured once (Qwen3-4B Q4_K_M) via `scripts/run_tier_baseline.py`, nothing promoted |
| `docs/ai/research/MODEL_LICENCE_REVIEW_2026-12-03.md` | Open-weight model licence review (quoted licence text, source URLs, dates read) plus `MODEL_LICENCE_REVIEW_ADDENDUM_2026-12-03.md`; not legal advice, authorises no use |
| `docs/ai/research/EDGE_DIAGNOSIS_2026-12-04.md` | Edge diagnosis on development rows (power, target choice, information content, costs, pre-registered plan); `scripts/edge_diagnosis.py` writes its evidence JSON |
| `docs/architecture/knowledge-vault.md` | Knowledge vault: fixed zones over a local volume and a private HF repo (injected client), exactly-one-backend primary placement plus a required verified backup of irreplaceable objects on the opposite backend, quotas, audited restore, governed ingestion. Directive 63.7 boundary guard: an external backend takes only a known exportable class with a per-run approval, and trading/user/credentials/Dukascopy/CANDOR data never leaves; `HfBucketClient` is a prefix-confined, content-addressed adapter over an injected bucket API. `HubBucketApi` maps it onto the documented Storage Buckets calls on an injected hub object (unverified against the live API); `backup_schedule.py` runs the backup sweep and a third-location export plan on an injected clock and store. Additive and unwired: `ai/data_platform/placement.py`, `ai/data_platform/hf_bucket.py`, `ai/data_platform/hf_bucket_hub.py`, `ai/data_platform/backup_schedule.py`, `ai/knowledge/ingest.py` |
| `ai/data_platform/volume.py` · `ai/data_platform/volume_setup.py` | The owner's vault volume (MASTER_OUTSTANDING §A29): exact units and a 70 TB ceiling, locations A and B as `LocationGroup` backends over several roots (free-space-aware, sha256 read-back on write), backups to the opposite location via `Placement.backup_partner`, HF an optional third location for exportable classes only, `VaultDepartment`s mapped onto zones/namespaces, a resumable never-repairing `scrub`, `capacity_report`. Setup/verify scripts (`scripts/vault_volume_setup.py` dry run unless `--apply`, `scripts/vault_volume_verify.py`) and `scripts/vault_capacity_plan.py`. Unwired; no real volume used |
| `docs/architecture/planner-and-escalation.md` | Planner slot (`ai/gateway/planner_slot.py`), small-to-big escalation (`ai/gateway/escalation.py`, off unless `TIER_ESCALATION_ENABLED=true`) and the guard-model adoption gate (`ai/guardrails/guard_model_gate.py`). Additive and unwired; no model runs; hosted planners need the owner's egress decision |
| `docs/architecture/distillation-pipeline.md` | Governed distillation and LoRA plan pipeline: `ml/distill/` (plan validation, dataset provenance and guards, T²-scaled KL loss, toy student, LoRA plan that always refuses). Toy-tested on synthetic data only; no teacher generation, training or GPU; registers nothing |
| `ai/capabilities/contracts.py` | CA-02 provider-neutral adapter contract: versioned `describe` / `install` / `health` / `invoke` / `remove`, frozen JSON-safe request types, typed results, and recursive refusal of shell-carrier fields. It grants no execution authority; the CA-04 broker remains behind `ToolBus` |
| `ai/capabilities/state.py` | CA-03 explicit adapter state and transitions: seven immutable states with reason codes, operator-readable explanations, installed-version evidence, and context-bound authorization. State describes readiness; it does not bypass `ToolBus` or grant execution authority |
| `ai/capabilities/broker.py` | Audited envelope invocation acknowledges redacted attempt/outcome records before work/result exposure; compatibility paths remain unaudited; CA-04 fail-closed adapter broker: closed input schemas, explicit readiness, exact action scope, policy review, fresh health, time bounds, and output-size bounds. It has no production registrations; each future operation must remain a distinct `ToolBus` action |
| `ai/capabilities/results.py` | CA-05 provenance envelope: immutable provider observations, separately attributed model summaries, explicit timestamps/confidence, and artifact digests; broker stamps identity and retrieval time |
| `ai/capabilities/audit.py` | CA-06 partial: validated immutable invocation records, structured-input redaction and a writer interface requiring persistence acknowledgement; startup binds the existing compliance writer with database-commit acknowledgement; only validated typed records reach the sink; broker wiring remains pending |
| `compliance/compliance_manager.py` | Capability persistence acknowledges database commits and manager strict typing passes; one-manager audit writes serialize allocation/commit/publication and preserve the head on known pre-commit refusal. Each append reads the durable head for restart and lost-response continuity; SQLite manager writes acquire database ownership before allocation using fresh Engine-bound QueuePool/NullPool leases; shared pools refuse before checkout; PostgreSQL coordination, historical integrity and duplicate retry identity remain pending; legacy failures/pre-storage events remain visibly marked volatile outside the durable chain, with per-buffer 500-record/4-MiB JSON budgets, a 64-KiB record ceiling, and explicit volatile-loss counters |
| `scripts/import_unsloth_gguf.py` | Operator-only GGUF import into Ollama for an optional Unsloth-trained assistant model; the AI Hub still calls `ai/gateway/`. See `docs/AI_PROVIDER.md`. |
| `ai/gateway/` | The one door for every model call: `chain.py` (per-role ordered chains, egress policy, local Ollama leg), `client.py` (fall-through, budget, guardrails, audit, images), `adapters.py` (vendors; Ollama sees images per model), `budget.py` (spend ceilings, the 120 calls/hour brake, and the separate owner-configured eval lane of ADR 0064 item 4) |
| `ai/evals/hcb/` | HOPEFX Compound Benchmark (`hcb-2`), beside the saturated gate suite: seeded generators for reasoning, math, code (hidden tests run in `ai/sandbox`), platform QA (accepted ADRs) and tool use (the real chat tools); exact scorers; a sealed split from a gitignored host seed; canaries and overlap checks; `run_benchmark` over any `answer(prompt)`; pre-registration, exact McNemar, paired bootstrap and Holm in `compare`. Baseline UNMEASURED (no local model here) |
| `ai/inference/` | Answering-layer techniques that wrap any `answer(prompt)` and plug into HCB unchanged: a final-line scaffold, a strict answer extractor (never guesses), self-consistency over a caller-supplied sampler, best-of-N with tri-state exact verifiers (arithmetic, constraints, sandbox on the visible example, retrieval citations) and measured verifier precision/recall, and a pre-registered technique comparison with Holm across the family. `theory.py` holds the vote/verifier limits. HCB scorers and items are pinned, not changed. CLI: `scripts/hcb_techniques.py` (loopback model server only). Gains UNMEASURED |
| `ai/memory/operator_sql_backend.py` | Durable SQL backend for operator-scoped §16 memory tiers and pending long-term proposals: session, episodic, project and approved long-term survive restart; working memory intentionally stays turn-local. Operator/session columns make recovery, scoped deletion and approval lifecycle enforceable in storage |
| `ai/agent/runtime.py` | Production executor for reviewed read-only task graphs: graph-ready work runs in bounded parallel batches through ToolBus, lifecycle events go over AgentBus, and failed dependencies block downstream work |
| `ai/bus/agent_bus.py` | Typed operator-scoped agent messaging with direct in-process delivery plus Redis cross-worker publish **and demand-driven receive**; one reader per operator with local subscribers, self-echo suppressed in degraded local fallback |
| `ai/assistant/` | What every AI page shares on top of the gateway: `routing.py` (who would answer, and why not — from the gateway's own chain), `knowledge.py` (the platform reference sent with every chat turn: `platform_facts.md`, `platform_pages.json` derived by `scripts/ai_platform_catalogue.py`, live routing), `service.py` (the one chat path: routed, grounded, images, attribution), `enhanced_inference.py` (opt-in sampling/self-consistency), `user_memory.py` (workspace-scoped operator memory recall); adapter head-to-head eligibility lives in `ai/evals/adapter_head_to_head.py` |
| `ml/validation/` | Selection-bias statistics (PSR, DSR, effective sample size, CSCV PBO), purged k-fold with embargo, Holm step-down (`multiple_testing.py`), the date-block bootstrap (`block_bootstrap.py`), and a DSR whose trial count comes from `ml/experiment_tracker.py`. Research/promotion evidence only; no live caller |
| `scripts/colab_train_all.py` + `notebooks/colab_train_all.ipynb` | Runs every training job the owner's rules allow (benchmark default/prior, component skill) in a scratch clone on Colab: inputs cut before the sealed date, committed data only, network refused per job (`scripts/colab_sitecustomize/`), protected model paths fingerprinted, outputs to Drive. Registers and promotes nothing |
| `scripts/build_assistant_sft_data.py --boundary-clean` + `scripts/publish_assistant_hf.py` + `scripts/fetch_assistant_gguf.py --private-hf` | The assistant's private Hugging Face route (owner rule 63.7, directive 71): boundary-clean fine-tune data (no trade records, no HF rows, every example audited, attested manifest); upload only with a per-run approval statement, a verified-private repo and re-verified boundary-clean data; the VPS pulls with a read token from its `.env`, pinned revision and sha256. See `docs/ai/ASSISTANT_LOCAL_MODEL.md` |
| `docs/ai/ASSISTANT_CHARACTER.md` + `scripts/assistant_character_examples.py` | The assistant's behaviour spec (rules C1-C11, each citing its repository source) and its fixed, boundary-clean training examples and held-out character eval; the fine-tune `SYSTEM_PROMPT` is quoted in the spec and `tests/unit/test_assistant_character.py` keeps spec, prompt copies and examples in agreement. Explanation only: nothing here touches signals, orders or risk. |
| `scripts/build_assistant_eval_set.py` + `ml/finetune/assistant_eval.py` + `scripts/eval_assistant_adapter.py` | The assistant fact evaluation: 146 cited, line-checked items; base vs adapter scored correct/abstained/hallucinated; its sources are excluded from the fine-tune data; `scripts/check_assistant_heldout_overlap.py` checks a run's held-out split. Registers and promotes nothing |
| `ml/benchmark/` | The out-of-sample benchmark every model must pass before it counts (owner decision 2026-11-24): `data.py` is the only read boundary and drops every bar on/after the frozen test start 2024-07-10 (Gate C not approved); `models.py` the only fitter (HAR, ridge, logistic, HGB); `harness.py` symbols x horizons x targets vs baselines, purged walk-forward, date-block CIs, Holm, one experiment-ledger run per run. `python scripts/ml_benchmark.py`; see `docs/ai/ML_BENCHMARK.md` |
| `ml/mtf_features.py` | Multi-timeframe layer. Daily -> W/M/Q (`_resample_ohlcv` + `_align_to_daily`, one-period shift, conservative lag) and H1 -> 4h/1D/1W/1M (`resample_closed_bars` + `align_closed_bars`: bars from bar-open H1 stamps, attached only once their wall-clock close is at or before the decision). Nothing below H1 is derived (needs a licensed minute/tick source, owner decision). Not a model input to the benchmark family. Contract and audit: `docs/ai/MULTI_TIMEFRAME_DATA_CONTRACT.md`; `tests/unit/test_mtf_closed_bar_alignment.py`. |
| `ml/loop/regression_promotion.py` | Regression promotion gate (HAR volatility): purged OOS evidence, baseline CI, Holm over a required family, margin over the incumbent, non-proposer human approval; `promote()` only logs eligibility and activates nothing |
| `ai/gateway/genai_semconv.py` | OpenTelemetry GenAI span per gateway call, emitted from `GatewayClient._record_audit`; never carries prompt or completion content |
| `ai/gateway/sampling.py` | Sampling controls on `ModelRequest` (temperature, top_p, seed, max_tokens, sample_index): validation, per-adapter `sampling_support` (a field an adapter does not declare is reported `unsupported`, never sent), the cache-key fingerprint, and `sample_n` (N sequential `call_sync` calls with derived seeds; the first refusal stops it). Unset fields leave every call as it was |
| `ml/shared_learning.py` | Provenance-bound supervised OOF prediction events, uncertainty, exact training manifests, purged walk-forward partitions and candidate data lineage; see `docs/ai/SHARED_ML_RL_TRAINING.md` |
| `ai/learning/experience_store.py` + `ai/learning/component_experience.py` | Tenant-scoped append-only manifests/events and decision-linked ML, RL, agent, LLM and offline-assistant outputs; explicit human labels become time-cutoff training examples, not shared optimizer state |
| `ml/shared_candidate_serving.py` + `api/ml_ops.py` | Superadmin/2FA-reviewed, hash-verified and revocable PPO candidate serving; validates causal/fresh ML signals, stores the exact 38D state and suggestion under one decision lineage, and never submits orders |
| `backtesting/strategy_dry_run.py` | The dry run no strategy code goes live without (§A24). Called by `strategies/dynamic_registry.py::register_strategy` BEFORE the in-process compile, on every registration route; compiles through the registry's own namespace in `ai/sandbox` and backtests with `BacktestStrategyAdapter` + `backtesting.engine_config.BacktestEngine` on held-out committed XAUUSD bars. Independent of `LLM_CODE_EXECUTION_ENABLED` |
| `core/strategy_dry_run.py` | Composes that dry run with `ai.sandbox` and the `security` screen — `backtesting` may not import `ai`/`security` and `strategies` may not import `backtesting` (`package_register.toml`), so the registry calls this |
| `ai/sandbox/runner.py` | The shared process sandbox for agent-authored code: scrubbed env, no network, rlimits, wall-clock kill. `cpu_seconds` / `address_space_bytes` raise a run's limits within fixed maxima (the backtesting engine hangs under the 512 MiB default) |
| `ai/assistant/agentic.py` | Chat that can look things up: a model-driven planner for `ai/agent/loop.py::run_loop` over six READ-ONLY tools (`CHAT_TOOLS`; card-only lookups in `CARD_TOOLS` are run by the card selector, never offered to the model), every call through `ToolBus.invoke`, results fenced. Textual `<tool_call>` protocol (the gateway has no native function calling). At most 3 lookups per turn; no mutating tools |
| `ai/assistant/workbench.py` | Owner-scoped completed job context for Workbench follow-up chat: bounded quoted question/answer through the normal chat gateway, with no execution grant. Workbench panels keep separate conversations until navigation/reload |\n| `ai/assistant/caller.py` | The signed-in user as the chat tools reach the platform: an in-process HTTP request to the running app with the user's own token, bound per turn by the route — never supplied by the model |
| `ai/departments/assistant_ops.py` | The five chat tools: `market_chart` (`/api/trading/ohlcv`, with the last bar's date and `stale`), `risk_status` (`/api/trading/risk`), `account_balance` (`/api/billing/balance`), `platform_status` (`/api/status`), and `recent_incidents` (`/api/status/incidents`) |
| `ai/assistant/conversations.py` | Saved assistant conversations (`assistant_conversations` / `assistant_messages`): per token subject, list/fetch/rename/delete, a pending reply finished by the task that runs the turn even after the client leaves, resume after restart. Contract: `docs/ai/CHAT_CONTRACT.md` |
| `ai/generative_ui/` | Generative UI as an AI Core capability: the `ui/1.0` descriptor schema and the 15-component catalogue (`schema.py`), catalogued drill-down routes (`routes.py`), pure tool-outcome → card builders (`builders.py`), server validation and presentation (`validator.py`), the one deterministic read-only tool selector (`intent.py`) the chat card path that streams a card before the model answers (`chat_cards.py`), the owner-scoped pinned-card workspace (`workspace.py`, table `assistant_workspace_pins`), and the content-free card-interaction audit (`events.py`, `AI_UI_EVENT` in the compliance chain). The model never writes a card. `docs/ai/GENERATIVE_UI.md` |
| `ai/assistant/turn_kind.py` | Model-free small-talk classifier: a greeting/thanks/goodbye is sent the rules only and skips the tool planner |
| `ai/assistant/latency.py` | Local-model chat profile: compact prompt and tools only on lookup questions while the first chain leg is local, per-turn timing (`done.timing`, `GET /api/chat/status` `latency`), heartbeat and hosted first-byte caps, opt-in prefix warm-up switch (`CHAT_WARM_PREFIX`, started by `api/chat.py`). Measured with `scripts/measure_chat_latency.py` against `tests/support/fake_ollama.py` |
| `ai/assistant/retrieval.py` | The no-model fallback: BM25 over the platform reference (facts, pages, guides, T0/T1 registry docs) after the `can_retrieve` gate in `ai/assistant/corpus_sources.py`, extractive cited sentences labelled "not a language model", abstention below `MIN_CONFIDENCE`, and one governed read-only lookup as the user |
| `ai/assistant/corpus_sources.py` | The assistant corpus `MANIFEST` (retrieval-only `ai.knowledge` sources) and `CorpusGate`: each section is admitted only if its text matches its committed pin (`corpus_pins.toml`, re-approved with `scripts/corpus_pins.py`), its source's asset for that text passes `can_retrieve` and the licence was approved by the named `CHAT_CORPUS_LICENCE_APPROVER` (not the registrar); `install_durable_registry` registers it in `SqlKnowledgeRegistry` at startup and `ResilientGate` falls back to the bundled pinned gate, reported in `GET /api/chat/status`, if the database fails; the registry gates, it never supplies content |
| `ai/assistant/knowledge.py::platform_context` | The model's per-turn platform brief, assembled by `ai.context.assemble`: rules pinned first, excerpts fenced as untrusted, lowest-ranked dropped first with a record, never sliced |
| `ai/assistant/rerank.py` | Bradley-Terry reranker over retrieval candidates trained from `POST /api/chat/feedback`; numeric features only; used only above `MIN_EVENTS` and when held-out MRR beats BM25 order |
| `ai/agent/specs/chat.py` | The chat orchestrator's approved READ-ONLY `AgentSpec`, registered at startup; every live chat `run_loop` passes its `agent_id` |
| `ai/assistant/proactive.py` | What the AI says first: notices posted unprompted when the account crosses a risk threshold, composed from the measured figures (never generated), queued per user (`GET /api/chat/notices`) and pushed on the `alerts` WebSocket channel |
| `ai/bus/risk_threshold.py` | The risk-threshold trigger: `RiskManager` listeners → agent bus → an enqueue-only trigger (`ai/bus/triggers.py`) → drained into the proactive feed. Wired by `core/startup_factories.py::init_ai_risk_notices` |
| `ai/perception/providers.py` · `ai/perception/weights.py` | Optional perception providers (rapidocr OCR, yolox_nano detection, mediapipe gesture/expression heuristics, TF-IDF toxicity) registered at startup only when their package and sha256-pinned weights are present; skipped providers are recorded in `providers.SKIPPED`. Weights cache `<repo>/.cache/hopefx-models` (gitignored, `HOPEFX_MODEL_CACHE` overrides); licences and sources pinned beside each sha256. Evidence: `docs/audit/evidence/perception-providers-2026-11-09.json` |
| `invariants/registry.py` | Discovers the 339 `verify_*` / `catastrophic_*` predicates |

---

## ML Model Facts

Source of truth: `ml/saved_models/advanced_oos_meta.json` (trained 2026-05-08, validated 2026-05-13).

| Metric | Value | Notes |
|--------|-------|-------|
| OOS accuracy | **56.5%** (SE=0.011) | Held-out OOS set, 2017-03-09 → 2026-03-18 |
| OOS F1 | **0.6885** | |
| OOS AUC | **0.5427** | Held-out OOS (2016 bars) |
| p-value | 0.0000 | One-sided binomial H0: accuracy ≤ 0.5 |
| OOS bars (N) | 2016 | 8 OOS years, 50 total years of data |
| Walk-forward AUC | 0.5936 (mean) | 6 folds; fold 2 below-chance — see `docs/FOLD2_REGIME_ANALYSIS.md` |
| Sharpe | 1.52 | SE=0.033; gate PASSED (N=2016 ≥ 600, SE ≤ 0.10) |
| Features | 193 | Stationary-tested (ADF + KPSS) |
| Horizon | 5 bars | Matches execution engine hold period |
| Trained | 2026-05-08 | `advanced_oos.pkl` — `--years 50 --oos-years 8 --stacking` |

**Nuclear RL model** (`ml/rl_models/nuclear_decision_ppo.zip`, 449 KB):
Trained via `ml/train_rl_nuclear.py`. Powers `brain/nuclear_supervisor.py`.
7-dim observation → 4 actions (NORMAL / PAUSE / HEDGE / NUCLEAR).

---

## Component Status

| Component | Status | Notes |
|-----------|--------|-------|
| XGBoost stacking ensemble | ✅ Trained & deployed | `ml/saved_models/advanced_oos.dc7454d8b0ca.pkl` — the model the registry names (`xgb_horizon5_v3`, state quarantined, paper-only; see `ml/saved_models/registry.json`). The earlier `advanced_oos.pkl` was retired 2026-11-14 |
| Nuclear PPO RL agent | ✅ Trained | `ml/rl_models/nuclear_decision_ppo.zip` — powers nuclear supervisor |
| LSTM / Transformer / TCN / Hybrid | ✅ Trained (LSTM) | Full PyTorch implementation in `research/pipeline/models_deep.py`. Train with `python ml/train_lstm_signal.py --csv data/real/XAUUSD_lbma_daily.csv`, which writes `ml/saved_models/lstm_signal.pt` and its drift reference (the `.pt` is gitignored, so it never ships, and it has no row in `ml/saved_models/model_checksums.json` — under `APP_ENV=production` you must record one or the load is refused). Enable with `LSTM_SIGNAL_ENABLED=true LSTM_SIGNAL_WEIGHT=0.3`. Measured: 52.2% OOS, p=0.12 — not significant; see `docs/ai/DATA_AND_MODELS.md` |
| PPO RL agent (live forex trading) | ⚙️ Architecture complete, weights not trained | Full SB3 PPO implementation in `ml/rl_agent.py` with `ForexTradingEnv`. Train with `RLAgentTrainer`. Saves to `ml/saved_models/rl/hopefx_ppo.zip` |
| TimeGAN synthetic data | ⚙️ Architecture complete, never run | Full WGAN-GP implementation in `research/pipeline/synthetic.py`. Run `RegimeSynthesizer.fit()` on rare-regime bars to generate augmentation data |
| C++ execution shim | ⚙️ Source complete, not compiled | ZMQ + FIX 4.4, CPU affinity, SO_BUSY_POLL in `execution/cpp_shim/hopefx_shim.cpp`. Build: `apt-get install -y cmake libzmq3-dev && cd execution/cpp_shim && make`. Enable: `CPP_SHIM_ENABLED=true` |
| Live broker credentials | ❌ Not configured | `BROKER_TYPE=paper` by default. Set `BROKER_TYPE=oanda` + `OANDA_API_KEY` + `OANDA_ACCOUNT_ID` to go live |
| OOS accuracy (full retrain) | ✅ 56.5% (N=2016) | Retrained 2026-05-08: `python ml/train_advanced.py --years 50 --oos-years 8 --stacking`. See `advanced_oos_meta.json` for full metrics. |

---

## Security Fixes Applied (v1.18)

| # | Fix | File |
|---|-----|------|
| 1 | LLM sandbox subprocess isolation | `brain/llm_agent.py` |
| 2 | WebSocket JWT auth gate | `api/ws_live.py` |
| 3 | Redis TLS enforcement in production | `cache/redis_client.py` |
| 4 | detect-secrets pre-commit hook | `.pre-commit-config.yaml` |
| 5 | Gitignore WORDMAP.json + prop_firm_mode.json | `.gitignore` |
| 6 | .env.example deduplication + path redaction | `.env.example` |
| 7 | Terms of Service + Risk Disclosure pages | `frontend/src/pages/TermsAndRiskDisclosure.tsx` |
| 8 | Signal disclaimer on all API responses | `api/signals.py` |
| 9 | C++ shim build script + Makefile | `execution/cpp_shim/` |
| 10 | Stale model blocks inference in production | `ml/inference_engine.py` |
| 11 | This file | `ARCHITECTURE.md` |
| 12 | Live/paper mode indicator on health + dashboard | `api/health.py`, frontend header |
| 13 | Prop firm 80% drawdown Telegram alert | `notifications/telegram_bot.py` |

---

## WORDMAP.json — Nuclear/Geopolitical Risk Scorer

`WORDMAP.json` is **gitignored** (contains tuned severity weights). The nuclear
strategy system (`news/nuclear_wordmap_scorer.py`, `brain/nuclear_supervisor.py`)
loads it at startup to score geopolitical and macro events on a 0–10 severity
scale.

**The scorer works without the file.** If `WORDMAP.json` is absent, built-in
default keywords are used automatically. You only need the file to override or
extend the default weights.

### Setting up WORDMAP.json for development

```bash
cp WORDMAP.json.example WORDMAP.json
```

The example file is a fully functional starting point. It contains the same
structure as the production file with representative severity weights across
eight risk categories: `nuclear_military`, `geopolitical_conflict`,
`financial_crisis`, `central_bank`, `commodity_supply`, `pandemic_disaster`,
`political_instability`, and `sanctions_trade`.

### Customising weights

Edit `WORDMAP.json` — the `nuclear_risk` section is merged with built-in
defaults. Keys present in the file override built-in values; keys absent fall
back to built-in values. Severity scores are floats from 0.0 (no impact) to
10.0 (maximum impact).

```json
{
  "nuclear_risk": {
    "geopolitical_conflict": {
      "my custom event phrase": 7.5
    }
  }
}
```

### Verifying the scorer

```python
from news.nuclear_wordmap_scorer import NuclearWordMapScorer

scorer = NuclearWordMapScorer()
severity, action, score, meta = scorer.score_event("Central bank raises rates amid geopolitical tensions")
print(severity, meta["category_scores"])
```

---

## Governance and programme state

Not module locations, but a newcomer needs them and they live nowhere else in
this file. Each is a **command**, so its answer is current rather than a snapshot:

| Command | Answers |
|---|---|
| `python scripts/backlog_report.py` | What is left to build or fix, measured from the code |
| `python scripts/gate_evidence.py` | Which safety gates have been proven able to fail |
| `python scripts/route_auth_matrix.py --check` · `--add-new` | Every route the real app mounts at import (not routers added during lifespan) and the caller it requires (`docs/ROUTE_AUTH_MATRIX.json`), measured by running each route's dependencies as every persona. `tests/unit/test_route_authorization_matrix.py` sends real requests (anonymous, forged token, the role below, no second factor, free plan, forged webhook signature) and fails on an unlisted route; `tests/unit/test_cross_tenant_access_matrix.py` holds user A's orders, positions, balance, memory, chat history and backtest jobs out of user B's reach |
| `python scripts/drift_guard_report.py` | Whether the drift guard is running, and how much of its z is missing data rather than drift |
| `python scripts/frontend_colour_ratchet.py --check` | Hardcoded colour literals in `frontend/src`; the count may only fall |
| `python scripts/frontend_emoji_ratchet.py --check` | Emoji in `frontend/src`; the count may only fall. Emoji cannot inherit `currentColor`, so they ignore theme, hover and disabled state (F170, F175) |
| `python scripts/model_provenance_report.py --check` | ml/ modules that load a model and reach no integrity check, and committed artifacts no baseline records; both lists may only fall (A8) |
| `python scripts/schema_migration_check.py --check` | Every ORM `__tablename__` is created by a migration, not only by `create_all()` (F218) |
| `python scripts/crypto_address_collision_report.py` | Read-only: which stored crypto deposit addresses (`crypto_payments` table and the billing order store) were issued to more than one payment/order — the BTC-index-0 and ETH/USDT_ERC20 derivation collisions fixed 2026-09-25 (MASTER_OUTSTANDING §A11). Never touches the network; matching an on-chain deposit to a listed payment by amount and time is a manual owner step |
| `python scripts/frontend_capability_map.py` | Every backend capability against the page that owns it. UNOWNED means no page calls it. Measures and does not block. Standard: `docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md` |
| `python scripts/frontend_page_shell_ratchet.py --check` | Pages not yet built on `PageShell` — may only fall, and a NEW page that skips it blocks |
| `python scripts/frontend_data_reachability.py` | Which routed pages reach live data, through the import graph rather than the page file. Reports only — a static page is legitimate |
| `python scripts/frontend_emoji_codemod.py --check` · `--apply` | Converts an emoji used as an icon to the Lucide element that means it, at `size="1em"` so it follows `data-density`. Only outside string literals, in `.tsx` |
| `python scripts/frontend_size_ratchet.py --check` | Inline `fontSize` and numeric spacing utilities — the sizes `data-density` cannot reach. May only fall |
| `npx vitest run src/test/design_tokens.test.ts` (in `frontend/`) | The token layer is complete: every base colour has a light value, no token is light-only, nothing references an undeclared token, the type scale is seven ascending steps, and the AI surface never redefines `--bull`/`--bear`/`--gain`/`--loss` |
| `cd frontend && npm run lint` | Controls with no accessible name — inputs and textareas, not buttons: of the 138 first measured, exactly one was a button. Error everywhere except `frontend/a11y-debt.json`, which may only shrink (F172) |
| `python scripts/group4_preservation.py` | Whether any specification title has been dropped |
| `python scripts/docs_registry.py --check` | Document tiers, owners and contested subjects |
| `python scripts/docs_freshness.py` | Stale references and false claims in living documents |
| `python scripts/model_provenance_report.py` | Which model artifacts still match their recorded hashes, and which loaders verify anything |
| `python scripts/aos_conformance.py` | Which AI OS specification invariants this repository enforces, resolved against live predicates |

All but `backlog_report.py` run in `pre-commit` and are **ratcheted**: recorded
debt may shrink, never grow. (This said "all five" while listing six commands —
true, since `backlog_report.py` is a report rather than a gate, but a reader had
to count to find that out.) `docs/ai/specs/GROUP4_CONSTITUTION.md` is T0 — above these documents
and, on its twelve Articles, above code.

---

## Environment Variables — Key Flags

| Variable | Default | Effect |
|----------|---------|--------|
| `BROKER_TYPE` | `paper` | `paper` / `live` — controls execution routing |
| `STALE_MODEL_BLOCK` | `true` | Block inference when the model was TRAINED more than `MODEL_MAX_AGE_DAYS` ago. Age comes from a sha256-bound timestamp in `ml/saved_models/registry.json`, not the artifact's mtime — copying or touching a file is not retraining it (see AGENTS.md) |
| `DRIFT_BLOCK` | `true` | Block signals when feature drift detected |
| `ENFORCE_MULTIDAY_VAR` | `true` | Raise on sqrt(t) VaR scaling in production |
| `WS_AUTH_REQUIRED` | `true` | Require JWT on WebSocket connections |
| `REDIS_FORCE_TLS` | `false` | Auto-upgrade `redis://` → `rediss://` |
| `APP_ENV` | `production` | `production` enforces Redis TLS, stale model block |
| `STRATEGY_DRY_RUN_BARS` / `_MIN_TRADES` / `_MIN_RETURN_PCT` / `_MAX_DRAWDOWN_PCT` / `_TIMEOUT_S` | `500` / `1` / `0` / `25` / `180` | What a strategy's pre-deployment dry run must show. May tighten; may loosen only to fixed floors (≥1 order, ≥ −10% net, ≤ 50% drawdown) |
| `LLM_CODE_EXECUTION_ENABLED` | `false` | Whether the strategy GENERATOR executes model code. Does not govern deployment: every deploy runs the dry run regardless |

---

*Last updated: 2026-10-02 (v1.21 — strategy dry run, sandbox limits, dry-run and code-execution flags). Previously 2026-09-08 (v1.20 — removed two references to the deleted `websocket/` package, added the database, capability and invariant entry points, and routed programme state to the commands that measure it)*



## Broker-free personal paper lifecycle — 2026-10-05

Personal paper accounts resolve without a shared broker or external credentials.
Orders, open positions, balance/equity, partial/full closes and closed outcomes
come from the authenticated user's account. Opposite fills reduce, flatten or
reverse exposure; realized history includes both entry and exit commission.
Price-engine callbacks enforce stored stop-loss/take-profit protection and
preserve quote timestamps. The size gate reads the user's paper quote when the
shared engine is absent. Standard risk assessment uses each paper account's
starting capital and equity rather than the shared engine baseline. Configured
limits, the deployment-wide halt and CVaR gate remain enforced. Failed paper-account creation refuses shared-book
fallback; measured zero balances stay zero. Redis restores orders, brackets,
entry fees and closed outcomes, and paper working state has no expiry.

The normal order route is market-only; it rejects limit/stop requests with 422
instead of silently filling them at market. The advanced-order route retains
its separate lifecycle. Broker status distinguishes an offline simulation from
an active market-data feed. Personal paper fills now require a fresh market-data quote by default;
`PAPER_RAISE_ON_STALE=false` explicitly permits static offline demos. Cash balance
changes on realized P&L or fees; open marks change equity. Personal performance,
weekly counts, equity curves and exports derive from the same account as Positions
and Recent Trades. Closed trades alone count as performance trades. The startup
signal loop may execute orders only when `ENGINE_AUTOSTART=true` as well as
`SIGNAL_ENGINE_AUTO_TRADE=true`. Memory-only accounts do not survive restart.

The labelled moving-average-cross TEST SIGNAL (`core/paper_test_signal.py`, 2026-12-13) drives this
same paper broker through `RiskManager` and `PreTradeGate` while no model can serve paper trading. It is a plumbing check with no
measured edge, paper only, off unless `PAPER_TEST_SIGNAL_ENABLED=true`; see CLAUDE.md for its limits.

Verification and remaining limits are recorded in
`docs/audit/evidence/paper-lifecycle-2026-10-05.json`. This change does not certify
the alternative paper engine, multi-worker coherence, atomic recovery during
a Redis outage, full CI, deployed browser behavior, or live trading.


## AI execution score boundary — 2026-10-05

`core/signal_engine.py::_execute_if_approved` requires both a GOOD/STRONG grade
and a finite numeric `signal_strength_score` in [0, 1] meeting
`AUTOTRADE_MIN_SIGNAL_SCORE`. Missing, malformed, non-finite or out-of-range
scores/thresholds refuse execution before risk sizing. A grade cannot override
the threshold. Startup opt-in, live gate and risk checks remain mandatory.
Evidence: `tests/unit/test_signal_execution_score_contract.py` and
`docs/audit/evidence/trading-ai-followup-2026-10-05.json`.


## Memory governance repair — 2026-10-05

AI memory HTTP routes now use the real lowest authenticated role (`starter`),
replacing the nonexistent `viewer` role that refused every account. Approval
and rejection look only in the authenticated caller's pending proposals; even
a superadmin cannot decide another user's personal memory. Corrections and
pending proposal values run the existing secret scanner before state changes.
Rejected corrections return a generic 422; failed approval writes preserve
the proposal for retry. Approval attempts serialize within this process.

Evidence: `tests/unit/test_memory_governance_boundaries.py` and
`docs/audit/evidence/ai-memory-governance-2026-10-05.json`. This repairs existing
controls; it does not mark working/session memory writers as complete.
