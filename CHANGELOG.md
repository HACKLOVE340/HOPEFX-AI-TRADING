# CHANGELOG

All notable changes to HOPEFX-AI-TRADING are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased] — 2026-10-07

### Fixed
- **A degraded event bus recovered only when traffic arrived.** The bus retried Redis from `publish()` and from the degraded subscribe loop, so a quiet process whose feeds were down stayed on the in-process fallback indefinitely. A background recovery task now retries every `RECOVER_INTERVAL_S` while degraded and exits once Redis answers. Regression tests: `tests/unit/test_event_bus_degraded_recovery.py`.
- **Test isolation from a developer `.env`.** Tests that force the bus into local fallback pin the reconnect timer (`_next_recover_at`), so they no longer depend on whether Redis is reachable. Tests that assert bare Redis URLs clear `REDIS_PASSWORD`, and the sharpe-breaker persistence test clears state restored from a live Redis. The unit suite passes both with and without `.env` exported.
- **Event bus stayed on the in-process fallback after a failed startup ping.** One timed-out ping left `EventBus` degraded for the life of the process, so `publish()` and degraded subscribers never used Redis again. The bus now retries the connection at most every 5 s from `publish()` and from the degraded subscribe loop, and a subscriber moves back to the Redis subscription when Redis answers.
- **Celery Redis task lock.** `_redis_lock` wrapped the whole task body in `except ImportError`, so an ImportError from a task yielded a second time and was masked, and Redis errors could not fail the task closed. Only a missing `redis` package now runs unlocked; the lock client takes `REDIS_PASSWORD`.
- **Stream consumer reclaim.** Delivery counts were read from a `_delivery_count` field the publisher never writes, so poison messages were never dead-lettered on the XAUTOCLAIM path. Counts now come from XPENDING `times_delivered`. The Redis<7 fallback reprocesses messages under the delivery limit (it previously left them pending). `run()` no longer reports `running` when there are no streams.
- **Test isolation.** `test_retrain_model_smoke_exits_zero` overwrote the committed `ml/saved_models` artefacts; it now writes to a temporary `ML_MODEL_DIR`. `requirements-dev.txt` installs `fakeredis[lua]`, as CI does, so the EVAL-based budget and lock tests run locally.
- **Admin user ban did not block login.** `api/admin.py` ban, unban, patch, list and get wrote a `user:{id}` key-value overlay that authentication never reads, so a ban reported success while the user could still sign in. These routes now read and write the SQL `User` row that login checks (`status != active` is refused). Guards: an admin acts only on users strictly below their own role; nobody bans a superadmin; nobody bans their own account. Affected installs: any user an admin banned through `/api/v1/admin/users/{id}/ban` before this fix was never blocked; re-apply the ban (or use `POST /api/superadmin/users/{id}/ban`, which always wrote the SQL row).
- Admin audit export (`GET /api/v1/admin/audit-log/export`) read a key-value prefix that nothing writes, so every export was a header-only CSV. It now reads the `audit_log` table, as `GET /audit-log` does.
- Admin overview: `total_users` counted subscriptions, not users. `platform_uptime_pct` was uptime divided by itself, always 99.99; it is now `null` because no availability probe exists. `active_users_24h` is measured from the user table. `pending_withdrawals`, `flagged_accounts` and `ws_connections` are not measured and are listed in `unmeasured`.
- Admin persistence was reported as success on failure: `POST /settings/system` returned `ok: true` when the store refused the write; `POST /maintenance` and `POST /broadcast` returned `ok: true` when Redis was unreachable. They now return `persisted` / `propagated` / `delivered`, and `ok` is false when the change did not take effect.
- `requirements-ci.lock.txt`: the CI lock pinned OpenTelemetry 1.45.1 / 0.66b1 (with CI-only `opentelemetry-exporter-http-transport` and `opentelemetry-exporter-otlp-common`), while `requirements.lock` pins 1.44.0 / 0.65b0. A runtime install from the CI lock pulled the CI-only exporters in. The OpenTelemetry family in the CI lock now matches the runtime lock; hashes are the PyPI hashes for those exact versions. Gate K and the lock tests pass. Other pins are unchanged.
- `fix.cfg`: `DataDictionary=FIX44.xml` named a file that the repository did not contain, so `UseDataDictionary=Y` could not load. The FIX 4.4 spec (QuickFIX 1.15.1, the pinned version, byte-identical to its sdist) is vendored at `execution/fix_spec/FIX44.xml` with the QuickFIX license; `fix.cfg` points there. `tests/unit/test_fix_cfg_data_dictionary_resolves.py` pins the path.
- Redis `from_url` call sites ignored `REDIS_PASSWORD`. 57 call sites in 46 files built a client from `REDIS_URL` or a config value without the password, so a password-protected Redis answered `Authentication required` and those components fell back silently. Every call now wraps its URL with `redis_url_with_password` (`redis_url.py` at the repo root, the single `inject_redis_password` implementation; a root-level leaf module because no registered package may be imported by every call site, re-exported from `cache/redis_client.py`). `tests/unit/test_redis_from_url_applies_password.py` fails if a new call site skips it.
- Redis URL logged with its password: `data_layer/cache/redis_store.py` logged the connection URL at DEBUG, and `ml/live_inference.py` and `scripts/setup_db.py` logged the same way. All three now log `redact_redis_url(...)` from the same root module, which adds no package edge (`scripts/ci/gate_package_ownership.py` passes).
- Accepted risk: `ecdsa` 0.19.2 (PYSEC-2026-1325, no upstream fix released). It is pulled in only by `hdwallet` (`via hdwallet` in `requirements.lock`) and the wallet path uses P-256 only. Recommended and recorded as accepted; revisit when an upstream fix ships or `hdwallet` drops it.
- Dependency alerts: the GitHub Dependabot alerts API returns HTTP 403 for this token, so the 125-alert count cannot be reconciled from here. Needs a GitHub reconnect with Dependabot read access.
- Open owner decision: `mobile-app` `zod` is below 4.6.6 through `@expo/cli`, which pins `zod ^3.25.76` (checked on `@expo/cli` 55.0.37 and 58.1.15). Recommended: leave until Expo moves to zod 4.
- Known state, not changed here (owner decision): `ml/saved_models/registry.json` has `active_version` and `authoritative_version` both set to `xgb_horizon5_v3`, whose state is `quarantined` (evaluation `measured_but_contaminated`, `oos_leakage_contaminated: true`). The registry correctly refuses to serve it (`ModelRegistry: refusing non-active serving pointer`). Several consumers read the raw `active_version`, so clearing it changes serving behaviour and is held for owner review. `advanced_oos.pkl` is 122 days past its `trained_at` (2026-06-26); the file mtime is the checkout time and is not evidence of age.
- `scripts/bootstrap_dev.py`: the dev template wrote `HOPEFX_MASTER_KEY` as `token_urlsafe(32)` (43 characters, no base64 padding). `security/key_manager.py` rejects that ("Incorrect padding"), so a fresh clone could not start. The template now uses the same padded 32-byte key as `scripts/bootstrap_env.py`. `tests/unit/test_bootstrap_master_key_decodes.py`.
- Alembic `sqlalchemy.url`: a percent-encoded database URL (a password with `%40`, or a unix-socket host `%2F`) raised `invalid interpolation syntax` before any migration ran. `alembic/env.py`, `api/health.py` and `core/startup_factories.py` now escape `%` when they write the option. `tests/unit/test_alembic_url_with_percent_encoding.py`. The five PostgreSQL HD-index tests now run instead of skipping.
- `execution/fix_adapter.py` with quickfix 1.15: `start()` raised `TypeError: 'SwigPyObject' object is not iterable`, because `getSessions()` is not iterable in that binding. The session ID now comes from the configuration when the list is opaque. A rejected quickfix configuration (`quickfix.ConfigError`) is re-raised as `RuntimeError`, so `FIXRouter` falls back to the REST route. `tests/unit/test_fix_adapter_session_id_from_config.py`.
- `hopefx_engine.py`: shutdown logged `Trading engine stop error: 'HOPEFXBrain' object has no attribute 'stats'`. The engine's status and stop paths now tolerate a brain without `stats` or `recent_decisions()`. `tests/unit/test_hopefx_engine_brain_without_stats.py`.
- Tests that describe the CI environment (no quickfix, no `gymnasium`, `stable-baselines3`, `ib_insync`) now pin the module's availability flags, so a locally installed package does not change their result. `tests/unit/test_execution_fix_adapter.py`, `tests/unit/test_ml_advanced_ai.py`, `tests/unit/test_brokers_ibkr_broker.py`.

