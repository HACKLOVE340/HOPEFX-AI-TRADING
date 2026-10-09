# Execution model P&L evidence boundary

Continuation of repair program #12 from branch head
`3177ec34cbd6086cfb825d20cab4303de75fd8b8`; this does not close #12.

## Confirmed defect and repair

The confirmed-fill caller in `execution/engine.py` reaches
`_update_sharpe_circuit_breaker`. That helper previously defaulted absent
`realised_pnl` to zero and used `strategy_id` when explicit model provenance was
absent. It also accepted null, boolean, malformed and non-finite outcomes into
the rolling evidence window. Seven new refusal cases failed against the
unchanged source; three measured-outcome cases passed.

The helper now requires a nonempty explicit model-version string and finite
realised P&L. Missing outcomes remain absent; measured zero, negative and positive
outcomes remain samples. Existing pre-trade Sharpe checks, thresholds, model
promotion, risk and live execution authorization are unchanged. No real-money
execution was enabled or exercised.

## Executed evidence

Commands ran in the selectively hydrated source snapshot with
`PYTHONPATH=/workspace/scratch/c4b2dda32a57/site-packages:/workspace/scratch/79c7358925ac/audit/deps:/workspace/scratch/79c7358925ac/audit/auth-deps`.

* Red: `python -m pytest tests/unit/test_execution_model_pnl_evidence.py -q -o addopts=''`
  — exit 1, **7 failed, 3 passed in 2.14s**; failures were unwanted real circuit
  state, not collection/dependency errors.
* Green: `python -m pytest tests/unit/test_execution_model_pnl_evidence.py tests/unit/test_execution_engine_deep.py -q -o addopts=''`
  — exit 0, **63 passed in 2.84s**.
* Broader: the same command plus `tests/unit/test_execution_engine.py`
  — exit 0, **87 passed in 14.35s**. Best-effort test teardown logged an
  unavailable localhost Redis sweep; this provides no Redis persistence proof.
* `/workspace/scratch/79c7358925ac/audit/lint-deps/bin/ruff check execution/engine.py tests/unit/test_execution_model_pnl_evidence.py`
  — exit 0, all checks passed.
* `python -m py_compile execution/engine.py tests/unit/test_execution_model_pnl_evidence.py`
  — exit 0. Gate ledger parsed with `tomllib`, exit 0.
* Black check of the new test file passed. Full engine Black check reported
  formatting differences; full-file formatting is not claimed clean.

## Still open

This is input integrity, not proof that the broker's metadata represents a
reconciled, net-of-costs closed trade attributed to its entry model. Duplicate
terminal observations and cross-worker circuit state remain to be verified.
`ModelPerformanceMonitor.record_trade()` still lacks a proven production outcome
caller. It must not receive invented outcomes to make its backlog green.

An adjacent paper-clock caller also defaults absent P&L to zero; its closed-trade
evidence contract still needs repair and proof. No deployed browser lifecycle,
full CI or model edge is certified by these unit tests.

The isolated real Redis lease experiment was unable to connect to its own Unix
socket (`Operation not permitted`). Its two setup failures are environment
blockage, not execution evidence for or against the production lease. That
experiment is not included in this commit. No transport restriction was bypassed.

Review classification: self-reviewed, lower assurance; no independent deployed
runtime proof. Existing master outstanding classifications remain open.
