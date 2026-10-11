# Phase 2-13 — declared verification environment

**Status (2026-10-11):** selected local verification passes; complete trading collection and several runtime/dependency checks remain `BLOCKED` or unmeasured.

## Evidence chain

Execution/safety-focused command `python -m pytest -q tests/unit/test_execution*.py tests/unit/test_trade_executor_comprehensive.py tests/unit/test_signal_execution_score_contract.py tests/unit/test_paper_trading_lifecycle.py` reported `1206 passed, 1 skipped` in `30.41s`. Separate command `python -m pytest -q tests/unit/test_approval_persistence_migration.py .github/tests tests/unit/test_execution_engine.py tests/unit/test_trade_executor_comprehensive.py` reported `97 passed`. `python scripts/gate_evidence.py` reported `41 gates, 41 proven`. `python scripts/ci/gate_m_ml_edge.py` reported `PASS: baseline .583, ML .612, lift .029, min lift 0, min ML acc .520`; it emitted a PyTorch-absent warning.

Model promotion had `58 passed` in an earlier run. A broader lifecycle run reported `402 passed, 2 failed` in an earlier run. A later selected run of 233 tests, including `tests/integration/test_redis.py` and paper lifecycle tests, passed without a real Redis server; it must not be represented as Redis-backed runtime verification. These are separate runs and are not combined into a single suite result.

## Classification

- **Pass:** only the exact scoped commands and results above. Gate M's reported pass is local script evidence, with its PyTorch warning retained.
- **Blocker:** full trading collection and actual Redis-backed lifecycle behavior remain unverified; the historical lifecycle failures remain visible. Missing dependencies or services are not converted to passes by skip overrides.
- **Limit:** local unit/script results do not demonstrate deployed or production runtime behavior.