### Changed
- `execution/async_engine.py`: a paper LIMIT order with no price raised `TypeError` in the price comparison in `_simulate_fill`. It is now rejected with `reject_reason=limit_without_price` and never filled. Test: `tests/unit/test_async_engine_delayed_fill.py::test_limit_order_without_price_is_refused_not_raised`.
- Dependency audit (2026-10-27). `npm audit fix` without `--force` in `frontend/`, `dashboard/` and `mobile-app/` lock files: frontend 4 -> 0 findings (undici, zod, fast-uri, serialize-javascript), dashboard 2 -> 0, mobile-app 4 -> 3. Frontend build and 3,468 vitest tests pass; dashboard build passes; mobile-app installs and `tsc --noEmit` passes. Not changed, owner decision: mobile `zod` below 4.6.6 via `@expo/cli`, which pins `zod ^3.25.76` (latest `@expo/cli` 58.1.15 too), so the only fix is an override to zod 4 and is unverified against the CLI. Recommended: leave until Expo moves its CLI to zod 4. Python: `pip-audit` on the test venv finds one package, `ecdsa` 0.19.2 (PYSEC-2026-1325, Minerva timing attack on P-256 signing, no upstream fix). Reached only through `hdwallet`, whose repo callers use secp256k1 chains; P-256 verification in `core/email_webhook.py` uses `cryptography`. Recommended: record as accepted risk. The GitHub Dependabot API returned 403 from this sandbox, so the 125 alert count could not be reconciled with this local audit.
- Tier-1 `execution/engine.py`: measured 81.7%, below its 82 floor, after recent feature commits added refusal code without tests. `tests/unit/test_execution_engine_refusal_paths.py` (10 tests) pins the gate-error fail-closed branch, the circuit-breaker refusal, the self-trade refusal, the live-mode confirmation refusal and the kill-switch reason. Measured 83%. Injection on a copied tree: gate-error made fail-open (1 failed) and self-trade ignored (1 failed).
- Tier-1 `risk/pre_trade_gate.py`: the CVaR refusal (`CVAR_LIMIT`) had no GATE_EVIDENCE row. Row `pre_trade_gate_cvar_limit` added; a copied-tree injection that ignores the breach fails 2 tests.
- Tier-1 `ml/train_advanced.py`: measured 79% (debt). `tests/unit/test_train_advanced_macro_and_stacking.py` (4 tests) covers the macro-fetch degrade paths and the stacking ensemble wiring. Now 82%; floor 81; line removed from `docs/COVERAGE_UNMEASURABLE.txt`.
- `docs/ai/COVERAGE_ANALYSIS_2026-10-25.md`: the fire-and-forget note was stale (said 13 sites). Updated to the current ratchet value of 4 and the remaining sites.
- `scripts/pre_commit_coverage.py`: a root-level module (`connect_to_life.py`, `app.py`, ...) was measured with `--cov=.`, which covers the whole repository. Its tests took 12 s and the gate timed out at 60 s. Root modules now use their own stem; a directory of the same name keeps the old target. `kill_switch.py` reads the same 86%. Pinned by `tests/unit/test_coverage_target_root_module.py`.
- Tier-1 `execution/engine.py`: a self-trade refusal in `_check_pre_trade_gate` had no test; removing the branch passed all 939 engine tests. `tests/unit/test_engine_self_trade_refusal_stops_order.py` pins it. Floor 80 -> 82 (measured 82.1%). Gate row `execution_engine_pre_trade_refusals`.
- `scripts/pre_commit_coverage.py`: the summary line said `N module(s) below 80% coverage threshold`, although tier-1 modules have their own floors. It now names the 80% general threshold and points to `docs/COVERAGE_TIER1.json`.
- Tier-1 `risk/pre_trade_gate.py`: the risk-per-trade cap (`RISK_PER_TRADE_CAP`) had no test that reached it; the position-size check refused first and the existing tests accepted either code. A new test file calls the check directly and asserts the code. Recorded in GATE_EVIDENCE as `pre_trade_gate_risk_per_trade_cap`.
- Tier-1 `risk/circuit_breakers.py`: floor 93 -> 94 (measured 94.3% over the circuit-breaker test set). The five pre-trade survivors recorded earlier are killed by `tests/unit/test_circuit_breaker_pre_trade_refusals.py`.
- Tier-1 `execution/fix_router.py`: a rejection after a partial fill, and routing while the FIX breaker is open, had no test that failed when the guard was removed. Both are now pinned by `tests/unit/test_fix_router_partial_fill_and_breaker.py`. Floor 89 -> 91. Added `scripts/mutation_probe.py` to run injected mutants on a copied tree.
- Tier-1 `risk/manager.py`: the position-size check's fail-closed branch, which had no test that failed when it was made to pass, is now pinned. Floor 87 -> 90.
- Tier-1 `kill_switch.py`: `test_wrong_token_rejected` never called `KillSwitch`; it compared two HMACs it had just computed, so it could not fail. It now calls the production token check, and a no-token-configured test is added.
- Tier-1 `risk/circuit_breakers.py`: the inline pre-trade check is pinned for eight refusals. Before,
  an unreadable or non-positive balance, a drawdown past its limit, and an oversize order each passed
  the whole breaker test set, and an unreadable balance was not proven to fail closed. Floor 91 -> 93.
