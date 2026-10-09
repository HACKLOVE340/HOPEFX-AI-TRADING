# Remaining work after the branch merge (2026-10-09)

Status of every item still open on `arena/79d3ab22-hopefx-ai-trading` after the
merge of `arena/61ae6862-hopefx-ai-trading` (merge tree `28325c20`, merge
base `285afc0`). This document is the work list. Each item shows its status
and whether an owner decision is needed. Items marked **DECISION** have a
recommendation; the work continues around them and the recommendation is
applied unless the owner reverses it.

The merge commit was made with hooks bypassed (`--no-verify`) at the owner's
request, because of usage limits. The pre-commit suite was not green at that
point. The fix status below is updated as work lands.

## 1. Pre-commit blockers

| # | Item | Status | Notes |
|---|------|--------|-------|
| 1.1 | `package-ownership`: `tests/unit/test_shadow_data_validator.py` and `tests/unit/test_shadow_trading_engine.py` import `shadow`, but `package.tests.imports` does not list it | **DECISION** | Recommendation: add `shadow` to `package.tests.imports` in `package_register.toml` and review the new edge. Alternative: move the two files into a shadow-scoped test location. |
| 1.2 | `coverage-gate`: baseline run (`cov3.log`) reported 45 OK, 12 FAIL, 16 DEBT | open | Failing IDs in the baseline list below. Gate logic is not changed. |
| 1.3 | `coverage-gate` ran under `/usr/bin/python` (no pytest) in the first hook attempt | fixed in process | Run pre-commit with `.venv/bin` first on `PATH`. |
| 1.4 | `detect-secrets` false positive on dummy key in `tests/unit/test_llm_agent_stream_gateway.py` | fixed | `# pragma: allowlist secret` on a test-only key. |
| 1.5 | `ruff` UP028 in `tests/unit/test_llm_agent_stream_gateway.py` | fixed | `yield from`. |
| 1.6 | `doc-metrics`: `docs/ai/MASTER_OUTSTANDING.md` stated 217 coverage-debt modules, measured 216 | fixed | |
| 1.7 | `correction-register`: headline stale | fixed | Regenerated `docs/audit/CORRECTION_REGISTER.md`. |

### 1.2 Baseline coverage-gate failures (from `cov3.log`)

- `tests/unit/test_ai_control_plane_authorization.py::test_every_endpoint_is_classified` (fixed in worktree; re-verify)
- `tests/unit/test_ml_advanced_predictor.py::TestAdvancedPredictorPredict::test_long_direction_on_high_probability` (fixed; re-verify)
- `tests/unit/test_ml_advanced_predictor.py::TestAdvancedPredictorPredict::test_returns_neutral_when_insufficient_bars` (fixed; re-verify)
- `tests/unit/test_ml_advanced_predictor.py::TestAdvancedPredictorPredict::test_short_direction_on_low_probability` (fixed; re-verify)
- Remaining module-level gate FAILs: `shadow/__init__.py` 0%, `ml/continuous_learning.py` 80.45% (thin), `data/real_time_price_engine.py` 73.24%, `auth/router.py` ~78%, `backtesting/strategy_dry_run.py` (timeout), `database/models.py` (timeout), `cli.py` (timeout), `conftest.py` (unmeasurable).

## 2. Coverage

| # | Module | Last measured | Target | Status |
|---|--------|---------------|--------|--------|
| 2.1 | `shadow/` (`shadow/__init__.py`) | 0% (no test imports the package) | ≥80% | direct tests exist (`test_shadow_trading_engine.py` 16 pass, `test_shadow_data_validator.py` 13 pass / 2 fail). Fix the 2 failures; re-measure. |
| 2.2 | `data/real_time_price_engine.py` | 73.24% (9 files), 11 files not yet re-measured | ≥80% | re-measure; add tests if short. |
| 2.3 | `auth/router.py` | 78.12% (before CSRF file) | ≥80% | re-measure with `test_auth_csrf_validation.py`; add tests for forgot/reset, register/verify, login branches, refresh, Redis rate limit, signed-token helpers. |
| 2.4 | `ml/continuous_learning.py` | 80.45% | ≥80% with margin | add retrain-trigger and `_train_model` tests. |
| 2.5 | `ml/live_inference.py` | 82.87% | ≥80% | passing. |
| 2.6 | `brain/llm_agent.py` | 90.40% | ≥80% | passing. |
| 2.7 | `backtesting/strategy_dry_run.py` | timeout (module file alone 51 s locally; budget 60 s with gate overhead) | under budget | runaway kill budget reduced to 2 s. Further reduction (fixture caching of duplicate dry runs) pending. |
| 2.8 | `database/models.py` | timeout (60 test files) | under budget | split or narrow the mapped test set; investigate. |
| 2.9 | `cli.py` | timeout (6 test files) | under budget | investigate. |
| 2.10 | `core/startup_factories.py` (DEBT) | timeout | recorded debt | investigate. |
| 2.11 | `ml/inference_engine.py` (DEBT) | timeout | recorded debt | investigate. |
| 2.12 | `conftest.py` | unmeasurable | — | **DECISION (ADR 0017)**. Recommendation: keep it recorded as unmeasurable (root-level pytest session setup) and add to `docs/COVERAGE_UNMEASURABLE.txt` only with owner agreement. |

