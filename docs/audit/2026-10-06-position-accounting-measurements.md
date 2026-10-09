# Position accounting measurement boundary

Continuation of repair program #12 from
`ffb3574ff603e00e89a92eeeac383aa493ad7967`.
The owner-referenced outstanding file is `docs/ai/MASTER_OUTSTANDING.md`.

## Confirmed defects

`PositionManager` checked only `<= 0` on quantity and entry/close prices.
NaN comparisons are false, infinity remains positive, and boolean True behaves
like one, allowing invalid exposure or closed P&L into account history. Marks
and protection updates had no numeric admission check. A corrupt restored or
publicly mutable entry could be closed into manufactured outcomes. Even with
finite inputs, P&L multiplication could overflow before deletion of exposure.

The close-to-clock path also used zero return when entry notional underflowed
to zero and accepted infinite notional as a zero return. This created evidence
without a measured return denominator.

## Repair and affected flow

Open, close and update accounting callers now require positive finite,
non-boolean price/quantity/protection measurements. Omitted optional brackets
still retain their existing meaning. Close revalidates stored entry/quantity
inside the lifecycle lock and checks calculated P&L before removing a position
or appending an outcome. Invalid state remains visible for reconciliation.

Closed-account accounting retains its existing P&L formula and rounding.
Only a positive finite entry notional can generate a clock return; an
unmeasured denominator creates no Sharpe observation and emits a warning.
Normal long/short accounting and valid zero/profit/loss outcomes are preserved.
No risk, model-promotion, artifact, OOS or live-trading gate was relaxed.

## Executed evidence

Commands used
`PYTHONPATH=/workspace/scratch/c4b2dda32a57/site-packages:/workspace/scratch/79c7358925ac/audit/deps:/workspace/scratch/79c7358925ac/audit/auth-deps`.

* First admission-only run: 13 failed in 2.00s, exit 1.
* Expanded admission/mark suite before edits:
  `python -m pytest tests/unit/test_position_accounting_measurements.py -q -o addopts=''`
  — 25 failed in 1.99s, exit 1.
* After the first repair, the new entry-notional cases with `-k close_clock`
  — 2 failed, 1 passed, 25 deselected in 1.76s, exit 1.
* Adding open-protection cases and running `-k 'invalid_protection or close_clock'`
  before those repairs — 10 failed, 1 passed, 25 deselected in 2.47s, exit 1.
* Admission and comprehensive manager tests after the first repair:
  79 passed in 2.42s, exit 0.
* Final position tests plus `tests/unit/test_paper_outcome_evidence.py`:
  104 passed in 3.29s, exit 0.
* The same command plus `tests/unit/test_execution_engine.py` and
  `tests/unit/test_execution_engine_deep.py`:
  181 passed in 10.95s, exit 0.
* Ruff check of changed source and new test passed. Python compilation passed;
  the new test was formatted with Black.

These exercise real manager state/history and a private clock with the real
current Sharpe tracker, not an external broker or distributed Redis deployment.
Review: self-reviewed, lower assurance.

## Remaining work

Exact broker/account identity, entry-model attribution, cost-adjusted net P&L,
contract multipliers, terminal-event replay/deduplication and multi-worker
durability are still open. The separate HopeFXEngine close caller still needs
its own notional/outcome contract review. The performance monitor still lacks
a proven production outcome caller. This repair does not certify an actual
broker close after corrupted state, the deployed paper UI, existing historical
samples, predictive model edge or live readiness. Full CI remains unverified
while jobs have no executed steps. The reconciled remaining queue is retained
in `2026-10-06-markdown-backlog-reconciliation.md`; #12 remains open.