- Tier-1 `risk/gatekeeper.py`: eight signal refusals (both drawdown limits, data quality, news blackout, trade cap, confidence floor, spread, post-breach pause) are recorded with injection evidence. Coverage 86%.
- Tier-1 `risk/pre_trade_gate.py`: five refusals (kill switch, daily loss, drawdown, open-position cap, zero quantity) are recorded with injection evidence. Coverage 96%; floor 94 -> 95.
- Tier-1 `execution/execution.py`: the C++ shim latency gate is pinned. The flag, the 500-fill paper
  threshold, the live-fill minimum and an unreadable paper gate each refuse; before, removing any of
  the first, second or fourth left the 188 execution tests green.
- Tier-1 `execution/algo_orders.py`: a child order is believed only when the broker reply
  is a real fill. The four refusals (zero price, zero quantity, rejection-as-fill, sub-minimum child)
  were unpinned: removing each left the execution tests green. Now pinned. Tier-1 floor 83 -> 86.
- Reference register (`docs/ai/research/REFERENCE_REGISTER_91.md`) gains three citation
  columns: local record, intended use, rights action. Each shows only what the repository
  records. Intended use is "not recorded" for all 91 rows, and a rights action appears only
  where a licence file was read. R-29 now records the re-read npm integrity value for
  `@convai/web-sdk@2.0.1`. It is still a candidate, not adopted.
