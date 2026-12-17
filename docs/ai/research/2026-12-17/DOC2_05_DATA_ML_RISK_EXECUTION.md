# Document 2 — §5.5–§5.9: Market Data, ML Lifecycle, Decisions, Risk & Execution

**Date:** 2026-12-17 · **Repo & Commit:** `HACKLOVE340/HOPEFX-AI-TRADING` @ `6c00f46` (+ PR `#551` snapshot) · **Mode:** Read-only (no live trading touched, no code edited).

---

## §5.5 Market Data & Feature Pipeline

1. **How it currently works:**
   - **Three-package boundary (ADR 0013, 2026-09-09; `CLAUDE.md:127–161`):**
     - `data_layer/` (42 `.py` files): canonical market-data **access** (`orchestrator.py`, `tick_store.py`, `feeds/`, `quality/engine.py`, `validation.py`, `lineage/`, `replay/`, `outage.py`, `mixed_source.py`, `microstructure/`, `calendar/`, `sentiment/`).
     - `data/` (13 `.py` files + datasets): live **streaming and serving** (`real_time_price_engine.py`, `depth_of_market.py`, `order_book.py`, `market_ingest.py`, `news_calendar_feed.py`, `feeds/macro.py`), plus `approved_sources/`, `macro/` (`dxy`, `us10y`, `us2y`, `vix`), and CSV histories (`XAUUSD_40Y.csv`, `XAUUSD_40Y_clamped.csv`, etc.).
     - `market_data/` (7 `.py` files): broker-side feeds (`mt5_live_feed.py`, `ibkr_feed.py`, `feed_handler.py`, `order_book.py`, `redis_cache.py`, `validation.py`).
   - `ml/cached_series.py:333–343` already implements repair disclosure in `describe()` (`· ⚑ repaired: {edited} bars reconstructed`), matching Owner Directive #26 (noting `XAUUSD_40Y.csv` contains 441 malformed bars and 31 weekend bars).
   - `ADR 0062` designates market data as a provider universe scored per symbol/timeframe with failover; OANDA is an executor only.
   - `Gate G` passed (no new legacy imports across 15 packages).
2. **Incomplete / risky / inconsistent:**
   - `data/XAUUSD_40Y.csv` contains 441 impossible OHLC bars (416 in 2000s, 25 in 2010s) and 31 weekend bars (`ml/cached_series.py:76,125`), which blocks `scripts/measure_component_skill.py` (`MASTER_OUTSTANDING.md`).
   - `AGENTS.md:185` still contradicts ADR 0013 by telling contributors "use `data_layer/`, not `data/`" (`F-12`).
   - Individual feed-adapter timestamp/timezone/precision/dedup checks and `data_layer/orchestrator.py` internals were not read line-by-line in this pass (also note: `features/` has only 2 `.py` files — `flags.py` — i.e., feature **flags**, not ML features; ML features live in `ml/` and `data_layer/orchestrator.py`).
3. **Best practical improvement:** Keep `data/` vs. `data_layer/` boundary intact (do not move files); update `AGENTS.md:185` (`F-12`); treat the 441-bar CSV repair/replacement decision as an owner data decision (`MASTER_OUTSTANDING.md`).
4. **Implemented & tested:** None in this pass (`Gate G` passed).
5. **Remaining:** Deep line-by-line inspection of `data_layer/orchestrator.py`, `data_layer/validation.py`, and instrument tick/lot-size metadata if live trading is ever prepared.

---

## §5.6 Machine Learning & Model Lifecycle