Recorded DEBT (non-blocking, unchanged): `api/broker.py` 36%, `core/middleware.py` 70%, `config/settings.py` 70%, `api/watchlist.py` 65%, `data_layer/orchestrator.py` 22%, `cache/redis_client.py` 40%, `execution/hopefx_engine.py` 72%, `backtesting/engine_config.py` 69%, `api/ml.py` 32%, `api/performance.py` 42%, `api/data_layer.py` 30%, `api/superadmin/auto_healing.py` 34%, `hopefx_engine.py` 50%, `api/trading.py` 57%.

## 3. Test failures and fixtures

| # | Item | Status |
|---|------|--------|
| 3.1 | `tests/unit/test_shadow_data_validator.py`: spread-gap and stale/latency tests report an empty handler list | open. Check whether the 40 bps spread case is emitted; `spread_gap_bps` is computed against `mid_p`. |
| 3.2 | `tests/unit/test_shadow_data_validator.py`: `get_divergence_rate` returns 0.2 where 0.0 is expected | open. Filters on wall-clock `datetime.now`, not the monkeypatched `time.time`. Fix the test. |
| 3.3 | `tests/unit/test_advanced_predictor_feature_set_refusal.py` | not yet run in isolation. |
| 3.4 | `ret_1` strict xfail (`tests/unit/test_prediction_components_use_right_inputs.py`) | intentional. Remove the xfail only after the live feature builder is fixed under retrain approval. |
| 3.5 | Gate-list tests (`/home/user/gate_failed_ids2.txt`, 33 IDs) | last run 3 failed / 30 passed before later fixes. Re-run. |

## 4. Decisions (recommendation applied unless reversed)

| # | Decision | Recommendation | Status |
|---|----------|----------------|--------|
| 4.1 | `package.tests` import edge to `shadow` | Add the edge in review | applied in PR; owner reviews |
| 4.2 | `ModelRegistry.verify` checksum mismatch in production | Refuse a mismatch in code (fail closed), with a regression test that fails on the pre-fix tree | **DECISION** — pending owner; fix in code |
| 4.3 | MovingAverageCrossover refusal (owner accepted) | Not executed. The three dict-analysis strategies stay registered because `BacktestStrategyAdapter` makes them backtest-reachable and `test_strategy_input_contracts.py` requires it. | **DEVIATION** — owner must confirm |
| 4.4 | `resolve_supervisor_conflict` and `ai_core_capability_readiness` classified `_VIEW` (admin-gated, `side_effects: none`) | accepted; flag | owner confirms classification |
| 4.5 | Size ratchet: 28 chart/canvas literals (9px ×9, 14px ×10, 16px ×2, 18px ×2, 20px ×1, 22px ×4) | per-site decisions | open |
| 4.6 | Spacing beyond `--pad-chip` | per-site decision | open |

## 5. Safety findings flagged to the owner (not fixed in this branch)

These need an owner decision. They are not fixed here because they change
behaviour of live trading, auth or ML safety paths.

1. Model never scored (neutral 0.5, confidence 0).
2. `LEAKAGE_CONTAMINATED` live-model block.
3. Checksum mismatch not rejected in production (see 4.2).
4. Unmeasured signals can be executed.
5. Live `_build_features` lacks `ret_1` (route to retrain; xfail in place).
6. `real_time_price_engine._validate_ohlcv_list` returns the original unvalidated bars when validation drops every row (`validated if validated else bars`). Fail-open.
7. `_flush_ticks` drops ticks on DB failure (logged as lost).
8. `WebSocketPriceFeed.active` stays True after the stream ends without `disconnect()`.
9. `ShadowDataValidator._emit` only notifies handlers during the 60 s cooldown window.
10. `auth/router.py` `revoke_session` returns "Session revoked" even when the DB update fails; `list_sessions` returns an empty list on error. Both swallow exceptions.
11. `POST /api/auth/activate-free-tier` takes `user_id` in the body with no authentication, so any caller can assign a subscription to any user. Its fallback returns success even when activation fails. Not tested yet. **Security decision for owner.**
12. `_MLMutationLease` fails closed on Redis errors (safe; covered).

## 6. Merge-phase artifacts

Safe to delete after the merge is final: `/home/user/mergeview/`, `sync_final.py`, `worktree_backup_2026-10-09.tgz`, and the conflict, resolver and patch helper scripts and lists in `/home/user/`. They are outside the repository and are not committed.