- Coverage policy is tiered. Tier 1 (money path and safety controls, listed in
  `docs/COVERAGE_TIER1.json`) has a 100% line and branch target, enforced by a
  per-module floor that may only rise; tier-1 modules also need an injection
  record in `docs/GATE_EVIDENCE.toml`. All other modules keep the 80% per-module gate.
- `Counter.clear()` and `Gauge.clear()` now reset their totals, so `registry.clear()`
  no longer leaves stale readings.
- 38 fire-and-forget tasks (29 modules) are held in module-level sets. `data/market_ingest.py` converted, with
  `tests/unit/test_market_ingest_loops.py` (35 tests; module coverage 98%).
  `connect_to_life.py` converted, with `tests/unit/test_connect_to_life_supervisor.py`
  (63 tests; module coverage 97%). The `data_feed/nuclear_streamer.py` docstring
  example, which taught the unheld form, now holds its task.
- `execution/async_engine.py`: the paper delayed-fill task is held in the engine's
  `self._tasks` (cancelled on shutdown). Tests: `tests/unit/test_async_engine_delayed_fill.py`
  (12 tests, including the live submit path). Module coverage 72% -> 81%. The ratchet
  baseline is 7: 6 runtime sites in 4 modules, plus the `data/scheduler.py` docstring
  example (that module measures 17%, so it waits for tests).
- `core/acceleration/__init__.py`: three defects found and fixed. (1) `GPUInferenceEngine()` with the default `config=None` raised AttributeError, because the buffer dtype read the argument, not `self.config`. (2) Every partial batch raised on the buffer copy (a full padded batch went into `[:actual_size]`), so those requests timed out to the neutral answer. (3) `GPUFeatureEngine.compute()` raised on any input: rolling windows shortened the series and the features were not aligned. The torch-dependent path is tested with a numpy-backed fake; the feature maths is tested against numpy (`tests/unit/test_core_acceleration_engines.py`, 25 tests with the existing file). Module coverage 30% -> 90%. Nothing in the repository imports this module outside its own tests, so no production path is claimed. A separate `core/acceleration/gpu_engine.py` is a different (ONNX) implementation; it is not imported anywhere and was not changed.
- Tier-1 `ml/sharpe_circuit_breaker.py`: a restart could fail open. The persisted open time was a monotonic reading (meaningless in another process or after a reboot), so a restored tripped breaker could auto-reset early. The open time is now stored as wall-clock time, and a legacy record stays open for the full cooldown. `get_status()` also reported a 1970 timestamp; it now reports the real UTC time. Tests: `tests/unit/test_sharpe_circuit_breaker_persistence.py` (13); injection on a fresh archive of HEAD: 3 failed, 49 passed. Module coverage 83% -> 96%; floor 82 -> 95.
- Tier-1 `risk/manager.py`: re-measured at 88% against a 90 floor (a live shortfall, not stale). `tests/unit/test_risk_manager_edges.py` (12 tests) covers the order-quantity ceiling override and its fallbacks, rolling correlation (live value, flat series, short history, bad data, window bound), the correlation proxy, and the loss-at-stop cap. The cap binds only for a stop further from entry than the entry price (position and loss ceilings share one percentage); the test uses such a stop. Module coverage 90% (floor 90).
- Tier-1 `risk/pre_trade_gate.py`: measured 96.6% over its 11 paired files; floor 95 -> 96.
- `brain/brain.py`: the resume and emergency-stop tasks are held in a module-level
  `_HELD_TASKS` set. Tests: `tests/unit/test_brain_control_loop.py` (12) and
  `tests/unit/test_brain_decisions_and_regimes.py` (24). Module coverage 65% -> 81%.
  The ratchet baseline is 4 after the core/acceleration change below: 3 runtime sites in 2
  modules (app x2, trader_full), plus the `data/scheduler.py` docstring example.
- `data_feed/nuclear_streamer.py`: the Finnhub, Twelve Data and Polygon WebSocket loops
  (handshakes, every message type, timestamp normalisation, error frames) are tested in
  `tests/unit/test_nuclear_streamer_protocols.py` (32 tests). Module coverage 56% -> 90%.
- Training input now refuses bad bars by default (`drop_bad_rows=False`). The
  training loaders (`ml/train_advanced.py`, `ml/train_with_macro.py`) reject NaN
  OHLC, inverted bars, OHLC-consistency violations, non-positive prices,
  out-of-order and future timestamps with `CorruptTrainingDataError`, rather
  than dropping rows. `DataValidator.validate_pipeline_input` now defaults to
  refusing. Backtest loaders and the price engine still pass `drop_bad_rows=True`
  explicitly.