1. **How it currently works:**
   - **Active registry entry (`ml/saved_models/registry.json`):** `active_version = "xgb_horizon5_v3"`, `sha256 = dc7454d8...`, `trained_at = "2026-06-26T22:30:43.543760+00:00"` (`current.pkl -> advanced_oos.dc7454d8b0ca.pkl`).
   - **Other artifacts:** `ml/rl_models/nuclear_decision_ppo.zip` + `nuclear_decision_vecnorm.pkl` (checksummed in `model_checksums.json`), `candidates/`, per-symbol folders (`AUD_USD`, `BTC_USD`, `EUR_USD`, `GBP_USD`, `GCF`, `NZD_USD`, `USD_CAD`, `USD_CHF`, `USD_JPY`, `XAG_USD`, `XAU_USD`), candidate versions `xgb_horizon5_v4_candidate` (2026-11-04) and `xgb_horizon5_fs2` (2026-11-18).
   - **Provenance & staleness (`ml/inference_engine.py:100,109,131`):**
     - `MODEL_MAX_AGE_DAYS = 30`, `_STALE_MODEL_BLOCK = True` (default), `_DRIFT_BLOCK = True` (default at line 131 — already fixed from earlier `false`!).
     - Age is computed from SHA-256-bound `trained_at` in `registry.json` (not filesystem `mtime`); missing/mismatched/future provenance fails closed as stale (`AGENTS.md:237–250`).
     - `.pkl` artifacts are pickled on Python `3.12` (`Dockerfile`) and `ml/__init__.py::_verify_checksum` enforces provenance (`pyproject.toml:25–28`).
   - **Retrain workflows:** `.github/workflows/retrain.yml`, `quarterly_retrain.yml`, `ml-lineage.yml`; `scripts/retrain_model_bundle.py` outputs candidates outside the serving directory without auto-promoting.
   - **Local assistant fine-tuning:** `ml/finetune/`, `scripts/build_assistant_sft_data.py`, `scripts/build_assistant_eval_set.py`, `scripts/eval_adapter_head_to_head.py`, `docs/ai/ASSISTANT_LOCAL_MODEL.md`, `ADR 0081` D4 (`Qwen3-4B` LoRA must beat base on `model_eval_set_2026_12_14` + `hcb-2`).
2. **Incomplete / risky / inconsistent:**
   - **Stale active model (`F-05`):** `2026-06-26` → `2026-12-17` is **174 days old** (vs. `30`-day limit), so live inference is fail-closed blocked.
   - **Gate D FAILED (`F-05`):** `python3 scripts/ci/gate_d_model_accuracy.py` returned:
     - `sharpe_gate_passed=False` (`sharpe=0.6822`, `n_trades=752`)
     - `Sharpe=0.6822 < required 1.0`
     - `trade_evidence.json` is `reconstructed_from_oos_probabilities`, **not** a record of realised trades.
   - **Gate M blocked in sandbox (`F-17`):** `xgboost` is not installed (`No module named 'xgboost'`).
   - **Python 3.12 pickle target vs. container interpreter:** This sandbox's system interpreter is `3.11.2`, whereas `Dockerfile` and retrain workflows target Python `3.12`.
   - `ml/drift_detector.py` reference for 6 monitored models was recorded `reference_insufficient` (0 measured OOS probabilities vs. 100 needed) in `MASTER_OUTSTANDING.md`.
   - `AGENTS.md:252,276` falsely reports `DRIFT_BLOCK` code default as `false` (`F-12`).
3. **Best practical improvement:** Keep `xgb_horizon5_v3` quarantined (do **not** weaken `Gate D`/`Gate M` or set `MODEL_MAX_AGE_DAYS=0`). Update `AGENTS.md:252,276` (`F-12`). Promoting any new model requires an approved candidate passing `Gate D`, `Gate M` (including 4.1 bps cost & sealed `2024-07-10` split), and realised paper-trade evidence (owner decision).
4. **Implemented & tested:** None in this pass (`Gate D` and `Gate M` executed read-only and failed as expected).
5. **Remaining:** `F-05` (owner/research milestone), `F-12`, `F-17`.

---

## §5.7 Decision-Making & Trade Proposals

