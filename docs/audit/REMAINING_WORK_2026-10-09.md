# Remaining work after the branch merge (2026-10-09)

Status of every item on `arena/79d3ab22-hopefx-ai-trading` after the merge of
`arena/61ae6862-hopefx-ai-trading` (merge commit `73bffed1a`, merge tree
`28325c20`, base `285afc0`). Work is tracked on PR #369 against `main`.

Commits on this branch after the merge:

- `73bffed1a` merge (committed with `--no-verify` at the owner's request, usage limits)
- `0ad3f183c` fail closed on checksum mismatch in production paper mode; shadow edge
- `d856e4e90` price-engine, auth-router and continuous-learning coverage; priority-repair fixture fix
- `885608f06`, `e277901af`, `8912375a2` memoised scans, registry entry, register section 7 (see section 7)
- `2f0a442` gate-fixture corrections and the `merge()` false-positive annotation (see section 8)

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
| 2.4 | `ml/continuous_learning.py` | **82.37% over 191 passed** (re-measured on `2f0a442` with the gate's own mapping, 15 test files, `-m "not slow and not e2e"`); was 80.45% | **done**. The earlier "213 passed" in `d856e4e90` and `885608f06` does not match this selection; those commit messages are not amended (pushed history). `test_continuous_learning_trigger_refusals.py` (8 tests, 10 references to `trigger_retraining`) is inside the measured set and passes. |
| 2.5 | `ml/live_inference.py` | 82.87% (earlier measure) | passing |
| 2.6 | `brain/llm_agent.py` | 90.40% (earlier measure) | passing |
| 2.7 | `backtesting/strategy_dry_run.py` | **gate PASS: 89%**, gate wall time 58 s against a 60 s budget | **passing, marginal**. Fixture memoisation was tried and reverted: the 19 tests have distinct keys, so it gave no saving. Runaway kill budget is 2 s. |
| 2.8 | `cli.py` | **done.** Before: 0.00% coverage (no mapped test ran `cli.py`), gate timed out. Now `tests/unit/test_cli.py` (39 tests) runs each subcommand through `main()` and directly, with the database, cache, config and uvicorn mocked. Coverage **98.33%** (201 statements). Gate command: 110 passed, 8 deselected, 48.8 s pytest / **54 s wall** against a **70 s** budget (7 mapped files × 10 s). | **done** (owner decision §4.6). |
| 2.9 | `database/models.py` | **passing, within budget.** Before: 181 s wall against 180 s. After the fixture change (superadmin read-route responses memoised per module, so each probe runs once; assertions unchanged): gate command **1200 passed, 22 skipped, 87.48%**, 146.6 s pytest, **154 s wall** against 180 s. The dev-bootstrap subprocess cases were not changed; they are not needed to pass the budget. | **done** (owner decision §4.7: fixture speed-ups). |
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
| 3.7 | `test_inference_engine.py::TestPredict` (3 failures) | **fixed** (fixture, `2f0a442`): the eligibility verdict is stubbed for the prediction-path tests. The committed model is correctly ineligible (unproven skill, so the engine abstains). All 25 pass. |
| 3.8 | `test_ml_regime_signal_macro.py::test_ensure_daily_intraday_resamples` | **fixed, flagged** (`2f0a442`): `ensure_daily` now refuses intraday-to-daily resampling without a proven session boundary, and that is the intended production behaviour. The old expectation encoded the behaviour the refusal replaces. The test now asserts the refusal, and a daily-cadence positive case was added. **Owner to confirm the refusal.** |
| 3.9 | `test_model_live_eligibility.py::test_unproven_oos_skill_is_refused_even_when_integrity_matches` | **fixed** (fixture): the entry now records `timeframe_s` and `horizon`. Without them eligibility refuses on the contract before it reaches the skill check. |
| 3.10 | `test_model_loaders_reach_the_integrity_gate.py::test_ppo_rl_agent_load_refuses_a_corrupted_policy` | **fixed** (fixture): stable-baselines3 2.9.0 is now installed in `.venv`, so the intact control fails inside the real loader on the file format. The control now checks for the integrity refusal specifically. The leakage and integrity assertions are unchanged. |
| 3.11 | `test_promotion_requires_skill_over_base_rate.py` (4) and `test_registry_refuses_stale_training_data.py::test_rollback_is_deliberately_not_gated` | **fixed** (fixtures). Candidates record the serving contract (symbol, timeframe, horizon). The rollback tests build a real history: a version is promoted before it is restored. Rollback still refuses a version that was never promoted, which is the current, intended behaviour. The bootstrap fixture's meta file now carries the contract that `bootstrap_from_meta` reads. |
| 3.12 | `tests/unit/test_fixes.py`, `test_drift_guard_has_a_writer.py` (the `ai/agent/runtime.py:123` false positive) | **fixed**: `orchestrator.merge()` joins agent result dicts, so the `nan_leak` finding is annotated as a false positive (`2f0a442`). |

## 4. Decisions (recommendation applied unless reversed)

| # | Decision | Recommendation | Status |
|---|----------|----------------|--------|
| 4.1 | `package.tests` import edge to `shadow` | add the edge, for review | **applied**; owner reviews in PR #369 |
| 4.2 | Checksum mismatch in production | refuse in code, fail closed | **applied** (`0ad3f183c`). `verify()` already returned False on a mismatch; the gap was `core/main_loop.py`, where `PAPER_TRADING=true` in production only warned. Now fatal in production in every mode; missing artifact stays non-fatal in paper mode. Regression test fails on the pre-fix file (verified). |
| 4.3 | MovingAverageCrossover refusal (owner accepted) | **not executed**: the three dict-analysis strategies stay registered because `BacktestStrategyAdapter` makes them backtest-reachable and `test_strategy_input_contracts.py::test_structured_strategies_are_backtest_reachable` requires it. | **Owner accepted the deviation.** Revisit only with a change to `BacktestStrategyAdapter` and that contract test together. |
| 4.4 | `resolve_supervisor_conflict` and `ai_core_capability_readiness` classified `_VIEW` (admin-gated, `side_effects: none`) | accepted; flagged | owner confirms classification |
| 4.5 | Size ratchet: 28 chart/canvas literals (9px ×9, 14px ×10, 16px ×2, 18px ×2, 20px ×1, 22px ×4) | per-site decisions | open |
| 4.6 | `cli.py` gate budget | The first answer was fixture speed-ups only. Fixtures could not bring the scan-heavy set under budget, because the same repo-wide scans are reached from several tests. The owner then approved **marking the 8 repo-wide scan tests `slow`** (in `test_security_audit_detects.py` and `test_the_commands_we_tell_operators_to_run_work.py`). They still run in a full `pytest` run. Whether CI runs `slow` tests separately has not been verified. | **Owner decision recorded; applied.** |
| 4.7 | `database/models.py` gate budget (181 s against 180 s) | Owner chose **fixture speed-ups**. Applied: memoised superadmin read-route responses. Result 154 s wall (§2.9). The dev-bootstrap interpreter sharing was not needed and is not applied. | **Owner decision recorded; applied.** |
| 4.8 | `ModelRegistry`/`main_loop` behaviour in paper mode | paper mode now refuses a tampered artifact in production | **applied**; owner reviews |
| 4.9 | Gate scope for the PR | Options: changed modules only (matches the commit-time gate); full repo with a larger budget; full repo as is. | **Owner chose changed modules only.** The full `--all-files` run is still red for repo-wide coverage debt (section 7). That debt is recorded, not closed by this PR. |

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

## 8. Status after `2f0a442` (2026-10-09)

**Hook disclosure.** `2f0a442` was committed while `.git/hooks/pre-commit` was missing in this clone (the workspace reset left only the `commit-msg` trailer hook), so its pre-commit hooks did not run. This was not an approved bypass. The hook was installed afterwards (`pre-commit install`), and `pre-commit run --files` on the seven files in `2f0a442` passed every hook: whitespace, EOF, large files, merge conflicts, line endings, ruff, ruff-format, bandit, detect-secrets, the self-healer static check, the per-module coverage gate, and package boundaries. Later commits use the installed hook.

**Test results on `2f0a442`.**
- Eight triage files (analyzer, inference engine, daily aggregator, eligibility, loaders, promotion, registry): 168 passed, 1 skipped.
- Analyzer and inference-engine files after the annotation was reformatted: 74 passed, 1 skipped.
- `test_continuous_learning_trigger_refusals.py`: 8 passed.
- Gate-mapped `ml/continuous_learning.py` set: 191 passed, 82.37%.
- The full 160-file triage of the 12 gate modules was **not** re-run after these fixes.

**Still open (not done in this session).**
- Full `pre-commit run --all-files` on the post-`2f0a442` tree. Not run. The coverage gate's 3,600 s total budget is shorter than a full run (section 7). Decision needed (section 7).
- §2.8 `cli.py` and §2.9 `database/models.py` re-measures with the exact gate command, and the §4.6 and §4.7 gate-budget decisions. Fixture-only speed-ups for `database/models.py` (the dev-bootstrap `_run` interpreter-per-call and the superadmin health probes) are specified in §2.9 but not applied.
- §2.11 `ml/inference_engine.py` gate timeout (34 files). Not diagnosed.
- §2.12 `conftest.py` (DECISION, ADR 0017). Unchanged; recorded as a decision.
- §4.3 MovingAverageCrossover refusal: deviation unchanged; owner must confirm.
- Section 5 safety clusters: unchanged; still flagged, not fixed.

**New items for owner review (from this session).**
- §3.8: intraday-to-daily resampling is refused without a proven session boundary, and tests were updated to match. Confirm the refusal is intended.
- §3.11: rollback to a version that was never promoted is refused. Confirm this is intended.
- §3.12: the `merge()` annotation is a false positive, not a suppression of a real finding.

## 9. Session update after the re-clone (2026-10-09)

**Workspace re-clone.** The clone was rebuilt between turns. Its local session branch sat at the old base `46e84ae`, and the index was stale, so `git status` showed 58 untracked files. I checked by building a tree from the working directory with a temporary index: it is **identical** to the remote tip `f6a9d69`. The branch was moved to `origin/arena/79d3ab22-hopefx-ai-trading` with a mixed reset (no working-tree changes). A backup of the pre-reset worktree is at `/home/user/recovery/worktree_before_resync_2026-10-09.tgz` (30 MB).

**Environment.** `.venv` and `frontend/node_modules` were recreated (the second is needed by the docs-freshness hook). `pre-commit install` was run again, because the re-clone had removed `.git/hooks/pre-commit`. The filtered requirements are at `/home/user/req_dev_filtered.txt`, outside the repo.

**Commit `f6a9d69` hook result.** It passed every hook, with `frontend/node_modules` present. Commit `2f0a442` is documented in section 8.

**Measurements on the current tree.**
- `database/models.py` (gate command): 1200 passed, 22 skipped, 87.48%, 154 s wall against 180 s. Passing.
- `cli.py` (gate command): 79 passed, 87 s wall against 60 s, **0.00% coverage**. Failing. Open (§2.8).
- Superadmin file: 152 passed, 21 s. Dev-bootstrap and superadmin together: 164 passed, 58 s.

**Still open.** `cli.py` tests (§2.8). The full `--all-files` run after the latest commits (§7 and §4.9). `ml/inference_engine.py` gate timeout (§2.11, not diagnosed). `conftest.py` (§2.12). The §5 safety clusters.

## 10. `cli.py` coverage (2026-10-09)

- `cli.py` had no test that ran it. `tests/unit/test_cli.py` now covers every subcommand, the argument dispatch, and `cmd_start`'s encryption-key refusal and dev fallback.
- **Real bug fixed in `cli.py`:** the logging format `"hit rate: %s%"` has a bare `%`. Logging raised `incomplete format`, so `hopefx cache stats` exited 1, and `hopefx status` reported a healthy cache as "Not available". Changed to `%s%%` at two sites. The same bare-`%` pattern exists in `scripts/xauusd_bot.py` (lines 286 and 288). That file is out of scope here and is **not** changed.