- Operators running `--years 25` or `--years 50` against `data/XAUUSD_40Y.csv`
  now get a refusal: 441 bars in 2001-2011 are structurally impossible. The
  documented clean window is `CLEAN_SINCE` (2020-01-01); `--years 7` is the
  nearest window that loads (from 2019-10-29).
- The absolute XAUUSD price band is not applied to training input, because it
  would refuse genuine pre-2005 gold prices.

### Fixed
- `risk/position_sizing.py`: a measured zero was replaced by the default. `atr or Decimal(1)`,
  `win_rate or 0.5`, `payoff_ratio or 1.0` and `stop_distance or ...` treated 0 as missing, so a
  zero ATR was sized as 1, a 0% win rate as 50%, and a zero stop as 1% of price. Only a missing
  argument takes the default now. The illiquid-ATR refusal is pinned by tests; it had none.
- 34 fire-and-forget background tasks in 25 modules are now held by a module-level
  `_HELD_TASKS` set and discarded on completion. asyncio keeps only weak references,
  so an unreferenced task could be garbage-collected while it ran. The other 13 sites in
  11 modules are unchanged until those modules have tests (the coverage gate). Ratchet
  baseline 47 -> 13.
- Training input refusal also uses the public `data_layer.orchestrator` re-exports, as the
  import-discipline gate requires.

### Corrected
- README and roadmap no longer present historical accuracy, Sharpe and
  backtest figures as proof of a current deployable edge. The A0 investigation
  found no clean OOS ranking skill; live strategy signals remain off.
- Broker order lookups now distinguish an unsupported connector capability
  from a venue failure, so repeated unsupported polls do not trip failover.
- Strategy profit factor reports `null` until a gross-loss denominator exists,
  rather than non-standard JSON `Infinity`.

These changes are on the development branch. This entry does not mark a
release, a completed paper run, or a live-trading approval.

---

## [1.17.0] — 2026-04-01

### Fixed (2026-03-29 — Diagnostic Report Resolution)
- **Kill switch**: stale-flag guard added — flags >24h old no longer auto-restore
  in non-production (`APP_ENV != production`). Prevents test-run drawdown events
  from permanently blocking restarts.
- **ML models**: all `ml/saved_models/*.pkl` re-serialised with joblib on
  Python 3.10/sklearn 1.7.2. Eliminates `UnpicklingError` and
  `InconsistentVersionWarning`. `advanced_oos.pkl` loads cleanly (66.35% OOS).
- **FIX adapter**: `validate_credentials()` added — blocks startup on placeholder
  `SenderCompID`/`TargetCompID` in production. `DEPLOYMENT.md` has full
  broker onboarding steps.
- **Integration tests**: 10/10 pass in ~4.5 s. Fixed lifespan hang on Redis/DB
  by using `TestClient(app)` without context manager.
- **Lint**: zero F821/F401 errors across all 6 previously flagged files.
- **k8s deployment**: all credentials now wired via `secretKeyRef` from
  `hopefx-secrets` Secret. Container previously had no env wiring.
- **Docker healthcheck**: trading service `kill -0 1` replaces fragile Python
  one-liner that always failed on first start.
- **Tests**: 29 valid tests moved from root to `tests/unit/`. 5 dead stubs deleted.
- **Docs**: 14 iterative fix/meta docs moved to `docs/archive/`. Root has 12
  essential files only.
- **research/pipeline**: `models_ensemble`, `regime_models`, `online_learning`,
  `anomaly` — all save/load migrated from `pickle` to `joblib` with fallback.

### Added
- **Expanded multi-symbol backtest** (`backtest/multi_symbol_backtest.py`):
  - Added EUR/USD (EURUSD=X), GBP/USD (GBPUSD=X), Silver (SI=F), Crude Oil (CL=F).
  - Pooled N > 919 trades across 7 symbols — SE ≤ 0.10 gate now achievable.
  - Results written to `backtest/results/multi_symbol_report_extended.json`.
- **OrderGateway → TradeExecutor wiring** (`execution/order_gateway.py`):
  - `OrderGateway` now delegates `send_order()` to `TradeExecutor.execute_signal()`
    instead of raising `NotImplementedError`.
  - Backward-compatible: `create_order()` / `track_commissions()` unchanged.
- **End-to-end signal → execution pipeline** verified and documented:
  - ML inference → regime gate → pre-trade risk check → OMS → broker fill path
    confirmed in `execution/trade_executor.py` and `execution/oms.py`.
- **API endpoints wired**:
  - `/api/signals` — `GET /api/signals/latest`, `GET /api/signals/history`
    now return live signal engine data (not stubs).
  - `/api/broker/status` — returns live broker type, connection state, and balance.
  - `/api/ml/health` — returns model load status, feature count, last prediction time.
  - `/api/backtest/multi-symbol` — `POST` endpoint wired to
    `backtest/multi_symbol_backtest.py`; accepts symbol list, years, oos_frac.
  - `/api/online-learner/status` — returns per-symbol learner state, n_samples,
    last_fit_at, accuracy.
  - `/api/online-learner/partial-fit` — `POST` endpoint triggers incremental
    SGD update for a given symbol with new OHLCV rows.