1. **How it currently works:**
   - `core/decision/HOPEFXDecisionEngine.py:1–35` defines a 5-phase pipeline: (1) Signal Generation (`StrategyBrain.analyze_joint()`), (2) ML Enrichment, (3) Risk Gate (`Gatekeeper` 11 checks + FIA 2024 + `RiskManager`), (4) Execution (`TradeExecutor` → smart router + pre-trade gate + circuit breaker + loss-streak), (5) Post-Trade.
   - Human live orders require exact-order approval when `HOPEFX_LIVE_ORDER_APPROVALS=on` (`ai/authority/live_order_queue.py`, `order_approval.py`, `solo_owner.py`, ADR 0079/0080).
   - Engine orders pass `core/live_order_gate.py::engine_order_refusal` / `engine_order_refusal_sync` against standing limits (`ai/authority/engine_limits.py`) when `HOPEFX_LIVE_ORDER_APPROVALS=on` (off by default; paper unchanged; never blocks close paths).
   - `execution/oms.py:27–45` distinguishes explicit lifecycle states: `CREATED`, `VALIDATING`, `RISK_APPROVED`, `READY`, `PENDING_NEW`, `NEW`, `SUBMITTING`, `SUBMITTED`, `SUBMISSION_UNKNOWN`, `PARTIALLY_FILLED`, `FILLED`, `PENDING_CANCEL`, `CANCEL_PENDING`, `CANCELLED`, `RECONCILIATION_REQUIRED`, `REJECTED`, `EXPIRED`.
   - `ai/execution_shadow.py` powers `shadow_place_order` / `shadow_cancel_order` with no broker/OMS import.
2. **Incomplete / risky / inconsistent:**
   - `ai/departments/markets_execution.py:568` is well-gated (passes `pre_trade_gate` + `engine_order_refusal_sync` + `BrokerOutcomeUnknown`), **but** double-check `markets_execution.py` caller auth/approval requirements (only lines `525–585` read).
   - Multiple strategy/execution paths exist (`hopefx_engine.py`, `core/decision/HOPEFXDecisionEngine.py`, `core/signal_engine.py`, `core/mcc/master_control.py`, `core/arbitrage/cross_exchange.py`) — see §5.8 for caller audit.
   - `ADR 0079/0080` (live-order solo-owner self-approval) vs. `ADR 0081 D1` ("non-financial only") wording conflict (`F-12`).
3. **Best practical improvement:** Clarify ADR 0079/0080 vs. ADR 0081 D1 with owner (`F-12`), and keep `HOPEFX_LIVE_ORDER_APPROVALS` / `FEATURE_LIVE_TRADING` explicitly documented together.
4. **Implemented & tested:** None in this pass.
5. **Remaining:** Line-by-line inspection of `core/decision/HOPEFXDecisionEngine.py` body and `ai/authority/live_order_queue.py`.

---

## §5.8 Deterministic Risk Controls

1. **How it currently works:**
   - `risk/` (28 `.py` files): `manager.py`, `gatekeeper.py`, `pre_trade_gate.py`, `circuit_breakers.py`, `enforcement.py`, `drawdown_tracker.py`, `currency_exposure.py`, `position_sizing.py`, `vol_target*.py`, `self_trade_prevention.py`, `fia_compliance.py`, `approval_tokens.py`, `lookahead_guard.py`, `orchestrator.py`, `compliance/` (`prop_engine.py`, `prop_enforcer.py`).
   - `execution/order_gate.py:162–255`: explicitly separates `reduce_only` orders, capping quantity at `min(requested_qty, abs(held), abs(venue))` so an unwind cannot reverse into new exposure; fails closed on risk-assessment exception or unsized approval.
   - `kill_switch.py`: programmatic `activate()`, `kill_switch.flag` file, event bus, `HOPEFX_KILL_SWITCH=1`, Redis latch, K8s ConfigMap `hopefx-kill-switch`. Explicitly warns it is a **software** kill switch only (`L18`).
   - `invariants/enforcement.py:100`: `_DEFAULT_MODE = "monitor"`. `core/startup_factories.py:206–218` blocks startup (`sys.exit(1)`) when `broker_type != "paper" and app_env != "test" and invariant_mode != "enforce"` **if `is_production`**, otherwise logs `WARNING`.
   - `core/live_order_gate.py` (`engine_order_refusal[_sync]`) is called at 8 active engine sites: `ai/departments/markets_execution.py:545`, `brokers/manager.py:390`, `core/signal_engine.py:2116`, `execution/fix_router.py:743`, `execution/oms.py:447`, `execution/smart_router.py:410`, `execution/trade_executor.py:635`, `hopefx_engine.py:919,1827,2158`.
   - `core/mcc/master_control.py:629` routes through `pre_trade_gate` (fail-closed, `L605–618`) and then `broker_mgr.place_order` (which calls `engine_order_refusal_sync` at `brokers/manager.py:390`).
   - `Gate L` passed (8 safety invariants verified).
