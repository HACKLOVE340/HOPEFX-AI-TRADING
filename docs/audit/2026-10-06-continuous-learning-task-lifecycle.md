# Continuous-learning task lifecycle — 2026-10-06

## Findings

The current branch had three reproducible lifecycle failures. Cancelling retraining during an awaited collection/training step left the singleton in a busy state. A previously failed monitor raised during shutdown before the subscriber was cancelled and the evidence lease released. Calling startup while the monitor had completed did not recreate it. Regression testing also exposed a concurrent-start race that created two monitors while reference initialization yielded.

## Repair

Start and stop now share a process-local lifecycle lock. Startup retrieves a failed monitor's exception and replaces completed/missing monitor tasks. Shutdown cancels both background tasks before gathering their results, logs prior errors, clears task references, and releases the evidence lease. Retraining returns to IDLE on cancellation while preserving failure cooldown behavior.

No model activation, broker behavior, promotion threshold, OOS, P&L reconciliation, or trade-evidence gate was changed.

## Executed evidence

The source baseline was reconstructed from the exact branch blob `6e3874ed56cbc25b820e82ba4412859304ec38d9` at `5a075c542916a6ae14db69255f92a8a8c606ecd6`; its Git blob hash was checked before editing.

Three initial lifecycle tests failed against that baseline. After their repairs, a fourth concurrent-start test failed before adding the lifecycle lock. The final command `python -m pytest tests/unit/test_continuous_learning_task_lifecycle.py -q -o addopts=''` reported `4 passed in 2.01s`. `python -m py_compile ml/continuous_learning.py tests/unit/test_continuous_learning_task_lifecycle.py` exited 0.

These are focused local executions using isolated test doubles, not proof of deployment-wide runtime behavior or full CI. Prior GitHub Actions jobs had no executed steps/logs; that external verification remains open.