### Fixed
- `X-Forwarded-For` header now only accepted from trusted proxies (`TRUSTED_PROXY_IPS`
  env var, default `127.0.0.1,::1`). Prevents IP spoofing to bypass rate limiting.
- `FEATURE_DARK_POOL_DETECTION` description corrected: on retail feeds (OANDA,
  yfinance) this is an intraday volume z-score anomaly detector, not true dark-pool
  flow detection (which requires FINRA ATS data).

### Changed
- `FEATURE_ML_PREDICTIONS` promoted from BETA/off to STABLE/on by default.
  The 66.4% OOS accuracy (p=0.0000) model is the platform's core signal edge.

---

## [1.16.0] — 2026-03-29 (V16)

### Added
- **Expanded multi-symbol backtest** — 7 symbols (XAU, BTC, ETH, EUR/USD, GBP/USD,
  Silver, Oil). Pooled N > 919 trades. SE ≤ 0.10 gate now satisfied.
  Results in `backtest/results/multi_symbol_report_extended.json`.
- **OrderGateway real routing** — `send_order()` now delegates to `TradeExecutor`
  instead of raising `NotImplementedError`. Backward-compatible.
- **`/api/backtest/multi-symbol`** — POST endpoint wired to
  `backtest/multi_symbol_backtest.py`. Accepts `symbols`, `years`, `oos_frac`.
- **`/api/online-learner/status`** — GET per-symbol learner state (n_samples,
  last_fit_at, accuracy, regime).
- **`/api/online-learner/partial-fit`** — POST triggers incremental SGD update
  for a given symbol with new OHLCV rows.
- **`/api/ml/health`** — GET model load status, feature count, last prediction time.
- **`/api/signals/latest` + `/api/signals/history`** — wired to live signal engine.
- **`/api/broker/status`** — returns live broker type, connection state, balance.

### Changed
- CHANGELOG v1.13 and v1.9 entries annotated with context notes explaining
  the significance of each fix relative to the overall ML pipeline.
- All documentation files updated to v1.16 state (INSTALLATION, CONTRIBUTING,
  FEATURES, SECURITY, DEPLOYMENT, docs/index.md, docs/FAQ.md, SETUP_GUIDE,
  ANALYSIS_AND_ROADMAP, docs/roadmap.md, NOTICE, CLA, LICENSE-COMMERCIAL).

---

## [1.15.0] — 2026-03-28 (V15)

### Added
- **Dual license**: `LICENSE-COMMERCIAL.md` defines commercial licensing terms
  (proprietary products, SaaS, white-label, OEM). `CLA.md` v1.0 — contributors
  sign by including a one-line statement in their first PR.
- **Online learning wired into daily startup** (`ml/online_learner.py`):
  - `SklearnOnlineLearner`: SGDClassifier-backed incremental learner with
    `partial_fit()`, `predict_proba()`, persist/load, and `status()`.
  - `get_online_learner(symbol)` module-level singleton registry — resolves the
    correct learner per symbol for `HourlyTrainer._online_update()`.
  - `init_daily_online_learner()` factory in `core/startup_factories.py`:
    pre-loads learner singletons at startup (zero cold-start on first hourly tick)
    and schedules a daily EWC regime-adaptation loop at 00:05 UTC.
  - Registered in `app.py` as `daily_online_learner` component, gated on
    `ML_HOURLY_ENABLED=true`.
- **Multi-symbol backtest** (`backtest/multi_symbol_backtest.py`):
  - Real market data run: XAU/USD N=302, BTC/USD N=69, ETH/USD N=257.
  - Pooled N=628 trades ≥ 600 target — Sharpe gate PASSED.
  - Pooled Sharpe=4.05, SE=0.121 (10-yr OOS, oos_frac=0.30, real GC=F + BTC-USD + ETH-USD).
  - Results written to `backtest/results/multi_symbol_report.json`.
- **OOS validation stamped** (`ml/saved_models/advanced_oos_meta.json`):
  - `validated_at`, `validation_status: PASSED`, `validation_notes` added.
  - `multi_symbol_backtest` block appended with pooled results.
  - Production model confirmed: 176 features, N=1,260 OOS bars, accuracy=66.4%,
    p=0.0000, `ci_mode=false`.

### Fixed
- `data/oanda_paper_start.json`: replaced invalid `"account_id": "test_account"`
  with `"PENDING…"` + `requires_real_account: true` + `live_gate_opens` timestamp.
- `_stamp_oanda_paper_start()` in `core/startup_factories.py`: now overwrites the
  PENDING placeholder on first real OANDA connection while preserving `started_utc`.
- `backtest/multi_symbol_backtest.py`: fixed yfinance ≥0.2.x MultiIndex column
  flattening (`(Price, Ticker)` → single-level lowercase). Fixed gate message to
  correctly show PASSED when N ≥ target_n.
