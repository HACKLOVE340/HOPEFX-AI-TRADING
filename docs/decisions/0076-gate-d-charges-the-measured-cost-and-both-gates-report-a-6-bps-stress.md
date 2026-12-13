# 0076. Gate D charges the measured cost, and both model gates report a 6 bps stress

- Status: proposed
- Date: 2026-12-12
- Asked for by: the platform owner (Hop), on a voice call, 2026-12-12: "Yes" to
  "Should Gate D charge 4.1 bp too?", then, on a harsher figure, "6.1 or
  lesser ... I want you to make decision on that for me." The 6 bps figure and
  its "reported, not gated" role are the session's decision on that delegation.
  Proposed like ADR 0075, whose acceptance it goes with.
- Extends: ADR 0075 (Gate M requires a real edge after measured costs), which
  is not edited; committed records are immutable.
- Reads: `ml/verify_model.py`, `ml/trade_costs.py`, `scripts/ci/gate_m_ml_edge.py`,
  `ml/saved_models/trade_evidence.json`, `ml/saved_models/paper_evidence.json`.
- Leaves in force: every risk gate, kill switch, staleness and drift check; live
  trading stays disabled; no model is registered or promoted; Gate D's 1.0
  Sharpe bar and factor-10 annualisation (OD-06) are unchanged.

## Context

ADR 0075 makes Gate M charge the cost the paper broker measured (4.106 bps per
trade, fill against mid, 82 trades). Gate D's trade gate
(`ml.verify_model.validate_trade_evidence`) instead trusted whatever cost a
ledger was built with. The committed reconstruction was built at 2.5 bps, so the
two gates judged the same kind of figure at different costs, and a ledger built
cheaply would be judged cheaply.

The 4.106 bps figure is itself the simulator's slippage model, not a real venue.
A harsher figure was asked for so a model's margin of safety is visible.

## Options considered

- **Rewrite the committed ledger at 4.1 bps.** Costs:
  `scripts/reconstruct_trade_evidence.py` refuses to rebuild it today (756
  sidecar probabilities against a 757-bar window), whatever the cost, and
  re-costing the rows by hand would change a recorded artefact that a dozen
  documents and tests quote. Rejected.
- **Judge every ledger at least at the measured cost inside the gate.** Chosen:
  the ledger stays a record of what it charged; the verdict is judged at what a
  trade costs.
- **Make 6 bps the pass mark.** Costs: it is a guess above a measurement; a
  model that pays the measured cost and loses at an unmeasured one has not been
  shown to fail. Rejected.
- **Report 6 bps beside the verdict, never in it.** Chosen.

## Decision

Proposed; it binds only once the owner accepts it.

**One. Gate D judges at least at the measured cost.** When a ledger's mean
recorded cost per trade is below `ml.trade_costs.measured_cost_bps()`, the
difference is added to every row before the Sharpe gate is judged. A realised
ledger whose costs are the measurement is unchanged. A missing measurement fails
closed. The ledger's own figure is kept as `sharpe_at_recorded_cost`, and the
registry is compared with that one, because it records what the ledger
recorded.

**Two. A 6 bps stress, always reported, never gated.** `ml.trade_costs.STRESS_COST_BPS
= 6.0`. Gate M prints the ML's net mean and Sharpe at 6 bps (or at the charged
cost, if higher); Gate D prints the ledger's Sharpe and mean net at 6 bps.
Neither figure changes a verdict.

**Three. Live consideration needs a profit at 6 bps.** Before a model is
considered for live trading it must also stay profitable at 6 bps. This is
recorded in `docs/production/release-gates.md` and is not wired into any
live-trading control.

**Four. One definition of the measured cost.** `ml/trade_costs.py` is the only
reader of `summary.measured_cost_bps_per_trade`; Gate M's helper delegates to it.

## Consequences

- The committed reconstruction (752 trades) is judged at Sharpe **0.6262**
  instead of 0.6822. The gate needs 1.0, so the verdict does not change. At
  6 bps it is 0.5600, still profitable as a reconstruction.
- On the committed data Gate M's model loses money at 6 bps, as it does at
  4.1 bps (ADR 0075's evidence).
- Gate M and Gate D now judge at the same cost again, so the comparability that
  `docs/audit/MODEL_METRICS_RECONCILIATION.md` relies on holds at 4.1 bps. The
  ledger file and `ml.ab_baseline.DEFAULT_COST_BPS` still record 2.5 bps as the
  cost they were built with.
- Five test fixtures that built ledgers at 1 bp now record 5 bps with the same
  net returns, so they test what they tested before.

## Evidence

- `tests/unit/test_gate_d_charges_the_measured_cost.py`: 8 tests, all failing
  before the change. The committed ledger is judged at 0.6262; a free ledger
  scores what a measured-cost ledger scores; an edge that clears 1.0 only at
  1 bp fails; a ledger already paying more is unchanged; a missing measurement
  fails closed; a 6 bps loss is reported without changing a pass; the command
  line prints the cost line.
- `tests/unit/test_gate_m_requires_real_edge.py::TestTheCostStressIsReportedNotGated`:
  a model that passes at 4.1 bps and loses at 6 bps still passes Gate M, with
  the loss printed.
- `python scripts/ci/gate_d_model_accuracy.py --ci-quarantine` on the committed
  tree prints: "cost check: Sharpe 0.6262 at 4.11 bps (ledger records 0.6822 at
  2.50 bps; gate needs 1.0) | stress at 6.00 bps: Sharpe 0.5600, mean net
  +0.001604 (profitable; reported, not gated)".