2. **Incomplete / risky / inconsistent (all `.place_order` / `.submit_order` callers scanned):**
   - **Unwired, ungated classes (`F-04`):**
     - `mobile/trading.py:75–130` (`MobileTradingEngine.place_order_async`): calls `broker.place_order(...)` directly without `pre_trade_gate`, `engine_order_refusal`, or `order_gate`, and invents `str(uuid.uuid4())` if `result.get("order_id")` is missing. Confirmed **not** called by `mobile/api_v2.py:561` (which delegates to `api.trading.place_mobile_order`).
     - `social/copy_trading.py:156` (`CopyTradingEngine.broadcast_trade`): calls `self.broker.place_order(...)` directly without pre-trade gate and marks `status: "filled"` immediately. `social/__init__.py:20` defaults `broker=None`.
     - `social/copy_trading_engine.py:271` (`AdvancedCopyTradingEngine`): calls `self.broker.place_order(...)` directly without pre-trade gate / `engine_order_refusal`.
     - `core/arbitrage/cross_exchange.py:385,402`: calls `exchange.place_order(...)` (also note `_emergency_hedge` only closes `size * Decimal("0.5")`); verify lines `240–365` to confirm whether all legs are pre-trade gated and whether anything invokes `CrossExchangeEngine` in production (only `__init__.py` matched `git grep`).
     - `scripts/xauusd_bot.py:225,232,277`: standalone script calling `self.broker.place_order` directly (not imported by app).
   - **Invariant mode outside `production` (`F-06`):** `core/startup_factories.py:217` only warns (does not exit) when `BROKER_TYPE != "paper"` in `development`/`staging` with `HOPEFX_INVARIANT_MODE=monitor`. `.env.production.example:212`, `docker-compose.yml:89`, and `deployments/docker-compose.hostinger.yml:82` still default to `monitor`.
   - **Kill-switch vs. `reduce_only` order:** `execution/order_gate.py:232` comments *"The router's halt latch and kill switch still run before this"* — verify `smart_router.py` / `api/trading.py` close paths still allow emergency risk-reducing closes when `kill_switch` is active (not checked end-to-end in this pass).
   - **Decimal/float split:** `.claude/skills/README.md:55,70` documents 867 `float()` casts vs. 5 `Decimal` imports (`execution/oms.py` and `payments/` are `Decimal`; `risk/manager.py` and FIX wire are `float`).
   - **Dead risk file (`F-17`):** `risk/har_shadow_monitor.py` flagged by `Gate E`.
3. **Best practical improvement:** Decide whether `mobile/trading.py` and `social/copy_trading*.py` are deprecated/refused when `broker` is injected or routed through `api.trading` / `PreTradeGate` (`F-04`); consider blocking `BROKER_TYPE != "paper"` with `HOPEFX_INVARIANT_MODE != "enforce"` in non-test environments too (`F-06`, owner decision); verify close-order path under active `kill_switch`.
4. **Implemented & tested:** None in this pass (`Gate L` passed, `Gate E` failed on `risk/har_shadow_monitor.py`).
5. **Remaining:** `F-04`, `F-06`, `F-17`, and inspecting `risk/manager.py` sizing/rounding + `prop_firm_mode.json` + kill-switch close behavior.