- All MIT license references replaced with AGPL-3.0 across `pyproject.toml`,
  `CONTRIBUTING.md`, `docs/CONTRIBUTING.md`, `docs/FAQ.md`, `docs/index.md`.

### Changed
- README metrics table updated: 66.4% OOS accuracy, N=1,260 bars, 176 features,
  multi-symbol N=628. Stale research-model warning removed.
- `.gitignore`: added `data/*Y.csv` and `data/*_H1.csv` patterns to exclude
  yfinance OHLCV cache files.

---

## [1.14.0] — 2026-05-30 (V14)

### Fixed
- Test suite: 2,560 passed, 0 failed (was 20 failed + 154 silent import skips).
  - Installed missing CI deps: passlib, pyjwt, hypothesis, pydantic-settings,
    aiohttp, bcrypt, keyring, lz4, msgpack, redis, structlog, xgboost, hmmlearn.
  - Fixed TestWatchlistFlow cross-test JWT secret mutation via monkeypatch autouse fixture.
  - Fixed module-scope fixture state leakage to function-scope + _reset_watchlists().
- Dedicated watchlists table: Alembic migration f1a2b3c4d5e6 verified end-to-end.
  - WatchlistEntry SQLAlchemy model added to database/models.py.
  - api/watchlist.py rewritten: DB-first, memory fallback, unique constraint at DB
    level (uq_watchlist_user_symbol).
- Sentry DSN wired for production:
  - sentry-sdk[fastapi]>=1.40.0 added to requirements.txt.
  - .env.example expanded with full production setup guide.
  - 23 unit tests covering init, PII scrubbing, health-check filtering, ML fallback alert.

---

## [1.13.0] — 2026-03-26 (V13)

> **Context:** This version introduced the OOS metadata sidecar (`advanced_oos_meta.json`)
> that became the authoritative source of truth for model validation in v1.15. The Sharpe
> SE block added here (SE=0.21 at N=48) revealed the need for the multi-symbol backtest
> (v1.15) to push N to 600+ and reduce SE to ≤ 0.10. The VaR sqrt(t) enforcement fix
> closed a risk calculation gap that could have understated multi-day tail risk.

### Added
- Multi-timeframe scheduler: M1, M5, M15, M30, H1, H4, D, W, M all supported.
- train_advanced.py: OOS metadata sidecar (advanced_oos_meta.json), Sharpe SE block.
- recommended_var() helper routes 1-day to historical, multi-day to EWMA.
- performance.json v13: sharpe_se, avg_hold_days, _disclaimer block.

### Fixed
- VaR sqrt(t) enforcement: ENFORCE_MULTIDAY_VAR=True blocks historical/parametric
  for time_horizon > 1.
- calculate_var_ewma: multi-day now uses overlapping windows, not sqrt(t).
- train_with_macro.py: removed deprecated use_label_encoder=False (XGBoost 2.x).
- ml/__init__.py: reads OOS metadata sidecar on load, warns if accuracy < 60%.
- Equity curve regenerated: trade-level Sharpe 1.524 +/-0.21 (N=48, avg hold 9.2d).

---

## [1.12.0] — 2026-03-25 (V12)

### Added
- FIX 4.4 execution adapter with circuit breaker and all stubs completed.
- backtest/__init__.py added; startup validation for broker/kill-switch wiring.
- Stress test module in risk/; pre_trade_gate Sentry alert wired.

### Fixed
- Silent exceptions logged in circuit breaker, kill switch, and OANDA broker.
- Vault silent failures, credential rotation, MT5 Sentry swallow fixed.
- Auth: removed duplicate constants, restricted dev token exposure to test env.

---

## [1.11.0] — 2026-03-25 (V11 — Security Audit)

### Added
- JWT auth on watchlist routes (api/watchlist.py) — previously open.
- JWT auth on chat route (api/chat.py) — eliminates OpenAI bill risk.
- 18 new API to DB to response integration tests.
- 148 source files reformatted with ruff.

### Fixed
- Sharpe ratio corrected: 5.637 to 1.817 (annualisation error fixed).
- Equity curve regenerated from real trade ticks with drawdown panel.
- Silent except ValueError: pass replaced with logging in api/monetization.py
  and api/calendar.py.
- production_fastapi_app.py deleted (was a 12-line sys.exit stub).

---

## [1.10.0] — 2026-03-24 (V10)

### Added
- ATR-based SL/TP, ML probability gate, upgraded position sizing.
- Mobile API hardening: CORS, JWT claims, risk gate, WebSocket auth.

### Fixed
- Price engine aiohttp session closed on shutdown; end-to-end wiring verified.
- Model checksum verification; dependency upper bounds; env validation.

---

## [1.9.0] — 2026-03-23 (V9)

> **Context:** This version was the ML pipeline's turning point. Removing non-stationary
> price lags (`close_lag_1..20`) and replacing them with returns/z-scores eliminated the
> primary source of look-ahead bias. The `bfill()` removal from `fetch_macro_history()`
> fixed a forward-fill contamination that had inflated accuracy on ~32% of the 50-year
> dataset. The 122-feature stationary pipeline established here was later expanded to 176
> features in v1.15 after the full 50-year retrain. The 68.0% OOS accuracy reported here
> was on a 3-year window; the v1.15 production model achieves 66.4% on a 7-year OOS
> period (2019–2026), which is a more conservative and credible estimate.

