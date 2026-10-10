# Paper outcome measurement integrity

Repair program #12 continuation from
`43978f1c4a789bd6c0aee18736e82cb11b6db7c7`.

## Flow and change

Execution fills reach `ExecutionEngine._record_paper_clock_fill`; paper-run
confirmations reach `FillRecorder._record`. Missing P&L previously became a zero
return, invalid notional could also become a zero sample, and the recorder
treated entry-price slippage as realised profit. Those values contributed to
trade-level Sharpe evidence despite not being closed-trade outcomes.

The engine now requires explicit finite realised P&L, positive finite price and
executed quantity, and a finite positive notional and return. Measured zero and
losses remain valid. The recorder keeps session fills and the phase gate's
execution count, but creates no Sharpe observations from entry confirmations.
Its phase ledger stores unmeasured P&L as null instead of slippage in the wrong
units. `PaperTradingGate.record_fill()` accepts absent P&L; existing callers
with measured P&L retain their values. Phase thresholds and fill-count semantics
are unchanged. The clock refuses invalid return inputs before tracker mutation.

The current FIX router already delegates accounting to FillRecorder and avoids
duplicate event delivery. That newer repair was preserved, with no router
changes included. No live trading, thresholds, promotion gates or authorisation
settings were enabled or relaxed.

## Executed proof

Tests used the real current `SharpeProgressTracker`, clock, recorder and an
isolated file-backed phase gate. Only clock construction/access was redirected
to prevent writes to shared production state.

Test commands used
`PYTHONPATH=/workspace/scratch/c4b2dda32a57/site-packages:/workspace/scratch/79c7358925ac/audit/deps:/workspace/scratch/79c7358925ac/audit/auth-deps`:

* `python -m pytest tests/unit/test_paper_outcome_evidence.py -q -o addopts=''`
  before source edits: exit 1, **10 failed, 4 passed in 2.10s**. Failures were
  manufactured observations/ledger values and missing validation.
* The same command plus `tests/unit/test_oanda_paper_clock_full.py` and
  `tests/unit/test_paper_trading_gate.py`: exit 0, **64 passed in 3.73s**.
* The same three files plus `tests/unit/test_paper_runner.py`,
  `tests/unit/test_paper_runner_wires_the_gate.py`,
  `tests/unit/test_execution_model_pnl_evidence.py` and
  `tests/unit/test_execution_engine_deep.py`: exit 0,
  **156 passed in 5.94s**.
* Ruff check of four changed production files and the new test: exit 0,
  all checks passed. Python compilation of those files: exit 0.
* `python scripts/gate_evidence.py`: exit 0, all discovered script gates
  retained their evidence. These runtime guard rows do not enlarge that census.
* `python scripts/doc_metrics.py --check` after hydrating the current master
  document: exit 0, no measured drift, four commit-boundary figures unverified
  because this snapshot lacks `origin/main`. An initial run used an older local
  master snapshot and reported twelve stale gate-count figures; current remote
  documentation already contains the corrected counts. No historical numbers
  were invented or rewritten to hide those results.

Review: self-reviewed, lower assurance. Unit execution does not prove deployed
browser behaviour or authoritative broker outcomes.

## Remaining evidence gaps

Exact closed-trade identity, entry-model attribution, net costs, entry-notional
return normalization, duplicate close delivery and distributed durability still
need production proof. Other position-close clock callers still need review.
The model performance monitor's outcome caller remains unproven. Existing
persisted phase P&L or in-process Sharpe samples were not rewritten; a trustworthy
new forward-evidence run is required rather than retroactive certification.
Full CI and real Redis lease execution remain unverified; the local Unix-socket
experiment encountered an explicit environment permission refusal. #12 is open.
