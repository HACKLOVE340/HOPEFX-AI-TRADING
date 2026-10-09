# Remaining work after the branch merge (2026-10-09)

Status of every item on `arena/79d3ab22-hopefx-ai-trading` after the merge of
`arena/61ae6862-hopefx-ai-trading` (merge commit `73bffed1a`, merge tree
`28325c20`, base `285afc0`). Work is tracked on PR #369 against `main`.

Commits on this branch after the merge:

- `73bffed1a` merge (committed with `--no-verify` at the owner's request, usage limits)
- `0ad3f183c` fail closed on checksum mismatch in production paper mode; shadow edge
- `d856e4e90` price-engine, auth-router and continuous-learning coverage; priority-repair fixture fix

Each item shows its status. **DECISION** items have a recommendation; the work
continues around them and the recommendation is applied unless the owner reverses it.

## 1. Pre-commit blockers

| # | Item | Status | Evidence / notes |
|---|------|--------|------------------|
| 1.1 | `package-ownership`: test files import `shadow` | **done** (applied, for owner review) | `package_register.toml` `package.tests.imports` now includes `shadow`. Gate: "Package register and import edges match the repository". |
| 1.2 | `coverage-gate` per-module results | **open** (see section 2) | Baseline was 45 OK / 12 FAIL / 16 DEBT. |
| 1.3 | `coverage-gate` ran under `/usr/bin/python` (no pytest) | fixed in process | Run pre-commit with `.venv/bin` first on `PATH`. |
| 1.4 | `detect-secrets` false positive, dummy key in `test_llm_agent_stream_gateway.py` | fixed | `# pragma: allowlist secret`. |
| 1.5 | `ruff` UP028 in `test_llm_agent_stream_gateway.py` | fixed | `yield from`. |
| 1.6 | `doc-metrics` coverage-debt figure 217 vs measured 216 | fixed | `docs/ai/MASTER_OUTSTANDING.md:2074`. `doc_metrics.py`: 0 drifted. |
| 1.7 | `correction-register` headline stale | fixed | Regenerated. |
| 1.8 | Full `pre-commit run --all-files` | **ran; not green** (exit 1) | Non-coverage hooks (ruff, ruff-format, detect-secrets, document registry) now pass on the current tree. The coverage gate fails repo-wide: 70 FAIL, 50 DEBT, 157 OK, and the 3,600 s total budget ran out before `enhanced_ml_predictor.py`. See section 7. |

## 2. Coverage and timing

| # | Module | Measured | Status |
|---|--------|----------|--------|
| 2.1 | `shadow/` | 95.58% (3 shadow test files, 48 passed) | **done** |
| 2.2 | `data/real_time_price_engine.py` | 83.09% (37 related files, 720 passed, 1 skipped) | **done** (one fixture fix; see 3.1) |
| 2.3 | `auth/router.py` | 81.85% (mapped set + CSRF file, 482 passed, 4 skipped) | **done** |
| 2.4 | `ml/continuous_learning.py` | 82.37% (213 passed); was 80.45% | **done** (new `test_continuous_learning_trigger_refusals.py`, 8 tests) |
| 2.5 | `ml/live_inference.py` | 82.87% (earlier measure) | passing |
| 2.6 | `brain/llm_agent.py` | 90.40% (earlier measure) | passing |
| 2.7 | `backtesting/strategy_dry_run.py` | **gate PASS: 89%**, gate wall time 58 s against a 60 s budget | **passing, marginal**. Fixture memoisation was tried and reverted: the 19 tests have distinct keys, so it gave no saving. Runaway kill budget is 2 s. |
| 2.8 | `cli.py` | gate **FAIL (timeout)** at baseline; exact gate command now 53 s wall against a 60 s budget, 79 passed | **open, marginal**. Repo-wide scanners dominate (`test_the_commands_we_tell_operators_to_run_work.py`, `test_security_audit_detects.py`). Memoised both. Remaining cost: one `scan_file` walk ~8.6 s and one AST walk ~4 s over 2,359 tracked files. **DECISION:** see section 4.6. |
| 2.9 | `database/models.py` | gate **FAIL (timeout)**; exact gate command 181 s wall against a 180 s budget; 1200 passed, 22 skipped, **87.48%** | **open, at the edge**. Slow tests: 8 `test_superadmin.py` system-health route tests (~4 s each, real DB/Redis/Celery probes) and 14 `test_dev_bootstrap_seeds_the_egress_policy.py` cases (~4 s each, one fresh interpreter per case). **DECISION:** see section 4.7. |
| 2.10 | `core/startup_factories.py` | DEBT, 61% | recorded debt (non-blocking). Its gate run timed out once. |
| 2.11 | `ml/inference_engine.py` | DEBT, timed out (34 files, 180 s budget) | recorded debt (non-blocking). |
| 2.12 | `conftest.py` | unmeasurable | **DECISION** (ADR 0017): keep recorded as unmeasurable. Add to `docs/COVERAGE_UNMEASURABLE.txt` only with owner agreement. |

Recorded DEBT (non-blocking, unchanged): `api/broker.py` 36%, `core/middleware.py` 70%, `config/settings.py` 70%, `api/watchlist.py` 65%, `data_layer/orchestrator.py` 22%, `cache/redis_client.py` 40%, `execution/hopefx_engine.py` 72%, `backtesting/engine_config.py` 69%, `api/ml.py` 32%, `api/performance.py` 42%, `api/data_layer.py` 30%, `api/superadmin/auto_healing.py` 34%, `hopefx_engine.py` 50%, `api/trading.py` 57%.

## 3. Tests

| # | Item | Status |
|---|------|--------|
| 3.1 | `tests/unit/test_priority_repairs_2026_10_06.py::test_live_bridge_preserves_complete_ohlcv_history` failed inside the price-engine set | **fixed** (fixture only): bars use recent timestamps (epoch-zero bars are stale and correctly deferred); the brain has a placeholder strategy and a real `ComponentWeight` ledger, because `generate_signals` only calls `analyze_joint` with at least one strategy. All 7 pass. |
| 3.2 | `tests/unit/test_shadow_data_validator.py` (2 failures recorded earlier) | **passing now** (15 passed). |
| 3.3 | `test_advanced_predictor_feature_set_refusal.py` in isolation | **passing** (4 passed). |
| 3.4 | `ret_1` strict xfail (`test_prediction_components_use_right_inputs.py`) | intentional. Remove only after the live feature builder is fixed under retrain approval. |
| 3.5 | Gate-list tests (33 IDs) | **passing**: 32 passed, 1 expected xfail. |
| 3.6 | `test_the_commands_we_tell_operators_to_run_work.py` and `test_security_audit_detects.py` repeated repo-wide walks | **fixed** (memoised per session; assertions unchanged). |

## 4. Decisions (recommendation applied unless reversed)

| # | Decision | Recommendation | Status |
|---|----------|----------------|--------|
| 4.1 | `package.tests` import edge to `shadow` | add the edge, for review | **applied**; owner reviews in PR #369 |
| 4.2 | Checksum mismatch in production | refuse in code, fail closed | **applied** (`0ad3f183c`). `verify()` already returned False on a mismatch; the gap was `core/main_loop.py`, where `PAPER_TRADING=true` in production only warned. Now fatal in production in every mode; missing artifact stays non-fatal in paper mode. Regression test fails on the pre-fix file (verified). |
| 4.3 | MovingAverageCrossover refusal (owner accepted) | **not executed**: the three dict-analysis strategies stay registered because `BacktestStrategyAdapter` makes them backtest-reachable and `test_strategy_input_contracts.py::test_structured_strategies_are_backtest_reachable` requires it. | **DEVIATION**: owner must confirm |
| 4.4 | `resolve_supervisor_conflict` and `ai_core_capability_readiness` classified `_VIEW` (admin-gated, `side_effects: none`) | accepted; flagged | owner confirms classification |
| 4.5 | Size ratchet: 28 chart/canvas literals (9px ×9, 14px ×10, 16px ×2, 18px ×2, 20px ×1, 22px ×4) | per-site decisions | open |
| 4.6 | `cli.py` gate budget (exact command 53 s against 60 s) | Option A (recommended): leave the gate unchanged and accept the marginal pass once the repo-wide scanners are cheaper; Option B: mark the two whole-tree scanner classes `slow`, which the gate deselects with `-m "not slow and not e2e"`. Option B removes scanner tests from the gate run; neither file exercises `cli.py`, but this changes what the gate runs, so it needs owner approval. | **DECISION** |
| 4.7 | `database/models.py` gate budget (181 s against 180 s) | Recommended: stub the health probes in the system-health read-route tests (fixture-only) and run the dev-bootstrap cases in one shared interpreter. Both change how tests run, not what they assert, but they need review. | **DECISION** |
| 4.8 | `ModelRegistry`/`main_loop` behaviour in paper mode | paper mode now refuses a tampered artifact in production | **applied**; owner reviews |

## 5. Safety findings flagged to the owner (not fixed in this branch)

These change live trading, auth or ML safety behaviour, so they need an owner decision.

1. Model never scored (neutral 0.5, confidence 0).
2. `LEAKAGE_CONTAMINATED` live-model block.
3. Unmeasured signals can be executed.
4. Live `_build_features` lacks `ret_1` (route to retrain; xfail in place).
5. `real_time_price_engine._validate_ohlcv_list` returns the original unvalidated bars when validation drops every row (`validated if validated else bars`). Fail-open.
6. `_flush_ticks` drops ticks on DB failure (logged as lost).
7. `WebSocketPriceFeed.active` stays True after the stream ends without `disconnect()`.
8. `ShadowDataValidator._emit` only notifies handlers during the 60 s cooldown window.
9. `auth/router.py` `revoke_session` returns "Session revoked" even when the DB update fails; `list_sessions` returns an empty list on error. Both swallow exceptions.
10. `POST /api/auth/activate-free-tier` takes `user_id` in the body with no authentication, so any caller can assign a subscription to any user. Its fallback returns success even when activation fails. Not tested yet. **Security decision for owner.**
11. `_MLMutationLease` fails closed on Redis errors (safe; covered).

## 6. Merge-phase artifacts

Safe to delete after the merge is final: `/home/user/mergeview/`, `sync_final.py`, `worktree_backup_2026-10-09.tgz`, and the conflict, resolver and patch helper scripts and lists in `/home/user/`. They are outside the repository and are not committed.

## 7. Full pre-commit run (`--all-files`)

Run on `885608f06`, with `.venv/bin` on `PATH`. Log: `/home/user/precommit_all.log` (not committed).

- Passing now: trailing whitespace, end of file, YAML, JSON, TOML, merge conflicts, symlinks, line endings, ruff, ruff-format, bandit, detect-secrets, self-healer, decision records, plaintext credentials, document freshness, source preservation, gate injection evidence, measured figures, correction register, checksum rule, frontend literal/size/emoji ratchets, AI page catalogue, model loaders, ORM migrations, capability and AOS registers, package boundaries.
- Fixed after the run: document registry (`docs/audit/REMAINING_WORK_2026-10-09.md` registered in `docs/REGISTRY.toml`, commit `e277901af`).
- **Still failing: the per-module coverage gate, repo-wide.** 70 modules FAIL, 50 DEBT, 157 OK. Examples below 80%: `ai/departments/vision_ops.py` 65%, `data_layer/tick_store.py` 39%, `health_check_service.py` 48%, `payments/crypto/rate_feed.py` 63%, `core/event_bus.py` 73%, `validation.py` 79%, `compliance/__init__.py` 60%, `trader_full.py` 19%, `data_layer/quality/engine.py` 46%, `notifications/manager.py` 47%. Many more are 0% (for example `ml/training.py`, `ml/signal_scorer.py`, `ml/sharpe_circuit_breaker.py`).
- Timeouts: `forward_test.py`, `data_layer/feeds/macro/cftc_cot.py`, `data_layer/feeds/macro/__init__.py`, `api/__init__.py` (278 test files).
- Could not be measured: `ai/awareness/__init__.py`, `ai/policy/__init__.py`, `conftest.py`, `reports/__init__.py`. `whitelabel/rate_limiting.py` is excluded by `.coveragerc` omit and needs its omit line removed.
- Test failures inside gate runs ("pytest exited 1") for `ml/model_registry.py`, `ml/daily_aggregator.py`, `ml/regime_conditional.py`, `ml/oos_skill.py`, `ml/signal_filter.py`, `ml/model_paths.py`, `strategies/__init__.py`, `data_layer/__init__.py`. The gate's per-module test selection is broad, so these need individual triage.
- The total budget (`COVERAGE_TOTAL_TIMEOUT_SECONDS`, 3,600 s) is shorter than a full-repo run, so a single `--all-files` pass cannot finish. That needs a decision: a larger budget, or a changed-files-only gate for PRs.

This is repo-wide debt that predates this merge. It cannot be closed in this session without a multi-module coverage programme. **Decision needed:** whether the PR should be gated on changed modules only (the commit-time gate, which passes on the staged set), or on the full repository.