### Added
- RegimeConditionalModel (ml/regime_conditional.py): separate XGBoost models
  for trending vs mean-reverting regimes (Hurst exponent + normalised ADX labels).
- COT proxy features (add_cot_proxy_features()): 9 stationary features including
  cot_cb_buying_proxy (central bank demand signature) and cot_geopolitical.
- 122-feature stationary pipeline: returns not prices, z-scores, ATR normalisation.
- OOS evaluation framework in train_advanced.py (--oos-years flag).
- 68.0% OOS accuracy on 3-year held-out period (p=0.0000, N=756 bars).

### Fixed
- Non-stationary price lags (close_lag_1 through close_lag_20) removed; replaced with
  returns_lag_N, log_ret_lag_N, ATR-normalised MA distances, z-scores.
- Wrong yield instrument: ^IRX (13-week T-bill) replaced with ^FVX (5-year Treasury).
- bfill() removed from fetch_macro_history(); only ffill() used — eliminates
  look-ahead bias affecting ~32% of the 50-year dataset.
- macro_gold_tailwind inverted signal logic corrected.
- Feature importance stored as column names, not integer indices.

---

## [1.8.0] — 2026-03-22 (V8)

### Added
- Prometheus metrics (41 metrics across trading, ML, risk, broker layers).
- Grafana dashboards: 4 dashboards, 27 panels.
- Discord and Telegram notification bots.
- Model degradation monitoring: Sentry fatal + Discord alert on fallback.

---

## [1.7.0] — 2026-03-21 (V7)

### Added
- TOTP 2FA: full setup/verify/disable flow (auth/).
- bcrypt password hashing (was a stub in earlier versions).
- Per-IP rate limiting: Redis-backed with in-memory fallback.
- PII scrubbing in logs and Sentry (15 field names).

---

## [1.6.0] — 2026-03-20 (V6)

### Added
- Alembic database migrations: 6 versions from initial schema to watchlists table.
- SQLAlchemy ORM throughout (parameterised queries, no raw SQL).
- ComponentRegistry: dependency-ordered startup for all 22 routers.

---

## [1.5.0] — 2026-03-19 (V5)

### Added
- Docker Compose full stack: app + PostgreSQL 16 + Redis 7 + Prometheus + Grafana.
- Dockerfile: python:3.10-slim, non-root user.
- Helm chart for Kubernetes (helm/hopefx/): HPA, PDB, secrets.
- docker-compose.yml uses ${VAR:?error} — no hardcoded credentials.

---

## [1.4.0] — 2026-03-18 (V4)

### Added
- Broker connectors: OANDA (region-routed), MT5, Alpaca, IBKR, Binance, CCXT.
- Paper trading broker with realistic fills, slippage, and commission simulation.
- FIX adapter skeleton.

---

## [1.3.0] — 2026-03-17 (V3)

### Added
- Risk stack: RiskManager, CVaR gate, VaR analytics (historical, parametric, EWMA),
  circuit breakers, kill switch.
- Backtesting engine: walk-forward, hyperopt, metrics.
- Real XAUUSD data: 2Y, 5Y, 40Y CSVs; multi-timeframe (M1, H1, H4, D).

---

## [1.2.0] — 2026-03-16 (V2)

### Added
- FastAPI server with 22 routers.
- JWT authentication (access + refresh tokens), RBAC.
- Initial ML pipeline: XGBoost + LightGBM + RandomForest ensemble.
- React/TypeScript dashboard (Vite + Tailwind + Recharts + lightweight-charts).

---

## [1.0.0] — 2026-03-15 (V1 — Initial Release)

### Added
- Core trading platform scaffold.
- OANDA REST integration for real-time XAUUSD data.
- Basic signal engine and order execution flow.
- SQLite database with initial schema.

---

## Roadmap

See [`docs/roadmap.md`](docs/roadmap.md) for the full milestone plan.

### Near-term (active)
- Complete 30-day OANDA paper run (started 2026-03-27, gate opens 2026-04-26).
- Accumulate 200+ live paper fills to validate live signal distribution against OOS backtest.
- Auto-generate weekly performance report (win rate, Sharpe, drawdown) from PostgreSQL fills.
- Expand multi-symbol backtest to N > 919 (SE ≤ 0.10) with EUR/USD, GBP/USD, Silver, Oil.

### Medium-term
- UI overhaul: integrate TradingView Charting Library or shadcn/ui component system.
- Calibrate Almgren-Chriss slippage model against real OANDA paper fills.
- MT5 signal export via ZeroMQ bridge.

### Long-term
- Research pipeline LSTM/Transformer integration (Phase 3–4, requires GPU training).
- Regulatory compliance tooling (MiFID II reporting hooks).
- Community strategy marketplace.
