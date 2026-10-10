# Continuous-learning historical reference truthfulness and recovery — 2026-10-06

## Findings

The canonical feature builder accepts `macro_df=None` and emits compatibility zeros for intermarket and macro-dependent COT features. The PSI initializer previously treated those placeholders as a measured historical distribution. Those values do not prove anything about the unavailable DXY, yields, ETF, VIX, or SPX inputs. Data-layer snapshot features likewise cannot be reconstructed from the OHLCV-only reference path.

Reference initialization also ran only at startup. When durable history was not available then, references stayed unmeasured for the process lifetime even after real history became sufficient.

## Repair

The OHLCV-only initializer excludes intermarket, macro, data-layer, and the explicit macro-dependent COT features. Volume/OHLCV-derived COT features retain their existing contract. Excluded features appear as unreferenced in the existing coverage report when actually observed live; no synthetic history is invented. The evidence leader retries reference initialization during monitoring only while no references exist, leaving a ready baseline unchanged.

This does not relax training, model eligibility, OOS, promotion, P&L, or broker gates.

## Executed evidence

The two new regression cases failed before the repair and passed after it. Seven focused test files (reference initialization, multiworker coordination, observation integrity, production prediction subscription, retrainer contracts, task lifecycle, and reference recovery) reported `35 passed in 3.33s` using current-branch tests and the current-branch continuous-learning source plus this repair.

The command was `python -m pytest tests/unit/test_continuous_learning_drift_reference.py tests/unit/test_continuous_learning_multiworker_coordination.py tests/unit/test_continuous_learning_observation_integrity.py tests/unit/test_continuous_learning_prediction_stream.py tests/unit/test_continuous_learning_retrainer_contract.py tests/unit/test_continuous_learning_task_lifecycle.py tests/unit/test_continuous_learning_reference_recovery.py -q -o addopts=''`, with the available isolated dependency paths in PYTHONPATH.

`python -m py_compile ml/continuous_learning.py tests/unit/test_continuous_learning_reference_recovery.py tests/unit/test_continuous_learning_task_lifecycle.py` and `git diff --check` exited 0. Ruff was unavailable (`No module named ruff`), so no lint pass is claimed. These focused local executions do not establish full deployment or CI verification.