---

## §5.9 Execution & Broker Integration

1. **How it currently works:**
   - `brokers/` (37 `.py` files): `paper_trading.py` (default), `oanda*.py` (`oanda_paper_clock.py`, `oanda_stream.py`, `oanda_ws.py`), `ibkr*.py` (`ibkr_fix_bridge.py`), `mt5*.py`, `alpaca.py`, `binance.py`, `bybit_connector.py`, `ccxt_connector.py`, `cme_comex.py`, `cpp_shim_connector.py`, `prop_firms/`, `factory.py`, `manager.py`, `smart_router.py`, `cancel_outcome.py`.
   - `execution/` (31 `.py` files): `oms.py`, `smart_router.py`, `fix_router.py`, `fix_adapter.py`, `trade_executor.py`, `order_gate.py`, `order_gateway.py`, `broker_call.py`, `broker_answers.py`, `broker_circuit_breaker.py`, `sl_tp_monitor.py`, `spread_monitor.py`, `market_impact.py`, `redis_state.py`, `paper_runner.py`.
   - Uncertain broker outcomes are explicitly modeled (`BrokerOutcomeUnknown`, `OrderStatus.SUBMISSION_UNKNOWN`, `RECONCILIATION_REQUIRED`) so callers do not blindly retry (`ai/departments/markets_execution.py:560–583`, `execution/oms.py:36,42`).
   - `mobile/api_v2.py:561` requires `Idempotency-Key` header (`max_length=200`), is market-only (422 for `LIMIT`/`STOP`), and delegates to `api.trading.place_mobile_order`.
   - Paper/live separation: `.env.example:195` & `.env.production.example:160` & `deployments/k8s/configmap.yaml:33` = `paper`; `FEATURE_LIVE_TRADING=false`; `k8s/k8s-configmap.yaml:34` = `oanda` (paired with `HOPEFX_INVARIANT_MODE: "enforce"`, `DRIFT_BLOCK: "true"`, `STALE_MODEL_BLOCK: "true"`).
   - `IBKR` paper vs. live ports: `4002/7497` vs. `4001/7496` (`.claude/skills/README.md:73`).
2. **Incomplete / risky / inconsistent:**
   - **Short `client_order_id` (`F-15`):** `execution/oms.py:60` generates `str(uuid.uuid4())[:8]` (only 32 bits / 8 hex chars — ~50% birthday collision probability around ~65,536 orders unless scoped per session/day by broker).
   - **Duplicate broker adapters/routers:** e.g. `brokers/smart_router.py` vs. `execution/smart_router.py`; `brokers/ibkr.py`, `ibkr_broker.py`, `ibkr_connector.py`, `interactive_brokers.py`; `brokers/oanda.py`, `oanda_broker.py`; `brokers/mt5.py`, `mt5_broker.py`. (Not all audited line-by-line to determine which are active vs. shims.)
   - **Stale `k8s` config parity:** `k8s/k8s-configmap.yaml:34` sets `BROKER_TYPE: "oanda"` while `deployments/k8s/configmap.yaml:33` sets `BROKER_TYPE: "paper"` and `HOPEFX_INVARIANT_MODE: "monitor"` (documented in `deployments/k8s/configmap.yaml:25`).
   - `core/position_reconciler.py` and `execution/redis_state.py` restart recovery were not audited line-by-line in this pass.
3. **Best practical improvement:** Widen `Order.client_order_id` (`execution/oms.py:60`) to a full UUID or broker-safe ≥16-byte ID (`F-15`, verifying broker length constraints first — e.g. FIX ClOrdID / OANDA `clientExtensions.id`), and audit `core/position_reconciler.py` before live OANDA rollout.
4. **Implemented & tested:** None in this pass.
5. **Remaining:** `F-15`, plus line-by-line audit of `brokers/oanda*.py`, `execution/oms.py` state transitions, `core/position_reconciler.py`, and `api/trading.py`.
